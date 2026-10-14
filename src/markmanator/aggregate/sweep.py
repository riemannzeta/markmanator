"""Sensitivity of the ranking to λ, and doctrinal determinacy.

The log posterior odds of two candidates are linear in λ:

    log O(i : j) = [log prior_i − log prior_j] + Σ_k λ_k [s_k(i) − s_k(j)]

so the boundary where i and j trade places is a hyperplane, and the worst
case over the admissible region is a linear program. A term is doctrinally
determined when the default top candidate beats every rival everywhere in the
(closed) admissible region; otherwise it is open, and the sweep reports the
λ vector where the rival comes closest and the hyperplane where the ranking
flips.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from markmanator.aggregate.posterior import TermEvidence
from markmanator.aggregate.regimes import Regime


@dataclass(frozen=True)
class SweepResult:
    term_id: str
    regime: str
    top: str  # top candidate under the regime's default λ
    log_posterior: pd.Series  # under the default λ
    determinate: bool
    rivals: pd.DataFrame  # one row per rival; see `worst_case`
    win_share: pd.Series  # share of sampled admissible λ where each candidate ranks first


def worst_case(evidence: TermEvidence, regime: Regime, top: str) -> pd.DataFrame:
    """Minimum log odds of `top` over each rival across the admissible region.

    Columns: rival, default_margin, min_margin, and argmin_<channel> giving the
    λ vector that attains the minimum. The flip hyperplane for each rival is
    prior_gap + Σ_k λ_k coef_<channel> = 0, with those columns included.
    """
    scores = evidence.channel.scores
    prior = evidence.log_prior
    e = regime.expand
    n_groups = len(regime.groups)
    a_ub = np.zeros((len(regime.orderings), n_groups))
    for row, (i, j) in enumerate(regime.orderings):
        a_ub[row, i] = -1.0  # g_j − g_i ≤ 0
        a_ub[row, j] = 1.0
    b_ub = np.zeros(len(regime.orderings))
    rows = []
    for rival in evidence.candidates:
        if rival == top:
            continue
        coef = (scores.loc[top] - scores.loc[rival]).to_numpy()
        gap = float(prior[top] - prior[rival])
        res = linprog(
            c=coef @ e,
            A_ub=a_ub if len(b_ub) else None,
            b_ub=b_ub if len(b_ub) else None,
            bounds=regime.bounds,
            method="highs",
        )
        if not res.success:
            raise RuntimeError(f"LP failed for {evidence.term_id}/{rival}: {res.message}")
        argmin = e @ res.x
        row = {
            "rival": rival,
            "default_margin": gap + float(coef @ regime.default),
            "min_margin": gap + float(res.fun),
            "prior_gap": gap,
        }
        row.update({f"coef_{c}": v for c, v in zip(regime.channels, coef, strict=True)})
        row.update({f"argmin_{c}": v for c, v in zip(regime.channels, argmin, strict=True)})
        rows.append(row)
    return pd.DataFrame(rows)


def sweep(
    evidence: TermEvidence,
    regime: Regime,
    samples: int = 4000,
    seed: int = 0,
    tol: float = 1e-12,
) -> SweepResult:
    log_post = evidence.log_posterior(regime.default)
    top = str(log_post.idxmax())
    rivals = worst_case(evidence, regime, top)
    determinate = bool(rivals.empty or (rivals["min_margin"] > tol).all())

    lams = regime.sample(samples, seed)
    winners = evidence.log_posterior_many(lams).argmax(axis=1)
    share = pd.Series(
        np.bincount(winners, minlength=len(evidence.candidates)) / len(lams),
        index=pd.Index(evidence.candidates, name="cand_id"),
        name="win_share",
    )
    return SweepResult(
        term_id=evidence.term_id,
        regime=regime.name,
        top=top,
        log_posterior=log_post,
        determinate=determinate,
        rivals=rivals,
        win_share=share,
    )
