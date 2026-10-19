"""Elicitation backend: Claude Code's headless mode, on a Claude plan's limits.

`claude -p` sends the prompt and JSON schema that `ClaudeElicitor` sends, with
Claude Code's tools off and its system prompt replaced, so each request draws
on the plan's usage limits instead of API credit. What the model sees still
differs in three ways: Claude Code adds a one-line system prompt and a short
environment note after the prompt, and it returns the structured output
through a tool call rather than constrained decoding. `backend-check` measures
whether that changes the answers.

Claude Code signs in with a token from `claude setup-token`, which the cloud
environment holds under `TOKEN_ENV`; the child process reads it as
CLAUDE_CODE_OAUTH_TOKEN. The child gets a clean environment, because an API
key there would take precedence over the token, and the parent session's own
credentials, settings and memory files belong out of the request.

The prompt goes in as stream-json, so a prefix marked with `CACHE_MARK` keeps
its cache breakpoint, as it does through the API. Claude Code caches its own
blocks for an hour, and the API refuses a five-minute breakpoint before an
hour-long one, so the prefix's breakpoint asks for an hour too.

Each response reports how much of the plan's five-hour and weekly windows are
used. Once either reaches `plan_ceiling`, no further request is asked, so a
run leaves the rest of the plan to its owner; a ceiling of 1 or more never
stops a run. A request that draws on extra usage stops the run too, unless
`overage_budget_usd` allows extra usage: then each such request's cost, as
Claude Code reports it, is added to `overage_ledger`, a file that outlasts the
run, and the run stops once the ledger reaches the budget.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from markmanator.scoring.backends.claude import Elicited, Incomplete, Refused, content_blocks

log = logging.getLogger(__name__)

TOKEN_ENV = ["MARKMANATOR_CLAUDE_CODE_OAUTH_TOKEN"]
# What the child keeps from the parent: enough to run and to reach the network
# through a proxy. Credentials and Claude Code's own configuration stay behind.
PASS_ENV = [
    "PATH",
    "LANG",
    "LC_ALL",
    "TZ",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "NODE_EXTRA_CA_CERTS",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
]
# Context Claude Code would otherwise add to the request.
QUIET_ENV = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
USAGE_FIELDS = [
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
]
LIMIT_TEXT = re.compile(r"usage limit|hit your limit|limit reached|out of extra usage", re.I)
# `apiKeySource` values that mean the request ran on the plan, not an API key.
PLAN_SOURCES = {"none", "oauth"}
# Claude Code marks its own system prompt for an hour's caching.
CACHE_TTL = "1h"


class UsageLimit(RuntimeError):
    """The plan's limit stopped a request; nothing more is asked until a rerun."""


