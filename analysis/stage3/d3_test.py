"""D3's registered tests on one arm (docs/preregistration.md, D3, changes 6 to 8).

Usage: python d3_test.py ARM MEASURES_PARQUET ABSENT_SCRIPT STAGE0_SCRIPT OUT_JSON [ARM_DATA_DIR [PETITIONS_DIR]]
ARM is stage3a or stage3b. MEASURES_PARQUET is the arm's stage0_measures.py
output (built by run_fixed.py); ABSENT_SCRIPT and STAGE0_SCRIPT are the fixed
copies in analysis/d3_fixed/, whose conditional logit, resampling and AUC
code this script reuses unchanged. For arm 3a's P9, ARM_DATA_DIR (the arm's
finder output, for each patent's first joint filing) and PETITIONS_DIR
(petition_cc.py's petitions.parquet) are needed. For arm 3b, ARM_DATA_DIR
(the arm's pilot_patents.parquet) gives D4's software-only report. Writes every estimate and
one-sided p to OUT_JSON; when both arms' JSON files exist beside each other
as stage3a.json and stage3b.json, also prints the Holm test of P1 to P3.

Registered choices, fixed here:
- U and V are standardized by the development mean and SD of the 3,084
  development spans (D3 rounds them to three decimals).
- A prediction's one-sided p is (1 + the number of resamples whose coefficient
  is at or below 0, or at or above 0 for P4) / (1 + resamples), from 10,000
  resamples of the arm's patents.
- Arm 3b's main tests drop every unit that overlaps a term the memory probe
  recalled; the same tests with those units restored are reported beside them.
- The noun-chunk sensitivity (arm 3a's P3, P4 and P8a) keeps every named term
  and only the unflagged phrases that lie in one of spaCy's base noun chunks
  and end in a noun (`np_base`, from followups.py).
- P9 counts petitions whose claim construction section was found and that were
  filed before the patent's first joint statement in the arm, as ipr_timing.py
  does, and runs on the patents that have one.
- D4: arm 3b admits every technology field. P1, P2 and P7 are also reported,
  with recalled units dropped, on the patents whose first CPC subclass is
  G06F, G06Q, H04L or G06N (D3's software rule); the main tests use every
  patent.
"""

# ruff: noqa: F821  (u, model, auc and the rest come from the exec'd stage0.py)
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ARM, MEAS, ABSENT, STAGE0, OUT = sys.argv[1:6]
EXTRA = sys.argv[6:]
assert ARM in ("stage3a", "stage3b"), ARM
os.environ.setdefault("BOOT", "10000")
sys.argv = [STAGE0, MEAS, MEAS, ABSENT]  # stage0.py reads MEASURES, EXPORT (unused here), SCRIPT
src = Path(STAGE0).read_text()
exec(src[: src.index('pd.set_option("display.width", 250)')])  # u, CL, model, counts, auc, MB, ...

DEV = {"close": (-0.8040708495460441, 0.536915030624101), "valid": (-2.7791601815823608, 1.1013549353029444)}
for c, (mean, sd) in DEV.items():
    u[f"{c}_z"] = (u[c] - mean) / sd
u["nonce"] = u["m_nonce"]
u["absent"] = u["absent_exact"].astype(float)
R = {"arm": ARM, "patents": int(u["patent_no"].nunique()), "tiers": u["tier"].value_counts().to_dict()}
counted = u.groupby("patent_no").agg(named=("named", "sum"), unflagged=("tier", lambda s: (s == "unflagged").sum()))
R["patents_counting"] = int(((counted["named"] > 0) & (counted["unflagged"] > 0)).sum())
print(f"{ARM}: {R['patents']} patents, {R['patents_counting']} with a named term and an unflagged phrase; "
      f"tiers {R['tiers']}")


def one_sided(d, below=False):
    k = (d >= 0).sum() if below else (d <= 0).sum()
    return float((1 + k) / (1 + len(d)))


