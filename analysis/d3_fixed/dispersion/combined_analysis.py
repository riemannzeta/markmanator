"""Part L on the pilot plus its extension: D2's held-out cases and new RECAP cases.

Usage: python combined_analysis.py DATA_DIR OUT_DIR
Reads the contest outputs of three sets (pilot, heldout, extension), each from
`markmanator contest-pilot`, and their memory probes. Prints the reliability
gate, the closeness and P(indefinite or § 112(f)) AUCs pooled, by district, by
set and by post-cutoff status, with intervals that resample patents, and the
median P(owner's reading wins) by tier and district. Writes the per-term table
as OUT_DIR/pilot_per_term_v2.csv. Development evidence: nothing is registered.

A patent read in more than one set keeps its earliest set's units (pilot,
then heldout, then extension), so no patent counts twice.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from markmanator.scoring.contest import normalize, overlaps

D, OUT = Path(sys.argv[1]), Path(sys.argv[2])
B = 2000
SETS = {
    "pilot": (D / "pilot", D / "pilot" / "rebuild_plain", D / "pilot" / "contest"),
    "heldout": (D / "heldout", D / "heldout" / "scoring", D / "heldout" / "contest"),
    "extension": (D / "extension", D / "extension" / "plan", D / "extension" / "contest"),
}
# D1's stored split marks the pilot's two post-cutoff cases; D2's held-out
# orders all predate the cutoff; the extension's split follows the statement date.
d1 = pd.read_parquet(D / "validation" / "cases.parquet").set_index("case_id")["test_split"]


def logit(p):
    return np.log(p / (1 - p))


def per_unit(r):
    """Means over a run's readings, on the logit and probability scales, and by framing."""
    g = r.groupby("unit_id")
    m = pd.DataFrame(
        {
            "owner": g["logit_p_owner"].mean(),
            "plain": g["logit_p_plain"].mean(),
            "invalid": g["logit_p_invalid"].mean(),
            "p_owner": g["p_owner"].mean(),
            "p_plain": g["p_plain"].mean(),
            "p_invalid": g["p_invalid"].mean(),
            "spread": r.groupby(["unit_id", "framing"])["logit_p_owner"].std().groupby("unit_id").mean(),
            "spread_p": r.groupby(["unit_id", "framing"])["p_owner"].std().groupby("unit_id").mean(),
        }
    )
    side = r.groupby(["unit_id", "framing"])["p_owner"].mean().unstack()
    m["p_owner_ownerframe"], m["p_owner_accusedframe"] = side["owner"], side["accused"]
    lside = r.groupby(["unit_id", "framing"])["logit_p_owner"].mean().unstack()
    m["gap"] = lside["owner"] - lside["accused"]
    m["close"] = -m["owner"].abs()
    m["n"] = g["agent_id"].nunique()
    return m


frames, gates, seen = [], [], set()
for name, (data, scoring, contest) in SETS.items():
    if not (contest / "readings.parquet").exists():
        print(f"{name}: no readings yet, skipped")
        continue
    units = pd.read_parquet(contest / "units.parquet").set_index("unit_id")
    r = pd.read_parquet(contest / "readings.parquet")
    plan = pd.read_parquet(scoring / "plan.parquet")
    cases = pd.read_parquet(data / "cases.parquet").set_index("case_id")
    if name == "pilot":
        post = {c: bool(d1.get(c, False)) for c in cases.index}
    elif name == "heldout":
        post = dict.fromkeys(cases.index, False)
    else:
        post = cases["test_split"].astype(bool).to_dict()
    m = units.join(per_unit(r[r["run"] == "main"]), how="inner")
    rerun = r[r["run"] == "rerun"]
    if not rerun.empty:
        second = per_unit(rerun)
        gates.append(m.loc[second.index].join(second, rsuffix="_2").assign(set=name))
    by_patent = plan.groupby("patent_no")["case_id"].agg(lambda s: sorted(set(s)))

    def case_ids(row, by_patent=by_patent):
        if row.source_term_ids:
            return sorted({t.split("#")[0] for t in row.source_term_ids.split(";")})
        return by_patent[row.patent_no]

    m["case_id"] = [";".join(case_ids(row)) for row in m.itertuples()]
    m["district"] = m["case_id"].map(lambda s: ";".join(sorted({cases.loc[c, "court"] for c in s.split(";")})))
    m["post_cutoff"] = m["case_id"].map(lambda s: any(post.get(c, False) for c in s.split(";")))
    # A patent's post-cutoff status for the split analysis: any of its cases.
    pat_post = {
        p: any(post.get(c, False) for c in cs) for p, cs in by_patent.items()
    }
    m["patent_post_cutoff"] = m["patent_no"].map(pat_post).fillna(False)
    probe = contest / "memory_probe.parquet"
    if probe.exists():
        rec = pd.read_parquet(probe).set_index("patent_no")["terms"]
        m["recalled_by_memory_probe"] = [
            any(overlaps(normalize(t), normalize(x)) for x in rec.get(p, []) if normalize(x))
            for p, t in zip(m["patent_no"], m["text"], strict=True)
        ]
    else:
        m["recalled_by_memory_probe"] = np.nan
    dup = m["patent_no"].isin(seen)
    if dup.any():
        print(f"{name}: dropped {dup.sum()} units on {m.loc[dup, 'patent_no'].nunique()} patents read in an earlier set")
    m = m[~dup]
    seen |= set(m["patent_no"])
    m["set"] = name
    frames.append(m)

