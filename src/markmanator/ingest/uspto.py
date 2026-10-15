"""USPTO Open Data Portal connector: bibliographic data, full text, file wrappers.

One search by patent number returns the application record, which carries
the CPC classes, filing and grant dates, and the URI of the grant's full-text
XML. The file-wrapper document list gives the prosecution history. Requests
take an `X-API-KEY` header (checked 2026-10-14).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx

from markmanator.config import Config
from markmanator.ingest.http import CachedClient, RateLimiter, first_env


def normalize_patent_no(text: str) -> str:
    """'8,566,960' -> '8566960'; 'RE45,123' -> 'RE45123'."""
    return re.sub(r"[^0-9A-Z]", "", text.upper())


class USPTO:
    def __init__(
        self,
        config: Config,
        raw_dir: Path,
        transport: httpx.BaseTransport | None = None,
        max_wait: float = 120.0,
    ):
        src = config["sources"]["uspto_odp"]
        self.search_url = src["base_url"]
        self.api_root = src["base_url"].split("/patent/")[0] + "/"
        self.raw_dir = Path(raw_dir) / "uspto"
        key = first_env(src.get("token_env"))
        if not key:
            raise RuntimeError(f"no USPTO ODP key; set {src.get('token_env')}")
        limiter = RateLimiter(
            src["rate_limits"], log_path=self.raw_dir / "requests.log", max_wait=max_wait
        )
        self.client = CachedClient(
            self.raw_dir, headers={src["auth_header"]: key}, limiter=limiter, transport=transport
        )

    def application(self, patent_no: str) -> dict[str, Any] | None:
        """The file-wrapper record for a granted patent, or None if no match."""
        number = normalize_patent_no(patent_no)
        body = self.client.get_json(
            self.search_url,
            {"q": f"applicationMetaData.patentNumber:{number}", "limit": 1},
            missing_ok=True,  # ODP answers 404 when nothing matches
        )
        bag = body.get("patentFileWrapperDataBag") or []
        return bag[0] if body.get("count") and bag else None

    def grant_xml(self, record: dict[str, Any]) -> Path | None:
        """The grant's full-text XML (claims and description), cached under raw/."""
        meta = record.get("grantDocumentMetaData") or {}
        uri = meta.get("fileLocationURI")
        if not uri:
            return None
        number = record["applicationMetaData"]["patentNumber"]
        return self.client.get_file(uri, self.raw_dir / "grants" / f"{number}.xml")

    def documents(self, application_no: str) -> list[dict[str, Any]]:
        """The prosecution history's document list (PDF download links included)."""
        url = f"{self.api_root}patent/applications/{application_no}/documents"
        return self.client.get_json(url).get("documentBag") or []


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    """The fields the cases and patents tables need from an application record."""
    meta = record["applicationMetaData"]
    cpc = [re.sub(r"\s+", " ", c).strip() for c in meta.get("cpcClassificationBag") or []]
    return {
        "patent_no": meta.get("patentNumber"),
        "application_no": record.get("applicationNumberText"),
        "title": meta.get("inventionTitle"),
        "filing_date": meta.get("filingDate"),
        "effective_filing_date": meta.get("effectiveFilingDate"),
        "grant_date": meta.get("grantDate"),
        "cpc": cpc,
    }
