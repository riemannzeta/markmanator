"""Agent dispersion: the spread of log B across agents for the same evidence."""

from __future__ import annotations

import numpy as np
import pandas as pd

from markmanator.aggregate.potentials import orient
from markmanator.tables import BASE_PARAPHRASE

PAIR = ["term_id", "cand_a", "cand_b"]


def base_measurements(measurements: pd.DataFrame) -> pd.DataFrame:
    """Oriented measurements of the canonical paraphrase only."""
    return orient(measurements[measurements["paraphrase_id"] == BASE_PARAPHRASE])


def agent_totals(measurements: pd.DataFrame) -> pd.DataFrame:
    """Each agent's total log B per pair, summed over passages (λ-free).

    Replicates within an agent (e.g. repeated prompts) are averaged per passage
    first.
    """
    m = base_measurements(measurements)
    per_passage = m.groupby([*PAIR, "agent_id", "model_family", "passage_id"], as_index=False)[
        "log_bf"
    ].mean()
    return per_passage.groupby([*PAIR, "agent_id", "model_family"], as_index=False)["log_bf"].sum()


def _flag(mean: pd.Series, sd: pd.Series, cfg: dict) -> pd.Series:
    return (sd > cfg["sd_over_abs_mean"] * mean.abs()) | (sd > cfg["sd_absolute"])


def passage_dispersion(measurements: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Mean, SD, and flag of log B across agents, per pair and passage."""
    cfg = config["diagnostics"]
    m = base_measurements(measurements)
    per_agent = m.groupby([*PAIR, "passage_id", "agent_id"], as_index=False)["log_bf"].mean()
    out = per_agent.groupby([*PAIR, "passage_id"])["log_bf"].agg(
        n_agents="count", mean="mean", sd="std"
    )
    out = out.reset_index()
    out["flag"] = _flag(out["mean"], out["sd"], cfg["dispersion"])
    out["too_few_agents"] = out["n_agents"] < cfg["min_agents_per_measurement"]
    return out


def pair_dispersion(measurements: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Dispersion of each pair's total log B across agents, within and across families.

    Agents sharing training data err together, so agreement across model
    families is the stronger evidence; both spreads are reported.
    """
    cfg = config["diagnostics"]
    totals = agent_totals(measurements)
    rows = []
    for key, g in totals.groupby(PAIR):
        fam_means = g.groupby("model_family")["log_bf"].mean()
        within = g.groupby("model_family")["log_bf"].std(ddof=1).dropna()
        rows.append(
            {
                **dict(zip(PAIR, key, strict=True)),
                "n_agents": len(g),
                "n_families": g["model_family"].nunique(),
                "mean": g["log_bf"].mean(),
                "sd": g["log_bf"].std(ddof=1),
                "sd_within_family": float(np.sqrt((within**2).mean())) if len(within) else np.nan,
                "sd_across_family": fam_means.std(ddof=1) if len(fam_means) > 1 else np.nan,
            }
        )
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["flag"] = _flag(out["mean"], out["sd"], cfg["dispersion"])
    out["too_few_agents"] = out["n_agents"] < cfg["min_agents_per_measurement"]
    return out