u = pd.concat(frames)
u["n_words"] = u["text"].map(normalize).str.split().str.len()
print("\nUnits by set and tier:")
print(pd.crosstab(u["set"], u["tier"], margins=True))
print("\nPatents by set:", u.groupby("set")["patent_no"].nunique().to_dict())

# ---- Reliability gate ----
if gates:
    g = pd.concat(gates)
    print("\nReliability gate (main vs second agents, Spearman; gate 0.5):")
    for label, sub in [("all sets", g), *g.groupby("set")]:
        line = []
        for c in ["owner", "plain", "invalid", "spread", "spread_p", "gap"]:
            rho = stats.spearmanr(sub[c], sub[f"{c}_2"]).statistic
            line.append(f"{c} {rho:+.2f}{'' if rho >= 0.5 else '✗'}")
        print(f"  {label:10s} ({len(sub)} units, {sub['patent_no'].nunique()} patents): " + "  ".join(line))


def pairs(df, col, pos="disputed", neg="unflagged"):
    rows = []
    for _, g in df.groupby("patent_no"):
        a, b = g.loc[g["tier"] == pos, col].to_numpy(), g.loc[g["tier"] == neg, col].to_numpy()
        if len(a) and len(b):
            d = a[:, None] - b[None, :]
            rows.append(((d > 0).sum() + 0.5 * (d == 0).sum(), d.size))
    return np.array(rows, float).reshape(-1, 2)


def auc(df, col, seed=20261021, **kw):
    wp = pairs(df, col, **kw)
    if not len(wp):
        return "—", 0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(wp), (B, len(wp)))
    lo, hi = np.percentile(wp[idx, 0].sum(1) / wp[idx, 1].sum(1), [2.5, 97.5])
    return f"{wp[:, 0].sum() / wp[:, 1].sum():.2f} [{lo:.2f}, {hi:.2f}]", len(wp)


def table(groups):
    rows = []
    for name, g in groups.items():
        close, n = auc(g, "close")
        inval, _ = auc(g, "invalid")
        length, _ = auc(g, "n_words")
        med = g.groupby("tier")["p_owner"].median()
        cnt = g["tier"].value_counts()
        rows.append(
            {
                "group": name,
                "patents": n,
                "disp/agr/unfl": f"{cnt.get('disputed', 0)}/{cnt.get('agreed', 0)}/{cnt.get('unflagged', 0)}",
                "closeness AUC": close,
                "P(invalid) AUC": inval,
                "length AUC": length,
                "median p_owner disp/agr/unfl": "/".join(
                    f"{med.get(t, np.nan):.2f}" for t in ["disputed", "agreed", "unflagged"]
                ),
            }
        )
    return pd.DataFrame(rows).set_index("group").to_string()


def in_district(df, d):
    return df[df["district"].str.split(";").map(lambda s: d in s)]


DISTRICTS = {"N.D. Cal.": "cand", "E.D. Tex.": "txed", "W.D. Tex.": "txwd", "D. Del.": "ded"}
pd.set_option("display.width", 250)
print("\nWithin-patent AUC, disputed vs unflagged; 'patents' counts patents with both tiers.")
print("A patent asserted in two districts counts in both.\n")
print("All terms:")
print(table({"pooled": u} | {k: in_district(u, v) for k, v in DISTRICTS.items()}))
print("\nBy set (heldout and extension are new data for a measure chosen on the pilot):")
print(table({k: g for k, g in u.groupby("set")} | {"new data (heldout + extension)": u[u["set"] != "pilot"]}))
post, pre = u[u["patent_post_cutoff"]], u[~u["patent_post_cutoff"]]
print("\nPost-cutoff patents (any case filed its statement or got its order after 2026-07-01):")
print(table({"pooled": post} | {k: in_district(post, v) for k, v in DISTRICTS.items()}))
print("\nPre-cutoff patents:")
print(table({"pooled": pre} | {k: in_district(pre, v) for k, v in DISTRICTS.items()}))
if u["recalled_by_memory_probe"].notna().any():
    kept = u[u["recalled_by_memory_probe"] != True]  # noqa: E712
    print("\nDropping every unit that overlaps a term the model recalled from memory:")
    print(table({"pooled": kept}))

# ---- Per-term export ----
OUT.mkdir(parents=True, exist_ok=True)
out = pd.DataFrame(
    {
        "term_id": u.index,
        "patent": u["patent_no"],
        "case_id": u["case_id"],
        "district": u["district"],
        "category": u["tier"],
        "p_owner_ownerframe": u["p_owner_ownerframe"].round(4),
        "p_owner_accusedframe": u["p_owner_accusedframe"].round(4),
        "p_owner_mean": u["p_owner"].round(4),
        "p_indefinite_mean": u["p_invalid"].round(4),
        "p_plain_mean": u["p_plain"].round(4),
        "n_words": u["n_words"],
        "post_cutoff": u["post_cutoff"],
        "recalled_by_memory_probe": u["recalled_by_memory_probe"],
        "logit_p_owner_mean": u["owner"].round(4),
        "logit_p_indefinite_mean": u["invalid"].round(4),
        "logit_p_plain_mean": u["plain"].round(4),
        "set": u["set"],
        "text": u["text"],
        "source_term_ids": u["source_term_ids"],
    }
)
out.to_csv(OUT / "pilot_per_term_v2.csv", index=False)
print(f"\nWrote {len(out)} rows to {OUT / 'pilot_per_term_v2.csv'}")
