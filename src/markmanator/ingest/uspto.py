"""USPTO Open Data Portal connector: bibliographic data, grant full text, file wrapper.

Verified against the live API on 2026-10-14:

- `GET patent/applications/search?q=applicationMetaData.patentNumber:<n>` returns
  `patentFileWrapperDataBag`, whose record carries `applicationMetaData` (filing and
  grant dates, CPC classes) and `grantDocumentMetaData.fileLocationURI`, a link to the
  grant's full-text XML. That link redirects to data.uspto.gov.
- `GET patent/applications/<application number>/documents` lists the file wrapper,
  with PDF links that redirect to data-documents.uspto.gov.
- Authentication is an `X-API-KEY` header. The API sent no rate-limit headers, so the
  client throttles itself and backs off on HTTP 429.
- Searches for patents granted 1999-2004 returned 404, so ODP may not cover grants
  before 2005; those need another source for their text.

Raw responses are cached under `raw_dir`, so reruns never refetch.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from markmanator.config import secret
from markmanator.ingest.grant_xml import Grant, parse_grant
from markmanator.segment.passages import claim_passages, paragraph_passages


class NotFound(LookupError):
    pass


@dataclass(frozen=True)
class PatentRecord:
    patent_no: str
    application_no: str
    title: str
    filing_date: str
    effective_filing_date: str
    grant_date: str
    cpc_classes: list[str]
    grant_xml_url: str | None
    raw: dict[str, Any]

    @classmethod
    def from_bag(cls, bag: dict[str, Any]) -> PatentRecord:
        meta = bag.get("applicationMetaData", {})
        grant = bag.get("grantDocumentMetaData") or {}
        return cls(
            patent_no=str(meta.get("patentNumber", "")),
            application_no=str(bag.get("applicationNumberText", "")),
            title=meta.get("inventionTitle", ""),
            filing_date=meta.get("filingDate", ""),
            effective_filing_date=meta.get("effectiveFilingDate", meta.get("filingDate", "")),
            grant_date=meta.get("grantDate", ""),
            cpc_classes=[" ".join(c.split()) for c in meta.get("cpcClassificationBag", [])],
            grant_xml_url=grant.get("fileLocationURI"),
            raw=bag,
        )


class OdpClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.uspto.gov/api/v1/",
        min_interval_s: float = 1.0,
        max_retries: int = 4,
        raw_dir: str | Path | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        key = api_key or secret("USPTO_ODP_API_KEY")
        if not key:
            raise RuntimeError("set USPTO_ODP_API_KEY")
        self.base_url = base_url.rstrip("/") + "/"
        self.min_interval_s = min_interval_s
        self.max_retries = max_retries
        self.raw_dir = Path(raw_dir) if raw_dir else None
        self.http = client or httpx.Client(timeout=60)
        self.http.headers["X-API-KEY"] = key
        self._last = 0.0

    @classmethod
    def from_config(cls, src: dict[str, Any], raw_dir: str | Path | None = None) -> OdpClient:
        return cls(
            api_key=secret(src["token_env"]),
            base_url=src["base_url"],
            min_interval_s=src.get("min_interval_s", 1.0),
            raw_dir=raw_dir,
        )

    def _get(self, url: str, **kwargs: Any) -> httpx.Response:
        if not url.startswith("http"):
            url = self.base_url + url
        for attempt in range(self.max_retries + 1):
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            response = self.http.get(url, follow_redirects=True, **kwargs)
            if response.status_code != 429 or attempt == self.max_retries:
                break
            retry_after = response.headers.get("retry-after", "")
            time.sleep(float(retry_after) if retry_after.isdigit() else 2.0 ** (attempt + 1))
        if response.status_code == 404:
            raise NotFound(url)
        response.raise_for_status()
        return response

    def _cached(self, relpath: str, fetch) -> bytes:
        path = self.raw_dir / relpath if self.raw_dir else None
        if path is not None and path.exists():
            return path.read_bytes()
        data = fetch()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return data

    def patent(self, patent_no: str) -> PatentRecord:
        """The ODP record for a granted patent, by number (digits only)."""
        number = patent_no.replace(",", "").removeprefix("US").lstrip("0")

        def fetch() -> bytes:
            params = {"q": f"applicationMetaData.patentNumber:{number}", "limit": 1}
            return self._get("patent/applications/search", params=params).content

        payload = json.loads(self._cached(f"uspto/{number}/record.json", fetch))
        bags = payload.get("patentFileWrapperDataBag") or []
        if not bags:
            raise NotFound(f"patent {number}")
        return PatentRecord.from_bag(bags[0])

    def grant(self, record: PatentRecord) -> Grant:
        """Parsed full text of the grant."""
        if not record.grant_xml_url:
            raise NotFound(f"no grant full text for {record.patent_no}")
        xml = self._cached(
            f"uspto/{record.patent_no}/grant.xml", lambda: self._get(record.grant_xml_url).content
        )
        return parse_grant(xml)

    def documents(self, record: PatentRecord) -> pd.DataFrame:
        """The file wrapper's document list, one row per document."""
        app = record.application_no
        payload = json.loads(
            self._cached(
                f"uspto/{record.patent_no}/documents.json",
                lambda: self._get(f"patent/applications/{app}/documents").content,
            )
        )
        rows = []
        for doc in payload.get("documentBag", []):
            pdf = next(
                (
                    o
                    for o in doc.get("downloadOptionBag", [])
                    if o.get("mimeTypeIdentifier") == "PDF"
                ),
                {},
            )
            rows.append(
                {
                    "patent_no": record.patent_no,
                    "document_id": doc.get("documentIdentifier"),
                    "date": (doc.get("officialDate") or "")[:10],
                    "code": doc.get("documentCode"),
                    "description": doc.get("documentCodeDescriptionText"),
                    "direction": doc.get("directionCategory"),
                    "pdf_url": pdf.get("downloadUrl"),
                    "pages": pdf.get("pageTotalQuantity"),
                }
            )
        return pd.DataFrame(rows)


def patent_passages(grant: Grant) -> pd.DataFrame:
    """Description paragraphs and claims as rows of the passages table."""
    spec = paragraph_passages(grant.paragraphs, grant.patent_no)
    claims = claim_passages([c.text for c in grant.claims], grant.patent_no)
    return pd.concat([spec, claims], ignore_index=True)
