"""Stage 6: apply λ by regime and channel, normalize, and sweep."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from markmanator.aggregate.posterior import TermEvidence, build_evidence, log_odds
from markmanator.aggregate.regimes import Regime, lambda_vector_id
from markmanator.aggregate.sweep import SweepResult, sweep
from markmanator.config import Config
from markmanator.tables import conform

__all__ = [
    "AggregateResult",
    "Regime",
    "SweepResult",
    "TermEvidence",
    "aggregate",
    "build_evidence",
    "lambda_vector_id",
    "sweep",
]


@dataclass(frozen=True)
class AggregateResult:
    posteriors: pd.DataFrame  # conforms to tables.SCHEMAS["posteriors"]
    rivals: pd.DataFrame  # worst-case margins and flip hyperplanes, per term and regime
    win_share: pd.DataFrame  # share of admissible λ where each candidate ranks first
    sweeps: list[SweepResult]


def aggregate(
    tables: dict[str, pd.DataFrame],
    config: Config,
    regimes: list[str] | None = None,
) -> AggregateResult:
    """Posteriors and sweeps for every term with candidates, under each regime."""
    regimes = regimes or list(config["regimes"])
    sweep_cfg = config["sweep"]
    post_rows, rival_frames, share_frames, results = [], [], [], []
    candidates = tables["candidates"]
    examples = tables.get("examples")
    for term_id, group in candidates.groupby("term_id", sort=True):
        cands = sorted(group["cand_id"])
        # The standing "some other construction" takes its share from the prior alone.
        neutral = sorted(group.loc[group["source"] == "other", "cand_id"])
        for name in regimes:
            regime = Regime.from_config(config, name)
            evidence = build_evidence(
                term_id,
                cands,
                tables["priors"],
                tables["measurements"],
                tables["passages"],
                config.channels,
                prior_source=regime.prior_source,
                prior_fallback=regime.prior_fallback,
                examples=examples,
                neutral=neutral,
            )
            result = sweep(evidence, regime, samples=sweep_cfg["samples"], seed=sweep_cfg["seed"])
            results.append(result)
            lam_id = lambda_vector_id(regime.default)
            lp = result.log_posterior
            for cand, log_p, lo in zip(
                lp.index, lp.to_numpy(), log_odds(lp.to_numpy()), strict=True
            ):
                post_rows.append(
                    {
                        "term_id": term_id,
                        "cand_id": cand,
                        "regime": name,
                        "lambda_vector_id": lam_id,
                        "prior_source": evidence.prior_source,
                        "log_odds": float(lo),
                        "probability": float(np.exp(log_p)),
                        "determinate_flag": result.determinate,
                        "config_hash": config.hash,
                    }
                )
            if not result.rivals.empty:
                rival_frames.append(
                    result.rivals.assign(term_id=term_id, regime=name, top=result.top)
                )
            share_frames.append(result.win_share.reset_index().assign(term_id=term_id, regime=name))
    posteriors = conform(pd.DataFrame(post_rows), "posteriors") if post_rows else pd.DataFrame()
    return AggregateResult(
        posteriors=posteriors,
        rivals=pd.concat(rival_frames, ignore_index=True) if rival_frames else pd.DataFrame(),
        win_share=pd.concat(share_frames, ignore_index=True) if share_frames else pd.DataFrame(),
        sweeps=results,
    )
