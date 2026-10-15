"""Cached, rate-limited HTTP for the ingestion connectors.

Every response is written to disk under the source's raw-data directory and
served from there on later calls, so a rerun costs no quota. A rolling-window
limiter keeps each source under its published limits. The limiter logs request
times to disk, so separate runs share one budget.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import httpx


class BudgetExhausted(RuntimeError):
    """The next request would wait longer than the caller allows."""


class RateLimiter:
    """Rolling windows of (max requests, seconds), persisted to a log file."""

    def __init__(
        self,
        windows: Sequence[Sequence[float]],
        log_path: Path | None = None,
        max_wait: float = 120.0,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.windows = [(int(n), float(s)) for n, s in windows]
        self.log_path = log_path
        self.max_wait = max_wait
        self.clock, self.sleep = clock, sleep
        self.stamps: list[float] = []
        if log_path is not None and log_path.exists():
            self.stamps = [float(x) for x in log_path.read_text().split()]

    def wait_time(self) -> float:
        now = self.clock()
        horizon = max((s for _, s in self.windows), default=0.0)
        self.stamps = [t for t in self.stamps if now - t < horizon]
        wait = 0.0
        for n, seconds in self.windows:
            recent = [t for t in self.stamps if now - t < seconds]
            if len(recent) >= n:
                wait = max(wait, recent[len(recent) - n] + seconds - now)
        return wait

    def acquire(self) -> None:
        wait = self.wait_time()
        if wait > self.max_wait:
            raise BudgetExhausted(f"rate limit reached; next request allowed in {wait:.0f} s")
        if wait > 0:
            self.sleep(wait)
        self.stamps.append(self.clock())
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.write_text("\n".join(f"{t:.3f}" for t in self.stamps) + "\n")

    def remaining(self) -> dict[str, int]:
        """Requests left in each window, keyed by window length."""
        now = self.clock()
        return {
            f"{int(s)}s": n - sum(1 for t in self.stamps if now - t < s) for n, s in self.windows
        }


def first_env(names: str | Sequence[str] | None) -> str:
    """The value of the first set environment variable among `names`."""
    if not names:
        return ""
    for name in [names] if isinstance(names, str) else names:
        if os.environ.get(name):
            return os.environ[name]
    return ""


def _retry_after(response: httpx.Response, default: float) -> float:
    try:
        return float(response.headers.get("Retry-After", default))
    except ValueError:
        return default


class CachedClient:
    """GETs JSON and files through a disk cache and a rate limiter."""

    def __init__(
        self,
        cache_dir: Path,
        headers: dict[str, str] | None = None,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60.0,
        retries_429: int = 3,
        backoff: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.cache_dir = Path(cache_dir)
        self.limiter = limiter
        self.retries_429, self.backoff, self.sleep = retries_429, backoff, sleep
        self.http = httpx.Client(
            headers=headers or {}, transport=transport, timeout=timeout, follow_redirects=True
        )
        self.requests_made = 0

    @staticmethod
    def key(url: str, params: dict[str, Any] | None = None) -> str:
        canonical = json.dumps([url, sorted((params or {}).items())], default=str)
        return hashlib.sha256(canonical.encode()).hexdigest()[:24]

    def _get(self, url: str, params: dict[str, Any] | None, limited: bool) -> httpx.Response:
        for attempt in range(self.retries_429 + 1):
            if limited and self.limiter is not None:
                self.limiter.acquire()
            self.requests_made += 1
            response = self.http.get(url, params=params)
            if response.status_code != 429 or attempt == self.retries_429:
                break
            # The server's window can run ahead of ours; back off and retry.
            self.sleep(_retry_after(response, default=self.backoff * 2**attempt))
        response.raise_for_status()
        return response

    def get_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        limited: bool = True,
        missing_ok: bool = False,
    ) -> dict[str, Any]:
        """The decoded body; with `missing_ok`, a 404 is cached as {}."""
        path = self.cache_dir / "json" / f"{self.key(url, params)}.json"
        if path.exists():
            return json.loads(path.read_text())["body"]
        try:
            body = self._get(url, params, limited).json()
        except httpx.HTTPStatusError as exc:
            if not (missing_ok and exc.response.status_code == 404):
                raise
            body = {}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"url": url, "params": params, "body": body}))
        return body

    def get_file(self, url: str, dest: Path, limited: bool = True) -> Path:
        if dest.exists() and dest.stat().st_size > 0:
            return dest
        content = self._get(url, None, limited).content
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return dest
