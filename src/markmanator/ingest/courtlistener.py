"""CourtListener connector: RECAP dockets and filings (Free Law Project).

The v4 REST API takes `Authorization: Token <key>`. Free accounts are limited
to 5 requests a minute, 50 an hour, and 125 a day (CourtListener API docs,
checked 2026-10-14); members get more, and the limits live in the
configuration. Filings already in the RECAP archive download from the public
storage bucket, which does not count against the API limits. This connector
never buys documents from PACER.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from markmanator.config import Config
from markmanator.ingest.http import CachedClient, RateLimiter, first_env


class CourtListener:
    def __init__(
        self,
        config: Config,
        raw_dir: Path,
        transport: httpx.BaseTransport | None = None,
        max_wait: float = 120.0,
    ):
        src = config["sources"]["courtlistener"]
        self.base_url = src["base_url"].rstrip("/") + "/"
        self.storage_url = src["storage_url"].rstrip("/") + "/"
        self.raw_dir = Path(raw_dir) / "courtlistener"
        token = first_env(src.get("token_env"))
        if not token:
            raise RuntimeError(f"no CourtListener token; set one of {src.get('token_env')}")
        limiter = RateLimiter(
            src["rate_limits"], log_path=self.raw_dir / "requests.log", max_wait=max_wait
        )
        self.api = CachedClient(
            self.raw_dir,
            headers={src["auth_header"]: f"{src['auth_scheme']} {token}"},
            limiter=limiter,
            transport=transport,
        )
        self.files = CachedClient(self.raw_dir, transport=transport)

    @property
    def limiter(self) -> RateLimiter:
        assert self.api.limiter is not None
        return self.api.limiter

    def get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = endpoint if endpoint.startswith("http") else self.base_url + endpoint
        return self.api.get_json(url, params)

    def search_recap(
        self, q: str, court: str | None, max_pages: int = 1, **params: Any
    ) -> list[dict[str, Any]]:
        """Dockets matching a RECAP search, each with its matching filings.

        Uses the search engine (`type=r`), which nests matching documents under
        each docket, so one request covers a page of dockets. `court=None`
        searches every court.
        """
        query = {"type": "r", "q": q, "order_by": "score desc"} | params
        if court:
            query["court"] = court
        results: list[dict[str, Any]] = []
        page = self.get("search/", query)
        for i in range(max_pages):
            results.extend(page.get("results", []))
            if i + 1 == max_pages or not page.get("next"):
                break
            page = self.get(page["next"])
        return results

    def download(self, filepath_local: str) -> Path:
        """A RECAP filing's PDF from the public bucket, cached under raw/."""
        dest = self.raw_dir / "pdf" / filepath_local
        return self.files.get_file(self.storage_url + filepath_local, dest, limited=False)
