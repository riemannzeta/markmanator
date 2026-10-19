"""Stage 2b: tag each passage with a channel by agent vote.

Disagreement about the channel is recorded, not resolved away: a passage some
agents call a definition and others an embodiment can swing the result.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.diagnostics.agreement import channel_agreement
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing

log = logging.getLogger(__name__)


def channel_schema(channels: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "passages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "passage_id": {"type": "string"},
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
    template: str = "channel",
) -> pd.DataFrame:
    """One agent's channel votes, as rows of the channel_votes table."""
    template, _ = prompts.load(template)
    listing, ids = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        channels="\n".join(f"- {key}: {label}" for key, label in channels.items()),
        passages=listing,
    )
    result = elicitor.ask(prompt, channel_schema(list(channels)))
    known = set(ids)
    votes = {
        p["passage_id"]: p["channel"] for p in result.data["passages"] if p["passage_id"] in known
    }
    missing = known - set(votes)
    if missing:
        # A skipped passage gets no vote from this agent; agreement counts the rest.
        log.warning(
            "%s skipped %d passage(s), e.g. %s",
            agent["agent_id"],
            len(missing),
            sorted(missing)[:3],
        )
    voted = [i for i in ids if i in votes]
    return pd.DataFrame(
        {"passage_id": voted, "agent_id": agent["agent_id"], "channel": [votes[i] for i in voted]}
    )


def apply_votes(passages: pd.DataFrame, votes: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Set each passage's channel to the majority vote and record agreement."""
    agreed = channel_agreement(votes, config).set_index("passage_id")
    out = passages.drop(columns=["channel", "channel_agreement"]).copy()
    out["channel"] = out["passage_id"].map(agreed["channel"]).astype("string")
    out["channel_agreement"] = out["passage_id"].map(agreed["channel_agreement"]).astype(float)
    return out
