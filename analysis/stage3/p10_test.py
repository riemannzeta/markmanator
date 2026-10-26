"""D3's prediction P10 on arm 3c (docs/preregistration.md, D3, changes 4, 5 and 7).

Usage: python p10_test.py DATA_DIR SCORING_DIR PHRASES_PARQUET RAW_DIR OUT_JSON
DATA_DIR is the arm's folder (find_3c.py's pairs.parquet; parse-pilot's
terms.parquet), SCORING_DIR holds `score-pilot --dry-run`'s plan.parquet, and
PHRASES_PARQUET is segment_arm.py's segmentation of the plan's claims
(`contest_terms@502c6be6`, the first agent). RAW_DIR holds the grants.
Writes every estimate to OUT_JSON and prints the result.

Registered choices, fixed here before any arm 3c statement is read:
- A patent's two cases are find_3c.py's pair: its first case by statement
  date and the next whose statement is separate from it.
- A case asserts the claims its plan names on the patent (`plan_terms`, as in
  development). The units are the distinct phrases (`contest.normalize`) that
  the segmentation finds in claims both cases assert; a patent whose cases
  share no asserted claim leaves the test, and the write-up counts it.
- A case marks a unit named when the unit overlaps (`contest.overlaps`) a
  disputed or agreed term that the case's statement names on the patent
  (`contest.named_units` on that case alone).
- Cohen's kappa between the two cases' marks, pooled over every unit of every
  patent. The 95% interval is the 2.5th to 97.5th percentile of kappa over
  10,000 resamples of patents (seed 20261020); a resample whose kappa is
  undefined (one case marks every unit alike) is dropped and counted.
- P10 passes when the interval lies more than 0.15 from both 0 and 1 (lower
  bound above 0.15, upper bound below 0.85). It fails, the registered
  falsifier, when the whole interval lies within 0.15 of an end (upper bound
  at or below 0.15, or lower bound at or above 0.85). Otherwise it is not shown.
- D3 asks for at least 20 patents; with fewer, the test runs and the output
  says so.

Reported beside the test, not tested: kappa with disputed terms alone; kappa
on the claims either case asserts (the union), which does not condition on
both cases naming a term in the same claim; raw agreement and each case's
share of units named; kappa by court of the first case; per-patent counts;
and the interval from resampling case pairs instead of patents, since one
pair of cases can share several patents and their units are not independent.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from markmanator.scoring import contest as ct

DATA, SCORING, PHRASES, RAW = (Path(a) for a in sys.argv[1:5])
OUT = Path(sys.argv[5])
BOOT, SEED, MARGIN, MIN_PATENTS = 10_000, 20261020, 0.15, 20

pairs = pd.read_parquet(DATA / "pairs.parquet")
terms = pd.read_parquet(DATA / "terms.parquet")
plan = pd.read_parquet(SCORING / "plan.parquet")
phrases = pd.read_parquet(PHRASES)
court = pd.read_parquet(DATA / "cases.parquet").set_index("case_id")["court"]


def grant_path(patent_no):
    path = RAW / "uspto" / "grants" / f"{patent_no}.xml"
    return path if path.exists() else None


named_by_case = {}
for case_id in sorted(set(pairs["case_1"]) | set(pairs["case_2"])):
    p, t = plan[plan["case_id"] == case_id], terms[terms["case_id"] == case_id]
    named_by_case[case_id] = ct.named_units(p, t, grant_path)[0] if not p.empty else pd.DataFrame()


def names(case_id, patent, tiers):
    n = named_by_case[case_id]
    if n.empty:
        return []
    n = n[(n["patent_no"] == patent) & n["tier"].isin(tiers)]
    return [ct.normalize(x) for x in n["text"]]


def claims(case_id, patent):
    return set(plan.loc[(plan["case_id"] == case_id) & (plan["patent_no"] == patent), "claim_no"])


def marks(units, nm):
    return np.array([any(ct.overlaps(u, m) for m in nm) for u in units], dtype=bool)


def counts(a, b):
    """Cells (both, first only, second only, neither) of one patent's two mark vectors."""
    return np.array([(a & b).sum(), (a & ~b).sum(), (~a & b).sum(), (~a & ~b).sum()], dtype=float)


def kappa(c):
    n = c.sum()
    if n == 0:
        return np.nan
    po = (c[0] + c[3]) / n
    p1, p2 = (c[0] + c[1]) / n, (c[0] + c[2]) / n
    pe = p1 * p2 + (1 - p1) * (1 - p2)
    return np.nan if pe >= 1 else (po - pe) / (1 - pe)


