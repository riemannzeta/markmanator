"""Departures study, step 3: analyses fixed in docs/rule_departures_plan.md. No model calls.

Run from the repo root: uv run python analysis/departures/analyze.py
Reads sample.parquet and codes.parquet; writes term_codes.parquet and prints the tables.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact

sys.path.insert(0, str(Path(__file__).parent))
import build_sample as bs  # noqa: E402
from code_grounds import GROUNDS, MIN_EXCERPT  # noqa: E402

OUT = bs.OUT


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def fleiss(table: np.ndarray) -> float:
    """Fleiss kappa from an items x categories count table (equal raters per item)."""
    n = table.sum(axis=1)[0]
    p_j = table.sum(axis=0) / table.sum()
    P_i = ((table * (table - 1)).sum(axis=1)) / (n * (n - 1))
    Pbar, Pe = P_i.mean(), (p_j ** 2).sum()
    return (Pbar - Pe) / (1 - Pe) if Pe < 1 else np.nan


def majority(values: list[str]) -> str:
    v, k = Counter(values).most_common(1)[0]
    return v if k >= 2 else "split"


def main() -> None:
    sample = pd.read_parquet(OUT / "sample.parquet")
    sample = sample[sample.excerpt_chars >= MIN_EXCERPT]
    codes = pd.read_parquet(OUT / "codes.parquet")
    reread = set()
    if (OUT / "codes_full.parquet").exists():
        # Terms re-read with the whole order (step 2b) take those codes.
        cf = pd.read_parquet(OUT / "codes_full.parquet")
        reread = set(cf.term_id)
        print(f"Re-read with the whole order: {len(reread)} terms")
        codes = pd.concat([codes[~codes.term_id.isin(reread)], cf], ignore_index=True)
    full = codes.groupby("term_id").judge_id.nunique()
    codes = codes[codes.term_id.isin(full[full == 3].index)]

    rows = []
    for t, g in codes.groupby("term_id"):
        r = dict(term_id=t, side=majority(list(g.side)), narrowed=majority(list(g.narrowed)),
                 primary=majority(list(g.primary_ground)))
        for k in GROUNDS:
            r[f"relied_{k}"] = int(sum(k in list(x) for x in g.grounds_relied) >= 2)
            r[f"rejected_{k}"] = int(sum(k in list(x) for x in g.rejected) >= 2)
        rows.append(r)
    tc = sample.merge(pd.DataFrame(rows), on="term_id")
    tc["group"] = np.where(tc.miss, "miss", "hit")
    tc["reread"] = tc.term_id.isin(reread)
    # Quote check: does each judge's quote appear in the text it read?
    src = pd.concat([pd.read_parquet(OUT / "sample.parquet")[["term_id", "excerpt"]].assign(full=False)]
                    + ([pd.read_parquet(OUT / "sample_full.parquet")[["term_id", "excerpt"]].assign(full=True)] if reread else []))
    src = src[src.full == src.term_id.isin(reread)].set_index("term_id").excerpt
    def squash(s):
        import re
        return re.sub(r"[^a-z0-9]", "", str(s).lower())
    q = codes.apply(lambda r: squash(r.quote)[:60] in squash(src.get(r.term_id, "")) if squash(r.quote) else True, axis=1)
    print(f"Quote check: {q.mean():.0%} of {len(q)} judge quotes appear verbatim (first 60 letters, punctuation ignored)")
    tc["label_check"] = np.select(
        [tc.side == tc.label, tc.side.isin(["plaintiff", "defendant"]), tc.side == "neither"],
        ["confirms", "contradicts", "neither"], "unclear/split")
    tc.to_parquet(OUT / "term_codes.parquet", index=False)

    print(f"Terms coded with 3 judges: {len(tc)} ({(tc.group == 'miss').sum()} misses, {(tc.group == 'hit').sum()} hits)")
    print("\n== 1. Label check (majority reading of the order vs the study label)")
    print(pd.crosstab([tc.group, tc.set], tc.label_check, margins=True))

    # Agreement
    cats = list(GROUNDS)
    tab = np.array([[sum(p == c for p in g.primary_ground) for c in cats] for _, g in codes.groupby("term_id")])
    print(f"\n== 5. Agreement: Fleiss kappa on primary ground {fleiss(tab):.2f}; "
          f"all three judges agree on {np.mean(tab.max(axis=1) == 3):.0%} of terms, two or more on {np.mean(tab.max(axis=1) >= 2):.0%}")
    kap = {}
    for k in cats:
        t2 = np.array([[sum(k in list(x) for x in g.grounds_relied), 3 - sum(k in list(x) for x in g.grounds_relied)] for _, g in codes.groupby("term_id")])
        if t2[:, 0].sum() > 0:
            kap[k] = fleiss(t2)
    print("   per-ground kappa (relied):", {k: round(v, 2) for k, v in kap.items()})

    # Confirmed misses: the order shows the rule's side lost.
    conf = tc[(tc.label_check == "confirms")]
    for name, sub in [("All misses as labelled", tc[tc.group == "miss"]), ("Confirmed misses", conf[conf.group == "miss"])]:
        n = len(sub)
        print(f"\n== 2. Primary ground, {name} (n = {n})")
        vc = sub.primary.value_counts()
        for k, v in vc.items():
            lo, hi = wilson(v, n)
            print(f"   {k:24s} {v:3d}  {v / n:5.0%}  [{lo:.0%}, {hi:.0%}]")
        print("   by set:", sub.groupby("set").primary.value_counts().unstack(fill_value=0).to_dict("index"))

    print("\n== 3. Grounds relied on: confirmed misses vs confirmed hits (post hoc; development data)")
    m, h = conf[conf.group == "miss"], conf[conf.group == "hit"]
    print(f"   misses n = {len(m)}, hits n = {len(h)}")
    print(f"   {'ground':24s} {'misses':>8s} {'hits':>8s}   OR (Haldane)  Fisher p")
    for k in cats:
        a, b = int(m[f"relied_{k}"].sum()), int(h[f"relied_{k}"].sum())
        c, d = len(m) - a, len(h) - b
        if a + b == 0:
            continue
        orr = ((a + .5) * (d + .5)) / ((b + .5) * (c + .5))
        p = fisher_exact([[a, c], [b, d]]).pvalue
        print(f"   {k:24s} {a:3d} {a / len(m):4.0%} {b:3d} {b / len(h):4.0%}   {orr:6.2f}     {p:.3f}")
    print("\n   Grounds the losing side urged and the court rejected:")
    for k in cats:
        a, b = int(m[f"rejected_{k}"].sum()), int(h[f"rejected_{k}"].sum())
        if a + b:
            print(f"   {k:24s} misses {a:3d} ({a / len(m):.0%})   hits {b:3d} ({b / len(h):.0%})")
    print("\n   Narrowed beyond plain meaning:")
    print(pd.crosstab(conf.group, conf.narrowed))
    print("\n   Ruling type (extracted):")
    print(pd.crosstab(conf.group, conf.ruling_type))

    print("\n== 4. Misses by district and judge, beside every one-sided term in both sets")
    allt = pd.concat([bs.heldout(), bs.pilot()], ignore_index=True)
    allt["miss"] = allt.rule != allt.label
    allt["court"] = allt.term_id.str.split("-").str[0]
    judges = {}
    for s in ["heldout", "pilot"]:
        d = pd.read_parquet(bs.ROOT / f"data/{s}/pilot_documents.parquet")
        judges.update(d[d.role == "order"].groupby("case_id").judge.first().to_dict())
    allt["judge"] = allt.term_id.str.split("#").str[0].map(judges)
    by = allt.groupby("court").agg(terms=("miss", "size"), misses=("miss", "sum"))
    by["rate"] = by.misses / by.terms
    print(by)
    bj = allt.groupby("judge").agg(terms=("miss", "size"), misses=("miss", "sum"), cases=("term_id", lambda s: s.str.split("#").str[0].nunique()))
    bj["rate"] = bj.misses / bj.terms
    print(bj.sort_values("terms", ascending=False).head(15))
    cases = allt.assign(case=allt.term_id.str.split("#").str[0]).groupby("case").miss.agg(["size", "sum"])
    print(f"\n   Misses concentrate by case: {int((cases['sum'] > 0).sum())} of {len(cases)} cases have any miss; "
          f"the top 5 cases hold {int(cases['sum'].nlargest(5).sum())} of {int(cases['sum'].sum())} misses")
    print(cases.sort_values("sum", ascending=False).head(8))


if __name__ == "__main__":
    main()
