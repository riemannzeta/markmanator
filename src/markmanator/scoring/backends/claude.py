"""Elicitation backend: Claude agents state log Bayes factors with reasons.

The Claude API returns no token log probabilities, so this backend elicits
judgments on a stated scale instead of computing likelihoods. Responses are
constrained to a JSON schema with structured outputs.

Optional server-side refusal fallback lets a different model answer a
declined request. Because that changes the agent, every result carries the
model that actually served it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class Refused(RuntimeError):
    """The model (and any fallback) declined the request."""


class Incomplete(RuntimeError):
    """The response stopped before producing valid output."""


@dataclass(frozen=True)
class Elicited:
    data: dict[str, Any]
    model: str  # the model that served the response


class ClaudeElicitor:
    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "high",
        max_tokens: int = 16000,
        fallbacks: str | None = "default",
        client: Any = None,
    ) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks

    @classmethod
    def from_config(cls, cfg: dict[str, Any], client: Any = None) -> ClaudeElicitor:
        return cls(
            model=cfg["model"],
            effort=cfg["effort"],
            max_tokens=cfg["max_tokens"],
            fallbacks=cfg.get("fallbacks"),
            client=client,
        )

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited:
        kwargs: dict[str, Any] = {}
        if self.fallbacks:
            kwargs = {"betas": [FALLBACK_BETA], "fallbacks": self.fallbacks}
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
            messages=[{"role": "user", "content": prompt}],
            **kwargs,
        )
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise Refused(f"declined: {getattr(details, 'category', None)}")
        if response.stop_reason == "max_tokens":
            raise Incomplete("hit max_tokens before finishing the JSON output")
        text = next(b.text for b in response.content if b.type == "text")
        return Elicited(data=json.loads(text), model=response.model)
