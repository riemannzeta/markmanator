"""Elicitation backend: Claude agents state log Bayes factors with reasons.

The Claude API returns no token log probabilities, so this backend elicits
judgments on a stated scale instead of computing likelihoods. Responses are
constrained to a JSON schema with structured outputs.

Optional server-side refusal fallback lets a different model answer a
declined request. Because that changes the agent, every result carries the
model that actually served it.

A prompt may mark a cacheable prefix with `CACHE_MARK`: the text before the
mark becomes its own content block with a cache breakpoint. Bayes factor
prompts put a patent's passages there, so every term scored against the same
patent and agent reads them from the cache.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# The cloud environment reserves ANTHROPIC_API_KEY for Claude Code's own sign-in
# and does not pass it to sessions, so the project's key goes under its own name.
KEY_ENV = ["MARKMANATOR_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"]
# A key not scoped to a workspace must name one on every request.
WORKSPACE_ENV = ["MARKMANATOR_ANTHROPIC_WORKSPACE_ID", "ANTHROPIC_WORKSPACE_ID"]
CACHE_MARK = "\n<<<cache>>>\n"


class Refused(RuntimeError):
    """The model (and any fallback) declined the request."""


class Incomplete(RuntimeError):
    """The response stopped before producing valid output."""


@dataclass(frozen=True)
class Elicited:
    data: dict[str, Any]
    model: str  # the model that served the response
    usage: dict[str, int] | None = None  # token counts, when the backend reports them
    backend: str = "api"  # "api", or "claude_code" for Claude Code on a plan's limits


class ClaudeElicitor:
    backend = "api"

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "high",
        max_tokens: int = 64000,
        fallbacks: str | None = "default",
        client: Any = None,
        max_retries: int = 8,
        stream_retries: int = 3,
    ) -> None:
        if client is None:
            import anthropic

            from markmanator.ingest.http import first_env

            key = first_env(KEY_ENV)
            if not key:
                raise RuntimeError(f"no Anthropic API key: set one of {KEY_ENV}")
            workspace = first_env(WORKSPACE_ENV)
            headers = {"anthropic-workspace-id": workspace} if workspace else None
            client = anthropic.Anthropic(
                api_key=key, max_retries=max_retries, default_headers=headers
            )
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks
        self.stream_retries = stream_retries

    @classmethod
    def from_config(cls, cfg: dict[str, Any], client: Any = None) -> ClaudeElicitor:
        return cls(
            model=cfg["model"],
            effort=cfg["effort"],
            max_tokens=cfg["max_tokens"],
            fallbacks=cfg.get("fallbacks"),
            client=client,
            max_retries=cfg.get("max_retries", 8),
        )

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited:
        kwargs: dict[str, Any] = {}
        if self.fallbacks:
            kwargs = {"betas": [FALLBACK_BETA], "fallbacks": self.fallbacks}
        # Streamed, so a long answer (or long thinking) cannot hit an HTTP timeout.
        # The SDK retries a failed request but not a stream cut off midway, which
        # happened to about 1% of the pilot's requests, so those are retried here.
        import httpx2

        for attempt in range(self.stream_retries + 1):
            try:
                with self.client.beta.messages.stream(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    output_config={
                        "effort": self.effort,
                        "format": {"type": "json_schema", "schema": schema},
                    },
                    messages=[{"role": "user", "content": content_blocks(prompt)}],
                    **kwargs,
                ) as stream:
                    response = stream.get_final_message()
                break
            except httpx2.RemoteProtocolError:
                if attempt == self.stream_retries:
                    raise
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise Refused(f"declined: {getattr(details, 'category', None)}")
        if response.stop_reason == "max_tokens":
            raise Incomplete("hit max_tokens before finishing the JSON output")
        text = next(b.text for b in response.content if b.type == "text")
        return Elicited(data=json.loads(text), model=response.model, usage=_usage(response))


def content_blocks(prompt: str) -> list[dict[str, Any]]:
    """The prompt as text blocks, with a cache breakpoint after a marked prefix."""
    if CACHE_MARK not in prompt:
        return [{"type": "text", "text": prompt}]
    prefix, rest = prompt.split(CACHE_MARK, 1)
    return [
        {"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": rest},
    ]


def _usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    fields = [
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ]
    return {f: int(getattr(usage, f, 0) or 0) for f in fields}