def run(rule, tiers):
    """Per-patent cells under a claim rule ('both' or 'either') and the named tiers."""
    rows = []
    for r in pairs.itertuples():
        c1, c2 = claims(r.case_1, r.patent_no), claims(r.case_2, r.patent_no)
        shared = c1 & c2 if rule == "both" else c1 | c2
        ph = phrases[(phrases["patent_no"] == r.patent_no) & phrases["claim_no"].isin(shared)]
        units = sorted({ct.normalize(t) for t in ph["text"]} - {""})
        if not units:
            rows.append({"patent_no": r.patent_no, "units": 0, "reason": "no shared asserted claim"
                         if c1 and c2 else "a case asserts no planned claim on the patent"})
            continue
        n1, n2 = names(r.case_1, r.patent_no, tiers), names(r.case_2, r.patent_no, tiers)
        a, b = marks(units, n1), marks(units, n2)
        cell = counts(a, b)
        rows.append({"patent_no": r.patent_no, "court": court.get(r.case_1, ""),
                     "pair": f"{r.case_1}|{r.case_2}", "units": len(units),
                     "both": int(cell[0]), "first_only": int(cell[1]), "second_only": int(cell[2]),
                     "neither": int(cell[3]), "kappa": kappa(cell),
                     "names_1": len(n1), "names_2": len(n2),
                     "names_1_on_no_unit": sum(not any(ct.overlaps(u, m) for u in units) for m in n1),
                     "names_2_on_no_unit": sum(not any(ct.overlaps(u, m) for u in units) for m in n2),
                     "reason": ""})
    return pd.DataFrame(rows)


def pooled(per, by="patent_no"):
    use = per[per["units"] > 0]
    cols = ["both", "first_only", "second_only", "neither"]
    cells = use.groupby(by)[cols].sum().to_numpy(float)  # one row per resampled unit: patent or pair
    k = kappa(cells.sum(axis=0))
    rng = np.random.default_rng(SEED)
    draws = np.array([kappa(cells[rng.integers(0, len(cells), len(cells))].sum(axis=0)) for _ in range(BOOT)])
    ok = draws[~np.isnan(draws)]
    lo, hi = (np.percentile(ok, [2.5, 97.5]) if len(ok) else (np.nan, np.nan))
    tot = cells.sum(axis=0)
    n = tot.sum()
    return {"patents": int(len(use)), "resampled": by, "clusters": int(len(cells)), "units": int(n), "kappa": k, "interval": [lo, hi],
            "undefined_resamples": int(BOOT - len(ok)),
            "agreement": (tot[0] + tot[3]) / n if n else np.nan,
            "share_named_1": (tot[0] + tot[1]) / n if n else np.nan,
            "share_named_2": (tot[0] + tot[2]) / n if n else np.nan,
            "cells": {"both": int(tot[0]), "first_only": int(tot[1]), "second_only": int(tot[2]),
                      "neither": int(tot[3])}}


def verdict(lo, hi):
    if np.isnan(lo):
        return "could not run"
    if lo > MARGIN and hi < 1 - MARGIN:
        return "passes"
    if hi <= MARGIN or lo >= 1 - MARGIN:
        return "fails"
    return "not shown"


main = run("both", ("disputed", "agreed"))
R = {"prediction": "P10", "arm": "stage3c", "pairs": int(len(pairs)),
     "dropped": main.loc[main["units"] == 0, "reason"].value_counts().to_dict()}
R["main"] = pooled(main)
R["main"]["result"] = verdict(*R["main"]["interval"])
R["main"]["minimum_met"] = R["main"]["patents"] >= MIN_PATENTS
R["pair_resampling"] = pooled(main, by="pair")
R["disputed_only"] = pooled(run("both", ("disputed",)))
union = run("either", ("disputed", "agreed"))
R["either_claims"] = pooled(union)
R["by_court"] = {c: pooled(g) for c, g in main[main["units"] > 0].groupby("court")}
R["per_patent"] = main.to_dict(orient="records")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(R, indent=2, default=lambda x: None if pd.isna(x) else float(x)) + "\n")

m = R["main"]
print(f"P10, arm 3c: {m['patents']} patents ({R['pairs']} pairs; dropped {R['dropped']}), {m['units']} units")
print(f"  kappa {m['kappa']:.3f} [{m['interval'][0]:.3f}, {m['interval'][1]:.3f}] -> {m['result']}"
      + ("" if m["minimum_met"] else f" (below D3's minimum of {MIN_PATENTS} patents)"))
print(f"  agreement {m['agreement']:.3f}; named by case 1 {m['share_named_1']:.3f}, case 2 {m['share_named_2']:.3f}; "
      f"cells {m['cells']}; undefined resamples {m['undefined_resamples']}")
for key in ("pair_resampling", "disputed_only", "either_claims"):
    s = R[key]
    print(f"  {key}: kappa {s['kappa']:.3f} [{s['interval'][0]:.3f}, {s['interval'][1]:.3f}] on {s['patents']} patents")
for c, s in R["by_court"].items():
    print(f"  {c}: kappa {s['kappa']:.3f} [{s['interval'][0]:.3f}, {s['interval'][1]:.3f}] on {s['patents']} patents")
pd.set_option("display.width", 200)
print(main.round(3).to_string(index=False))
