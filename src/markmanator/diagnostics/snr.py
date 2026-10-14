"""Signal-to-noise of each term's leading margin across agents.

For each agent, the margin is the log posterior odds of the top candidate over
the runner-up, computed from the pooled prior and that agent's own Bayes
factors under the regime's default λ. The ratio |mean margin| / SE flags terms
whose point estimate the agents do not reliably share.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from markmanator.aggregate.posterior import TermEvidence
from markmanator.aggregate.potentials import channel_scores
from markmanator.aggregate.regimes import Regime
from markmanator.diagnostics.dispersion import base_measurements


def signal_to_noise(
    evidence: TermEvidence,
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    regime: Regime,
    min_snr: float,
) -> dict:
    lp = evidence.log_posterior(regime.default).sort_values(ascending=False)
    if len(lp) < 2:
        return {"term_id": evidence.term_id, "regime": regime.name, "snr": np.nan, "noisy": False}
    top, runner = lp.index[0], lp.index[1]
    m = base_measurements(measurements[measurements["term_id"] == evidence.term_id])
    prior_gap = evidence.log_prior[top] - evidence.log_prior[runner]
    margins = []
    for _, am in m.groupby("agent_id"):
        try:
            s = channel_scores(am, passages, evidence.candidates, list(regime.channels)).scores
        except ValueError:
            continue  # this agent's comparisons do not connect the candidates
        margins.append(prior_gap + float((s.loc[top] - s.loc[runner]).to_numpy() @ regime.default))
    margins = np.array(margins)
    if len(margins) < 2:
        snr = np.nan
    else:
        se = margins.std(ddof=1) / np.sqrt(len(margins))
        snr = np.inf if se == 0 else abs(margins.mean()) / se
    return {
        "term_id": evidence.term_id,
        "regime": regime.name,
        "top": top,
        "runner_up": runner,
        "n_agents": len(margins),
        "mean_margin": float(margins.mean()) if len(margins) else np.nan,
        "snr": snr,
        "noisy": bool(np.isnan(snr) or snr < min_snr),
    }
