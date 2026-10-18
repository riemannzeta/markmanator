"""Per-candidate log-likelihood scores from pairwise Bayes factors.

Agents measure log B(a, b) = log P(spec | a) - log P(spec | b) for pairs of
candidates. A coherent set of measurements is the difference of per-candidate
scores s, so log B(a, b) = s_a - s_b. The least-squares fit of s to the
measured pairs (HodgeRank) recovers those scores; its residual is the part of
the measurements that no set of scores can explain, i.e. loop incoherence.

Scores are computed per channel and stored before any λ is applied, so every
regime reweights the same scores without re-querying models.

When the passages carry example keys (`scoring.features.example_keys`),
example passages with the same key count once, at their average: a restated
embodiment adds no evidence. Candidates that no pair measures, such as the
standing "some other construction", sit at the mean of the measured ones, so
the passages neither favor nor disfavor them against the average proposal.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from markmanator.tables import NO_BRANCH

# Channels whose passages are grouped by example key before summing.
GROUPED_CHANNELS = ("embodiment",)


@dataclass(frozen=True)
class ChannelScores:
    """Per-candidate scores (rows) by channel (columns), zero-mean per channel."""

    scores: pd.DataFrame
    residual_rms: pd.Series  # per channel; 0 when the pairwise data close every loop
    n_pairs: pd.Series  # per channel; number of distinct candidate pairs measured


def orient(measurements: pd.DataFrame) -> pd.DataFrame:
    """Order each pair so cand_a < cand_b, negating log B where swapped."""
    m = measurements.copy()
    swap = m["cand_a"] > m["cand_b"]
    m.loc[swap, ["cand_a", "cand_b"]] = m.loc[swap, ["cand_b", "cand_a"]].to_numpy()
    m.loc[swap, "log_bf"] = -m.loc[swap, "log_bf"]
    return m


def pair_channel_log_bf(
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    examples: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Sum over passages of the replicate-mean log B, per pair and channel.

    Replicates (agents, prompts, paraphrases) are averaged per passage, then
    passages are summed within each channel: independent passages multiply
    their Bayes factors. With `examples` (term_id, passage_id, example_key),
    passages of a grouped channel that share a key are averaged first, so
    each distinct example adds once.
    """
    branches = set(measurements["synonym_branch"].dropna()) - {NO_BRANCH}
    if branches:
        raise NotImplementedError(
            f"synonym branches {sorted(branches)} need the mismatch mixture (Phase 4)"
        )
    m = orient(measurements)
    m = m.merge(passages[["passage_id", "channel"]], on="passage_id", how="left")
    untagged = m.loc[m["channel"].isna(), "passage_id"].unique()
    if len(untagged):
        raise ValueError(f"measurements cite passages with no channel: {list(untagged)[:5]}")
    per_passage = m.groupby(["cand_a", "cand_b", "channel", "passage_id"], as_index=False)[
        "log_bf"
    ].mean()
    per_passage["unit"] = per_passage["passage_id"]
    if examples is not None and not examples.empty:
        terms = measurements["term_id"].unique()
        keys = examples[examples["term_id"].isin(terms)].drop_duplicates("passage_id")
        key = per_passage["passage_id"].map(keys.set_index("passage_id")["example_key"])
        grouped = per_passage["channel"].isin(GROUPED_CHANNELS) & key.notna()
        per_passage.loc[grouped, "unit"] = "example:" + key[grouped]
    per_unit = per_passage.groupby(["cand_a", "cand_b", "channel", "unit"], as_index=False)[
        "log_bf"
    ].mean()
    return per_unit.groupby(["cand_a", "cand_b", "channel"], as_index=False)["log_bf"].sum()


def _components(nodes: list[str], edges: list[tuple[str, str]]) -> list[set[str]]:
    parent = {n: n for n in nodes}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        parent[find(a)] = find(b)
    groups: dict[str, set[str]] = {}
    for n in nodes:
        groups.setdefault(find(n), set()).add(n)
    return list(groups.values())


def fit_potentials(candidates: list[str], pairs: pd.DataFrame) -> tuple[np.ndarray, float]:
    """Least-squares scores for one channel; returns (scores, residual RMS).

    `pairs` has columns cand_a, cand_b, log_bf. Scores are zero-mean. The
    comparison graph must connect every candidate, or relative scores across
    disconnected groups would be arbitrary.
    """
    index = {c: i for i, c in enumerate(candidates)}
    unknown = set(pairs["cand_a"]).union(pairs["cand_b"]) - set(index)
    if unknown:
        raise ValueError(f"pairs cite candidates outside the set: {sorted(unknown)}")
    edges = list(zip(pairs["cand_a"], pairs["cand_b"], strict=True))
    groups = _components(candidates, edges)
    if len(groups) > 1:
        raise ValueError(
            "comparison graph is disconnected; record log_bf = 0 explicitly for "
            f"non-discriminating evidence. Components: {[sorted(g) for g in groups]}"
        )
    d = np.zeros((len(pairs), len(candidates)))
    for row, (a, b) in enumerate(edges):
        d[row, index[a]] = 1.0
        d[row, index[b]] = -1.0
    y = pairs["log_bf"].to_numpy(dtype=float)
    scores, *_ = np.linalg.lstsq(d, y, rcond=None)
    scores = scores - scores.mean()
    residual = d @ scores - y
    return scores, float(np.sqrt(np.mean(residual**2)))


def channel_scores(
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    candidates: list[str],
    channels: list[str],
    examples: pd.DataFrame | None = None,
    neutral: list[str] | None = None,
) -> ChannelScores:
    """Fit per-candidate scores for every channel of one term.

    Channels with no measurements contribute zero scores: no evidence moves
    no odds. `neutral` candidates enter no pair; they score 0, the mean of
    the measured candidates' zero-mean scores.
    """
    neutral = [c for c in (neutral or []) if c in candidates]
    measured = [c for c in candidates if c not in neutral]
    pcl = pair_channel_log_bf(measurements, passages, examples)
    unknown = set(pcl["channel"]) - set(channels)
    if unknown:
        raise ValueError(f"passages tagged with unknown channels: {sorted(unknown)}")
    scores = pd.DataFrame(0.0, index=pd.Index(candidates, name="cand_id"), columns=channels)
    residual = pd.Series(0.0, index=channels)
    n_pairs = pd.Series(0, index=channels)
    for channel, group in pcl.groupby("channel"):
        s, r = fit_potentials(measured, group)
        scores.loc[measured, channel] = s
        residual[channel] = r
        n_pairs[channel] = len(group)
    return ChannelScores(scores=scores, residual_rms=residual, n_pairs=n_pairs)
