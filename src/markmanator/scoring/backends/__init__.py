"""Scoring backends.

Two backends are planned. The elicitation backend (`claude`) asks Claude agents
to state log Bayes factors with reasons. The likelihood backend will score
log P(passage | "the drafter meant m") directly with an open-weight model run
locally; it is not built yet (see docs/phase0_gate.md). Both satisfy
`Elicitor`: given a prompt and a JSON schema, return parsed data and the model
that answered.
"""

from __future__ import annotations

from typing import Any, Protocol

from markmanator.scoring.backends.claude import ClaudeElicitor, Elicited, Incomplete, Refused

__all__ = ["ClaudeElicitor", "Elicited", "Elicitor", "Incomplete", "Refused"]


class Elicitor(Protocol):
    model: str

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited: ...