def test(key, df, y, cols, target, seed, below=False, label=""):
    # A conditional logit needs a patent with both outcomes; a small subset may have none.
    both = df.groupby("patent_no")[y].agg(["min", "max"])
    if not (both["min"] < both["max"]).any():
        R[key] = {"not_run": "no patent with both outcomes", "cols": cols}
        print(f"  => {key}: not run, no patent with both outcomes")
        return
    beta, draws = model(df, y, cols, f"{key}: {label}", seed, main=True)
    d = draws[target]
    lo, hi = np.percentile(d, [2.5, 97.5])
    # A coefficient this large means the term separates the outcomes; its odds ratio is not estimable.
    separated = bool(abs(beta[target]) > 10)
    R[key] = {"or": float(np.exp(beta[target])), "ci": [float(np.exp(lo)), float(np.exp(hi))],
              "p_one_sided": one_sided(d, below), "cols": cols, "predicted": "< 1" if below else "> 1",
              "separated": separated}
    print(f"  => {key}: OR {R[key]['or']:.2f} [{R[key]['ci'][0]:.2f}, {R[key]['ci'][1]:.2f}], "
          f"one-sided p {R[key]['p_one_sided']:.4f}{'  (separation: not estimable)' if separated else ''}")


MODEL_FREE = [
    ("P3", "named", MB + ["log_words", "log_k"], "m_15+", False, "15+ mentions, net of length and claim uses"),
    ("P4", "named", ["absent", "log_words"], "absent", True, "absence, net of length (predicted < 1)"),
    ("P8a", "named", ["nonce", "log_words"], "nonce", False, "nonce word, net of length"),
]


def model_free(df, suffix, seed0):
    for i, (key, y, cols, target, below, label) in enumerate(MODEL_FREE):
        test(key + suffix, df, y, cols, target, seed0 + i, below, label)


if ARM == "stage3a":
    model_free(NU, "", 3100)
    nc = NU[(NU["tier"] != "unflagged") | (NU["np_base"] == True)]  # noqa: E712
    print("\nSensitivity: unflagged phrases in base noun chunks only")
    model_free(nc, " (noun chunks)", 3200)
    if len(EXTRA) == 2:
        from markmanator.scoring.agreed import fold, term_forms
        from markmanator.scoring.contest import normalize

        data, petitions = Path(EXTRA[0]), Path(EXTRA[1])
        docs = pd.read_parquet(data / "pilot_documents.parquet")
        cases = pd.read_parquet(data / "cases.parquet")
        first_case = docs[docs["role"] == "statement"].groupby("case_id")["entry_date"].min()
        first = {}
        for c in cases.itertuples():
            for p in str(c.patent_no).split(";"):
                d = first_case.get(c.case_id)
                if d is not None and (p not in first or d < first[p]):
                    first[p] = d
        pet = pd.read_parquet(petitions / "petitions.parquet")
        pet = pet[pet["cc_found"] & pet["patent_no"].isin(first)]
        pet = pet[pet["filing_date"] < pet["patent_no"].map(first)]
        norm = {p: [f" {fold(normalize(t))} " for t in g["cc_text"]] for p, g in pet.groupby("patent_no")}
        v = u[u["patent_no"].isin(norm)].copy()
        v["in_cc"] = [
            float(any(f" {f} " in t for f in term_forms(x, s) for t in norm[p]))
            for p, x, s in zip(v["patent_no"], v["text"], v["span"], strict=True)
        ]
        R["P9_patents"] = int(v["patent_no"].nunique())
        print(f"\nP9: {len(pet)} qualifying petitions on {R['P9_patents']} patents")
        if R["P9_patents"]:
            test("P9", v, "named", ["in_cc", "log_words"], "in_cc", 3300, label="IPR petition naming, net of length")
