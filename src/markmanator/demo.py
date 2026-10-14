"""A synthetic term whose answer depends on doctrine.

The disputed term "fastener" has three candidate constructions. Ordinary
usage and dictionaries favor the broad reading; the embodiments and
"present invention" passages favor the narrow one. Measurements are drawn
from known per-candidate scores plus agent noise, so tests can check that the
pipeline recovers them. The data are invented and describe no real case.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from markmanator.scoring.bayes_factor import measurement_id
from markmanator.tables import BASE_PARAPHRASE, NO_BRANCH, conform

TERM = "demo-t1"
CANDIDATES = {
    "A": "any device that joins two parts",
    "B": "a threaded screw",
    "C": "a removable device that joins two parts",
}
# Per-passage scores s(m); log B(a, b) = s(a) - s(b).
PASSAGES = {
    "demo:p0003": (
        "background",
        "Prior assemblies loosened under vibration.",
        {"A": 0, "B": 0, "C": 0},
    ),
    "demo:p0005": (
        "present_invention",
        "The present invention provides a threaded fastener that resists loosening.",
        {"A": -0.5, "B": 0.5, "C": 0},
    ),
    "demo:p0011": (
        "embodiment",
        "In one embodiment, the fastener is a machine screw.",
        {"A": -0.75, "B": 0.75, "C": 0},
    ),
    "demo:p0012": (
        "embodiment",
        "The screw threads engage a tapped bore.",
        {"A": -0.75, "B": 0.75, "C": 0},
    ),
    "demo:p0014": (
        "embodiment",
        "Thread pitch may be selected to suit the load.",
        {"A": -0.75, "B": 0.75, "C": 0},
    ),
    "demo:c002": (
        "other_claims",
        "The assembly of claim 1, wherein the fastener is threaded.",
        {"A": 0.3, "B": -0.6, "C": 0.3},
    ),
    "demo:x001": (
        "extrinsic",
        "Dictionary: fastener, a device that closes or secures something.",
        {"A": 1.0, "B": -1.0, "C": 0},
    ),
}
PRIORS = {
    "ordinary": {"A": 0.60, "B": 0.25, "C": 0.15},
    "dictionary": {"A": 0.70, "B": 0.20, "C": 0.10},
}
AGENTS = [f"agent-{i}" for i in range(1, 6)]


def true_scores() -> pd.DataFrame:
    """Channel scores the pipeline should recover, zero-mean per channel."""
    rows = {}
    for channel, _, s in PASSAGES.values():
        rows.setdefault(channel, {c: 0.0 for c in CANDIDATES})
        for c, v in s.items():
            rows[channel][c] += v
    df = pd.DataFrame(rows)
    return df - df.mean()


def synthetic_tables(seed: int = 7, noise: float = 0.3) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    candidates = pd.DataFrame(
        {
            "cand_id": list(CANDIDATES),
            "term_id": TERM,
            "text": list(CANDIDATES.values()),
            "source": ["party_a", "party_b", "generated"],
            "axis": [None, None, "intermediate"],
            "cluster_id": list(CANDIDATES),
        }
    )
    passages = pd.DataFrame(
        {
            "passage_id": list(PASSAGES),
            "patent_no": "demo",
            "text": [p[1] for p in PASSAGES.values()],
            "channel": [p[0] for p in PASSAGES.values()],
            "channel_agreement": 1.0,
            "section": None,
        }
    )
    pairs = [("A", "B"), ("A", "C"), ("B", "C")]
    meas = []
    for paraphrase, shift in ((BASE_PARAPHRASE, 0.0), ("para-1", 0.1)):
        for agent in AGENTS:
            for a, b in pairs:
                for pid, (_, _, s) in PASSAGES.items():
                    log_bf = s[a] - s[b] + shift * np.sign(s[a] - s[b]) + rng.normal(0, noise)
                    meas.append(
                        {
                            "meas_id": measurement_id(
                                TERM, a, b, pid, agent, "synthetic", paraphrase
                            ),
                            "term_id": TERM,
                            "cand_a": a,
                            "cand_b": b,
                            "passage_id": pid,
                            "agent_id": agent,
                            "model_family": "synthetic",
                            "model": "synthetic",
                            "prompt_id": "synthetic",
                            "paraphrase_id": paraphrase,
                            "synonym_branch": NO_BRANCH,
                            "p_same": np.nan,
                            "log_bf": log_bf,
                        }
                    )
    priors = []
    for source, dist in PRIORS.items():
        for agent in AGENTS:
            jitter = rng.normal(0, 0.1, size=len(dist))
            logp = np.log(list(dist.values())) + jitter
            logp -= np.log(np.exp(logp).sum())
            priors += [
                {
                    "term_id": TERM,
                    "cand_id": c,
                    "agent_id": agent,
                    "log_prior": lp,
                    "prior_source": source,
                }
                for c, lp in zip(dist, logp, strict=True)
            ]
    votes = [
        {"passage_id": pid, "agent_id": agent, "channel": ch}
        for pid, (ch, _, _) in PASSAGES.items()
        for agent in AGENTS
    ]
    # Two of five agents read the "present invention" passage as an embodiment.
    for v in votes:
        if v["passage_id"] == "demo:p0005" and v["agent_id"] in AGENTS[:2]:
            v["channel"] = "embodiment"
    return {
        "candidates": conform(candidates, "candidates"),
        "passages": conform(passages, "passages"),
        "measurements": conform(pd.DataFrame(meas), "measurements"),
        "priors": conform(pd.DataFrame(priors), "priors"),
        "channel_votes": conform(pd.DataFrame(votes), "channel_votes"),
    }
