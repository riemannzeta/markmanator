"""Stage 7: dispersion, paraphrase stability, loop coherence, channel agreement, SNR.

Low dispersion shows only that agents agree with one another; whether they
agree with courts is tested separately, in validation.
"""

from __future__ import annotations

import pandas as pd

from markmanator.aggregate.posterior import build_evidence
from markmanator.aggregate.regimes import Regime
from markmanator.config import Config
from markmanator.diagnostics.agreement import channel_agreement
from markmanator.diagnostics.dispersion import pair_dispersion, passage_dispersion
from markmanator.diagnostics.loops import loop_coherence
from markmanator.diagnostics.paraphrase import (
    paraphrase_gate,
    paraphrase_stability,
    replicate_noise,
)
from markmanator.diagnostics.snr import signal_to_noise
from markmanator.tables import BASE_PARAPHRASE

__all__ = [
    "channel_agreement",
    "diagnose",
    "loop_coherence",
    "pair_dispersion",
    "paraphrase_gate",
    "paraphrase_stability",
    "passage_dispersion",
    "replicate_noise",
    "signal_to_noise",
]


def diagnose(
    tables: dict[str, pd.DataFrame], config: Config, regime: str = "phillips"
) -> dict[str, pd.DataFrame | dict]:
    m = tables["measurements"]
    stability = paraphrase_stability(m)
    # Posteriors rest on the canonical paraphrase; restated runs may cite
    # passages that were never tagged with a channel.
    base = m[m["paraphrase_id"] == BASE_PARAPHRASE]
    reg = Regime.from_config(config, regime)
    snr_rows = []
    for term_id, group in tables["candidates"].groupby("term_id", sort=True):
        evidence = build_evidence(
            term_id,
            sorted(group["cand_id"]),
            tables["priors"],
            base,
            tables["passages"],
            config.channels,
            prior_source=reg.prior_source,
            prior_fallback=reg.prior_fallback,
        )
        snr_rows.append(
            signal_to_noise(
                evidence,
                base,
                tables["passages"],
                reg,
                config["diagnostics"]["min_signal_to_noise"],
            )
        )
    votes = tables.get("channel_votes")
    return {
        "passage_dispersion": passage_dispersion(m, config.data),
        "pair_dispersion": pair_dispersion(m, config.data),
        "paraphrase": stability,
        "paraphrase_gate": paraphrase_gate(stability),
        "replicate_noise": replicate_noise(m),
        "loops": loop_coherence(m, config.data),
        "channel_agreement": (
            channel_agreement(votes, config.data)
            if votes is not None and not votes.empty
            else pd.DataFrame()
        ),
        "snr": pd.DataFrame(snr_rows),
    }