else:
    main = NU[NU["recalled_by_memory_probe"] != True]  # noqa: E712
    R["dropped_recalled"] = int(len(NU) - len(main))
    print(f"Units dropped for the memory probe: {R['dropped_recalled']}")
    for suffix, df in [("", main), (" (recalled restored)", NU)]:
        test("P1" + suffix, df, "named", ["close_z", "valid_z", "log_words"], "close_z", 3400,
             label="closeness, net of validity exposure and length")
        test("P2" + suffix, df, "named", ["close_z", "valid_z", "log_words"], "valid_z", 3400,
             label="validity exposure, net of closeness and length")
        da = df[df["tier"].isin(["disputed", "agreed"])]
        test("P7" + suffix, da, "disp", ["close_z", "valid_z", "log_words"], "close_z", 3500,
             label="closeness, disputed against agreed")
        test("P8b" + suffix, df, "named", ["nonce", "close_z", "valid_z", "log_words"], "nonce", 3600,
             label="nonce word, net of both scores and length")
        # P5: disputed of each type against unflagged, both types stacked, every term by type.
        SC = ["close_z", "valid_z", "log_m", "linked", "log_words"]
        stack = []
        for kind in ["validity", "construction"]:
            s = df[(df["tier"] == "unflagged") | (df["dispute_type"] == kind)].copy()
            s["y"] = (s["tier"] == "disputed").astype(int)
            s["stratum"] = s["patent_no"] + "|" + kind
            for c in SC:
                s[f"{c}|{kind[:3]}"] = s[c]
                s[f"{c}|{'con' if kind == 'validity' else 'val'}"] = 0.0
            stack.append(s)
        stack = pd.concat(stack)
        cols = [f"{c}|val" for c in SC] + [f"{c}|con" for c in SC]
        beta, draws = model(stack, "y", cols, f"P5{suffix}: dispute type, stacked", 3700, strat="stratum", main=True)
        p5 = {}
        for name, plus, minus in [("V", "valid_z|val", "valid_z|con"), ("U", "close_z|con", "close_z|val")]:
            d = draws[plus] - draws[minus]
            lo, hi = np.percentile(d, [2.5, 97.5])
            p5[name] = {"diff": float(beta[plus] - beta[minus]), "ci": [float(lo), float(hi)],
                        "p_one_sided": one_sided(d)}
            print(f"  => P5{suffix} {name}: log OR difference {p5[name]['diff']:+.3f} [{lo:+.3f}, {hi:+.3f}], "
                  f"one-sided p {p5[name]['p_one_sided']:.4f}")
        p5["passes"] = all(p5[k]["p_one_sided"] < 0.05 for k in ("V", "U"))
        R["P5" + suffix] = p5
        for key, y in [("named", "named"), ("disputed", "disp")]:
            sub = df if key == "named" else df[df["tier"].isin(["disputed", "unflagged"])]
            for col in ["close_z", "valid_z"]:
                a, d = auc(sub, col, y, 3800, main=True)
                lo, hi = np.percentile(d, [2.5, 97.5])
                R[f"AUC {col} {key}{suffix}"] = [float(a), float(lo), float(hi)]
                show_auc(f"{col}, {key} against unflagged{suffix}", a, d)
    if EXTRA:
        pats = pd.read_parquet(Path(EXTRA[0]) / "pilot_patents.parquet")
        first_cpc = pats["cpc"].fillna("").str.split(";").str[0].str.replace(" ", "").str[:4]
        soft = set(pats.loc[first_cpc.isin(["G06F", "G06Q", "H04L", "G06N"]), "patent_no"].astype(str))
        sw = main[main["patent_no"].astype(str).isin(soft)]
        R["software_patents"] = int(sw["patent_no"].nunique())
        print(f"\nD4, software patents only: {R['software_patents']} patents")
        test("P1 (software)", sw, "named", ["close_z", "valid_z", "log_words"], "close_z", 3400,
             label="closeness, software patents")
        test("P2 (software)", sw, "named", ["close_z", "valid_z", "log_words"], "valid_z", 3400,
             label="validity exposure, software patents")
        test("P7 (software)", sw[sw["tier"].isin(["disputed", "agreed"])], "disp", ["close_z", "valid_z", "log_words"],
             "close_z", 3500, label="closeness, disputed against agreed, software patents")
    print("\nReported beside the arm 3a tests: P3, P4 and P8a on arm 3b")
    model_free(main, " (arm 3b)", 3900)

Path(OUT).write_text(json.dumps(R, indent=2) + "\n")
print(f"\nWrote {OUT}")

# Holm across the primary family, once both arms are in.
here = Path(OUT).parent
if (here / "stage3a.json").exists() and (here / "stage3b.json").exists():
    a, b = json.loads((here / "stage3a.json").read_text()), json.loads((here / "stage3b.json").read_text())
    ps = {"P1": b["P1"]["p_one_sided"], "P2": b["P2"]["p_one_sided"], "P3": a["P3"]["p_one_sided"]}
    order = sorted(ps, key=ps.get)
    print("\nPrimary family, Holm at 0.05:")
    still = True
    for i, k in enumerate(order):
        bound = 0.05 / (len(order) - i)
        still = still and ps[k] < bound
        print(f"  {k}: one-sided p {ps[k]:.4f} against {bound:.4f}: {'passes' if still else 'does not pass'}")
