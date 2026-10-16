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

# A paraphrase id with this prefix marks a repeat of the canonical prompt,
# which measures sampling noise rather than wording.
REPLICATE_PREFIX = "replicate-"


def _is_replicate(ids: pd.Series) -> pd.Series:
    return ids.astype(str).str.startswith(REPLICATE_PREFIX)


def paraphrase_totals(measurements: pd.DataFrame) -> pd.DataFrame:
    """Total log B per pair and paraphrase: the sum over passages of the agent mean."""
    m = orient(measurements)
    per_passage = m.groupby([*PAIR, "paraphrase_id", "passage_id"], as_index=False)["log_bf"].mean()
    return per_passage.groupby([*PAIR, "paraphrase_id"], as_index=False)["log_bf"].sum()


def paraphrase_stability(measurements: pd.DataFrame) -> pd.DataFrame:
    """Per pair: SD of total log B across paraphrases against the rival gap.

    Each paraphrase's total is the sum over passages of the agent-mean log B.
    The gap is |total log B| of the canonical paraphrase (or of the mean over
    paraphrases when no canonical one was measured). Replicates of the
    canonical prompt are left out here; `replicate_noise` reports them.
    `sign_flips` counts paraphrases whose total favors the other construction.
    """
    totals = paraphrase_totals(measurements)
    totals = totals[~_is_replicate(totals["paraphrase_id"])]
    rows = []
    for key, g in totals.groupby(PAIR):
        base = g.loc[g["paraphrase_id"] == BASE_PARAPHRASE, "log_bf"]
        centre = base.iloc[0] if len(base) else g["log_bf"].mean()
        gap = abs(centre)
        sd = g["log_bf"].std(ddof=1) if len(g) > 1 else float("nan")
        others = g.loc[g["paraphrase_id"] != BASE_PARAPHRASE, "log_bf"]
        rows.append(
            {
                **dict(zip(PAIR, key, strict=True)),
                "n_paraphrases": len(g),
                "base_log_bf": centre,
                "paraphrase_sd": sd,
                "gap": gap,
                "stable": bool(sd < gap) if len(g) > 1 else None,
                "sign_flips": int(((others * centre) < 0).sum()) if len(base) else 0,
            }
        )
    return pd.DataFrame(rows)


def replicate_noise(measurements: pd.DataFrame) -> pd.DataFrame:
    """Per pair: SD of total log B across identical repeats of the canonical prompt.

    The canonical run and its replicates differ only in sampling, so this SD
    is the floor a paraphrase SD would show if wording had no effect.
    """
    totals = paraphrase_totals(measurements)
    keep = _is_replicate(totals["paraphrase_id"]) | (totals["paraphrase_id"] == BASE_PARAPHRASE)
    rows = []
    for key, g in totals[keep].groupby(PAIR):
        if len(g) < 2 or not (g["paraphrase_id"] == BASE_PARAPHRASE).any():
            continue
        rows.append(
            {
                **dict(zip(PAIR, key, strict=True)),
                "n_runs": len(g),
                "replicate_sd": g["log_bf"].std(ddof=1),
            }
        )
    return pd.DataFrame(rows, columns=[*PAIR, "n_runs", "replicate_sd"])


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
