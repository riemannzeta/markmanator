"""Scoring backends.

The elicitation backend asks Claude agents to state log Bayes factors with
reasons. It reaches Claude two ways: through the API (`api`, the default) or
through Claude Code's headless mode on a Claude plan's limits (`claude_code`).
`scoring.elicitation.backend` in the configuration picks one; `backend-check`
tests whether the second answers as the first does. Both satisfy `Elicitor`:
given a prompt and a JSON schema, return parsed data and the model that
answered. A likelihood backend, scoring log P(passage | "the drafter meant m")
with an open-weight model, was planned and then dropped.
"""

from __future__ import annotations

from typing import Any, Protocol

from markmanator.scoring.backends.claude import ClaudeElicitor, Elicited, Incomplete, Refused
from markmanator.scoring.backends.claude_code import ClaudeCodeElicitor, UsageLimit

__all__ = [
    "ClaudeCodeElicitor",
    "ClaudeElicitor",
    "Elicited",
    "Elicitor",
    "Incomplete",
    "Refused",
    "UsageLimit",
    "make_elicitor",
]


class Elicitor(Protocol):
    model: str

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited: ...


def make_elicitor(cfg: dict[str, Any]) -> ClaudeElicitor | ClaudeCodeElicitor:
    """The elicitor that `cfg["backend"]` names, from the elicitation settings."""
    backend = cfg.get("backend", "api")
    if backend == "api":
        return ClaudeElicitor.from_config(cfg)
    if backend == "claude_code":
        return ClaudeCodeElicitor.from_config(cfg)
    raise ValueError(f"unknown elicitation backend {backend!r}; known: api, claude_code")