class ClaudeCodeElicitor:
    backend = "claude_code"

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "high",
        max_tokens: int = 64000,
        token: str | None = None,
        binary: str = "claude",
        timeout: float = 1800,
        raw_log: Path | None = None,
        plan_ceiling: float = 0.5,
        overage_budget_usd: float = 0.0,
        overage_ledger: Path | None = None,
        run: Callable[..., Any] | None = None,
    ) -> None:
        if token is None:
            from markmanator.ingest.http import first_env

            token = first_env(TOKEN_ENV)
        if not token and run is None:
            raise RuntimeError(
                f"no Claude Code token: set {TOKEN_ENV[0]} to the output of `claude setup-token`"
            )
        self.token = token
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.binary = binary
        self.timeout = timeout
        self.raw_log = raw_log
        self.plan_ceiling = plan_ceiling
        if overage_budget_usd > 0 and overage_ledger is None:
            raise ValueError("an extra-usage budget needs an overage_ledger to keep its count")
        self.overage_budget_usd = overage_budget_usd
        self.overage_ledger = overage_ledger
        self.run = run or subprocess.run
        self.halted = ""
        self._lock = threading.Lock()
        # One empty working directory for every request, so the environment
        # note Claude Code appends reads the same each time.
        self.workdir = Path(tempfile.gettempdir()) / "markmanator-claude-code" / "work"
        self.workdir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_config(
        cls, cfg: dict[str, Any], run: Callable[..., Any] | None = None
    ) -> ClaudeCodeElicitor:
        raw_log = cfg.get("raw_log")
        return cls(
            model=cfg["model"],
            effort=cfg["effort"],
            max_tokens=cfg["max_tokens"],
            raw_log=Path(raw_log) if raw_log else None,
            plan_ceiling=cfg.get("plan_ceiling", 0.5),
            overage_budget_usd=cfg.get("overage_budget_usd", 0.0),
            overage_ledger=Path(cfg["overage_ledger"]) if cfg.get("overage_ledger") else None,
            run=run,
        )

    def command(self, schema: dict[str, Any]) -> list[str]:
        return [
            self.binary,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            self.model,
            "--effort",
            self.effort,
            "--tools",
            "",
            "--system-prompt",
            "",
            "--json-schema",
            json.dumps(schema),
            "--no-session-persistence",
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--disable-slash-commands",
        ]

    def environment(self, home: Path) -> dict[str, str]:
        env = {k: os.environ[k] for k in PASS_ENV if k in os.environ}
        env |= QUIET_ENV | {
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "CLAUDE_CODE_OAUTH_TOKEN": self.token or "",
            "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(self.max_tokens),
        }
        if self.raw_log:
            self.raw_log.mkdir(parents=True, exist_ok=True)
            env["OTEL_LOG_RAW_API_BODIES"] = f"file:{self.raw_log}"
        return env

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited:
        if self.halted:
            raise UsageLimit(self.halted)
        blocks = content_blocks(prompt)
        for block in blocks:
            if "cache_control" in block:
                block["cache_control"] = block["cache_control"] | {"ttl": CACHE_TTL}
        message = {"type": "user", "message": {"role": "user", "content": blocks}}
        # A fresh home per request: concurrent processes never share config files.
        with tempfile.TemporaryDirectory(prefix="markmanator-cc-") as home:
            proc = self.run(
                self.command(schema),
                input=json.dumps(message) + "\n",
                capture_output=True,
                text=True,
                env=self.environment(Path(home)),
                cwd=self.workdir,
                timeout=self.timeout,
            )
        events = []
        for line in proc.stdout.splitlines():
            if line.startswith("{"):
                events.append(json.loads(line))
        init = next((e for e in events if e.get("subtype") == "init"), {})
        if init.get("apiKeySource", "none") not in PLAN_SOURCES:
            # Billed to an API key instead of the plan: stop before another request.
            self._halt(f"Claude Code signed in with {init['apiKeySource']}, not the plan token")
            raise RuntimeError(self.halted)
        result = next((e for e in reversed(events) if e.get("type") == "result"), None)
        if result is None:
            tail = (proc.stderr or "")[-500:]
            raise RuntimeError(f"claude -p gave no result (exit {proc.returncode}): {tail}")
        overage = False
        for event in events:
            if event.get("type") == "rate_limit_event":
                log.info("rate limit event: %s", json.dumps(event)[:500])
                info = event.get("rate_limit_info") or {}
                overage = overage or bool(info.get("isUsingOverage"))
                self._watch_plan(info)
        if overage:
            self._charge(float(result.get("total_cost_usd") or 0.0))
        errors = {e["error"] for e in events if e.get("type") == "assistant" and e.get("error")}
        if result.get("is_error") or result.get("subtype") != "success":
            self._fail(result, errors)
        if result.get("stop_reason") == "refusal":
            raise Refused("declined")
        data = result.get("structured_output")
        if not isinstance(data, dict):
            raise Incomplete("claude -p returned no structured output")
        return Elicited(
            data=data,
            model=_served_model(result, self.model),
            usage=_usage(result),
            backend=self.backend,
        )

    def _fail(self, result: dict[str, Any], errors: set[str]) -> None:
        text = result.get("result") or "; ".join(result.get("errors") or []) or "unknown error"
        status = result.get("api_error_status")
        if status == 429 or errors & {"rate_limit", "billing_error"} or LIMIT_TEXT.search(text):
            self._halt(f"plan limit: {text}")
            raise UsageLimit(text)
        if status in (401, 403) or errors & {"authentication_failed", "oauth_org_not_allowed"}:
            self._halt(f"sign-in failed: {text}")
            raise RuntimeError(f"Claude Code could not sign in: {text}")
        if result.get("subtype") == "error_max_structured_output_retries" or (
            "max_output_tokens" in errors
        ):
            raise Incomplete(text)
        raise RuntimeError(f"claude -p failed: {text}")

    def _watch_plan(self, info: dict[str, Any]) -> None:
        """Stop asking once the plan is used up to the ceiling or spills into extra usage.

        The request that reports it has already been paid for, so its answer
        is kept; only later requests are refused.
        """
        if info.get("isUsingOverage") and self.overage_budget_usd <= 0:
            self._halt("plan limit: a request drew on extra usage")
        if self.plan_ceiling >= 1:
            return
        for window, state in (info.get("unifiedWindows") or {}).items():
            used = state.get("utilization")
            if used is not None and used >= self.plan_ceiling:
                ceiling = f"{self.plan_ceiling:.0%}"
                self._halt(f"plan ceiling: {window} window {used:.0%} used (ceiling {ceiling})")

    def _charge(self, cost: float) -> None:
        """Add one extra-usage request's cost to the ledger; stop at the budget."""
        if self.overage_ledger is None:
            return
        with self._lock:
            self.overage_ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.overage_ledger.open("a") as f:
                f.write(json.dumps({"cost_usd": cost}) + "\n")
            spent = overage_spent(self.overage_ledger)
        if spent >= self.overage_budget_usd:
            budget = f"${self.overage_budget_usd:.2f}"
            self._halt(f"extra-usage budget: ${spent:.2f} spent (budget {budget})")

    def _halt(self, reason: str) -> None:
        with self._lock:
            self.halted = self.halted or reason


def overage_spent(ledger: Path) -> float:
    """Dollars of extra usage the ledger records."""
    if not ledger.exists():
        return 0.0
    return sum(json.loads(line)["cost_usd"] for line in ledger.read_text().splitlines() if line)


def _served_model(result: dict[str, Any], requested: str) -> str:
    """The model that wrote most of the output, from Claude Code's per-model usage."""
    usage = result.get("modelUsage") or {}
    if not usage:
        return requested
    return max(usage, key=lambda m: usage[m].get("outputTokens") or 0)


def _usage(result: dict[str, Any]) -> dict[str, int]:
    usage = result.get("usage") or {}
    out = {f: int(usage.get(f) or 0) for f in USAGE_FIELDS}
    out["thinking_tokens"] = int(
        (usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0
    )
    out["turns"] = int(result.get("num_turns") or 0)
    return out
