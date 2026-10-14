"""Paraphrase stability: does restating a construction move its Bayes factor?

If equivalent restatements of the same construction shift log B by more than
the gap between rival constructions, the measurements carry no usable signal.
This is the Phase 3 gate and the plan's first falsification criterion.
"""

from __future__ import annotations

import pandas as pd

from markmanator.aggregate.potentials import orient
from markmanator.tables import BASE_PARAPHRASE

PAIR = ["term_id", "cand_a", "cand_b"]


def paraphrase_stability(measurements: pd.DataFrame) -> pd.DataFrame:
    """Per pair: SD of total log B across paraphrases against the rival gap.

    Each paraphrase's total is the sum over passages of the agent-mean log B.
    The gap is |total log B| of the canonical paraphrase (or of the mean over
    paraphrases when no canonical one was measured).
    """
    m = orient(measurements)
    per_passage = m.groupby([*PAIR, "paraphrase_id", "passage_id"], as_index=False)["log_bf"].mean()
    totals = per_passage.groupby([*PAIR, "paraphrase_id"], as_index=False)["log_bf"].sum()
    rows = []
    for key, g in totals.groupby(PAIR):
        base = g.loc[g["paraphrase_id"] == BASE_PARAPHRASE, "log_bf"]
        gap = abs(base.iloc[0]) if len(base) else abs(g["log_bf"].mean())
        sd = g["log_bf"].std(ddof=1) if len(g) > 1 else float("nan")
        rows.append(
            {
                **dict(zip(PAIR, key, strict=True)),
                "n_paraphrases": len(g),
                "paraphrase_sd": sd,
                "gap": gap,
                "stable": bool(sd < gap) if len(g) > 1 else None,
            }
        )
    return pd.DataFrame(rows)


def paraphrase_gate(stability: pd.DataFrame) -> dict:
    """Phase 3 gate: paraphrase SD below the rival gap on most terms.

    A term passes when every measured pair is stable. Terms with a single
    paraphrase are untested, not passed.
    """
    tested = stability.dropna(subset=["stable"])
    if tested.empty:
        return {"terms_tested": 0, "terms_passing": 0, "share": None, "passed": False}
    by_term = tested.groupby("term_id")["stable"].all()
    share = float(by_term.mean())
    return {
        "terms_tested": int(len(by_term)),
        "terms_passing": int(by_term.sum()),
        "share": share,
        "passed": share > 0.5,
    }
