"""Posterior over candidate constructions under a λ vector.

    log P(m | claim, spec) = log P(m | claim, ordinary usage)
                             + Σ_k λ_k s_k(m) − log Z

where s_k(m) is candidate m's score in channel k (see `potentials`) and Z
normalizes over the listed candidates. Probabilities are conditional on the
candidate set and on the stated λ.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.special import logsumexp

from markmanator.aggregate.potentials import ChannelScores, channel_scores


@dataclass(frozen=True)
class TermEvidence:
    """Everything the posterior needs for one term, before λ is applied."""

    term_id: str
    candidates: list[str]
    log_prior: pd.Series  # pooled, normalized log probabilities
    prior_source: str
    channel: ChannelScores

    def log_posterior(self, lam: np.ndarray) -> pd.Series:
        """Normalized log posterior for one channel-space λ vector."""
        x = self.log_prior.to_numpy() + self.channel.scores.to_numpy() @ lam
        return pd.Series(x - logsumexp(x), index=self.log_prior.index, name="log_posterior")

    def log_posterior_many(self, lams: np.ndarray) -> np.ndarray:
        """Normalized log posteriors, shape (n_lambda, n_candidates)."""
        x = self.log_prior.to_numpy()[None, :] + lams @ self.channel.scores.to_numpy().T
        return x - logsumexp(x, axis=1, keepdims=True)


def pooled_log_prior(
    priors: pd.DataFrame,
    candidates: list[str],
    source: str,
    fallback: str | None = None,
) -> tuple[pd.Series, str]:
    """Geometric pool of the agents' prior distributions over the candidates.

    Each agent's log priors are normalized over the candidate set, averaged
    across agents, and renormalized. Returns the pooled prior and the source
    actually used.
    """
    used = source
    p = priors[priors["prior_source"] == source]
    if p.empty and fallback is not None:
        used = fallback
        p = priors[priors["prior_source"] == fallback]
    if p.empty:
        raise ValueError(f"no priors with source {source!r} (fallback {fallback!r})")
    wide = p.pivot_table(index="agent_id", columns="cand_id", values="log_prior", aggfunc="mean")
    missing = [c for c in candidates if c not in wide.columns]
    if missing:
        raise ValueError(f"no prior elicited for candidates {missing}")
    wide = wide[candidates]
    incomplete = wide.index[wide.isna().any(axis=1)].tolist()
    if incomplete:
        raise ValueError(f"agents {incomplete} gave priors for only some candidates")
    x = wide.to_numpy()
    x = x - logsumexp(x, axis=1, keepdims=True)
    pooled = x.mean(axis=0)
    pooled = pooled - logsumexp(pooled)
    return pd.Series(pooled, index=pd.Index(candidates, name="cand_id"), name="log_prior"), used


def build_evidence(
    term_id: str,
    candidates: list[str],
    priors: pd.DataFrame,
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    channels: list[str],
    prior_source: str = "ordinary",
    prior_fallback: str | None = None,
    examples: pd.DataFrame | None = None,
    neutral: list[str] | None = None,
) -> TermEvidence:
    """Assemble one term's prior and channel scores from the stored tables.

    `examples` and `neutral` pass through to `channel_scores`.
    """
    priors = priors[priors["term_id"] == term_id]
    measurements = measurements[measurements["term_id"] == term_id]
    log_prior, used = pooled_log_prior(priors, candidates, prior_source, prior_fallback)
    scores = channel_scores(measurements, passages, candidates, channels, examples, neutral)
    return TermEvidence(
        term_id=term_id,
        candidates=list(candidates),
        log_prior=log_prior,
        prior_source=used,
        channel=scores,
    )


def log_odds(log_p: np.ndarray) -> np.ndarray:
    """log(p / (1 − p)) from log p, stable near p = 1."""
    log_p = np.asarray(log_p, dtype=float)
    return log_p - np.log(-np.expm1(np.minimum(log_p, -1e-300)))
