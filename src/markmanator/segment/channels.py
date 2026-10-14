"""Stage 2b: tag each passage with a channel by agent vote.

Disagreement about the channel is recorded, not resolved away: a passage some
agents call a definition and others an embodiment can swing the result.
"""

from __future__ import annotations

import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.diagnostics.agreement import channel_agreement
from markmanator.scoring.backends import Elicitor


def channel_schema(passage_ids: list[str], channels: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "passages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "passage_id": {"type": "string", "enum": passage_ids},
                        "channel": {"type": "string", "enum": channels},
                    },
                    "required": ["passage_id", "channel"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["passages"],
        "additionalProperties": False,
    }


def elicit_channels(
    elicitor: Elicitor,
    agent: dict[str, Any],
    passages: pd.DataFrame,
    channels: dict[str, str],
) -> pd.DataFrame:
    """One agent's channel votes, as rows of the channel_votes table."""
    template, _ = prompts.load("channel")
    rows = passages[["passage_id", "text"]].to_records(index=False).tolist()
    random.Random(agent["order_seed"]).shuffle(rows)
    prompt = template.substitute(
        channels="\n".join(f"- {key}: {label}" for key, label in channels.items()),
        passages="\n\n".join(f"[{pid}] {text}" for pid, text in rows),
    )
    ids = sorted(pid for pid, _ in rows)
    result = elicitor.ask(prompt, channel_schema(ids, list(channels)))
    votes = {p["passage_id"]: p["channel"] for p in result.data["passages"]}
    missing = set(ids) - set(votes)
    if missing:
        raise ValueError(f"agent {agent['agent_id']} skipped passages {sorted(missing)[:5]}")
    return pd.DataFrame(
        {"passage_id": ids, "agent_id": agent["agent_id"], "channel": [votes[i] for i in ids]}
    )


def apply_votes(passages: pd.DataFrame, votes: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Set each passage's channel to the majority vote and record agreement."""
    agreed = channel_agreement(votes, config).set_index("passage_id")
    out = passages.drop(columns=["channel", "channel_agreement"]).copy()
    out["channel"] = out["passage_id"].map(agreed["channel"]).astype("string")
    out["channel_agreement"] = out["passage_id"].map(agreed["channel_agreement"]).astype(float)
    return out
