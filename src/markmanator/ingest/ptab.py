"""Inter partes review papers in which a patent owner argues what its claims mean.

A patent owner's statements in an IPR can disclaim claim scope as statements
during prosecution do (Aylus Networks v. Apple, Fed. Cir. 2017). The papers
that carry them are the preliminary response, the response, and the
sur-replies. Briefs on discretionary denial argue whether the Board should
hear the case, not what the claims mean, so they are left out, as are the
petitioner's papers and the Board's decisions, which state no patent owner's
position.

The Open Data Portal's PTAB API lists each patent's trials and each trial's
papers (checked 2026-10-19). A paper's download link redirects to a signed
URL that may be fetched only 20 times a year, so every paper is cached under
raw/ptab/. Most papers carry a text layer, which `pdf_pages` reads with
pdftotext; a scanned paper, whose pages yield almost no words, is read as a
PDF document instead.
"""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator.ingest.uspto import USPTO, normalize_patent_no

log = logging.getLogger(__name__)

# The patent owner's papers worth reading, with the description the prompt gives.
KINDS = {
    "po_preliminary_response": "patent owner's preliminary response",
    "po_prelim_sur_reply": "patent owner's preliminary sur-reply",
    "po_response": "patent owner's response",
    "po_sur_reply": "patent owner's sur-reply",
}
# Pages with fewer words than this on average are scans without a text layer.
SCANNED_WORDS_PER_PAGE = 50
PAGE_SIZE = 100  # the API's largest page of results


def kind(doc: dict[str, Any]) -> str | None:
    """The patent owner's paper `doc` is, from its title, or None for any other paper.

    Older trials file every paper as a generic "Paper", so the title decides.
    """
    data = doc.get("documentData") or {}
    title = (data.get("documentTitleText") or "").lower()
    party = data.get("filingPartyCategory") or ""
    category = data.get("documentCategory") or ""
    number = data.get("documentNumber")
    if not party.startswith("PATENT OWN") or category in {"Exhibit", "Exhibits"}:
        return None
    if number is not None and float(number) >= 1000:  # exhibits are numbered from 2001
        return None
    if re.search(r"waiver|objection|motion|discretionary denial", title):
        return None
    if "preliminary" in title and re.search(r"sur[- ]?reply", title):
        return "po_prelim_sur_reply"
    if "preliminary response" in title or category == "POPR" or "po's preliminary" in title:
        return "po_preliminary_response"
    if re.search(r"sur[- ]?reply", title) and not re.search(r"rpi|privity", title):
        return "po_sur_reply"
    if re.search(r"patent owner'?s? response", title) or (
        category == "RESPONSE" and "response" in title and "director" not in title
    ):
        return "po_response"
    return None


def trials(uspto: USPTO, patent_no: str) -> list[str]:
    """The trial numbers of every PTAB trial on the patent."""
    body = uspto.client.get_json(
        f"{uspto.api_root}patent/trials/proceedings/search",
        {"q": f"patentOwnerData.patentNumber:{normalize_patent_no(patent_no)}", "limit": 100},
        missing_ok=True,  # 404 when the patent has no trial
    )
    return sorted(t["trialNumber"] for t in body.get("patentTrialProceedingDataBag") or [])


def trial_papers(uspto: USPTO, trial_number: str) -> list[dict[str, Any]]:
    """Every paper listed for one trial."""
    bag: list[dict[str, Any]] = []
    while True:
        body = uspto.client.get_json(
            f"{uspto.api_root}patent/trials/documents/search",
            {"q": f"trialNumber:{trial_number}", "limit": PAGE_SIZE, "offset": len(bag)},
            missing_ok=True,
        )
        page = body.get("patentTrialDocumentDataBag") or []
        bag += page
        if not page or len(bag) >= body.get("count", 0):
            return bag


def pdf_pages(path: Path) -> list[str]:
    """The text of each page, by pdftotext; scanned pages come back nearly empty."""
    out = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", str(path), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pages = out.split("\f")
    return pages[:-1] if pages and not pages[-1].strip() else pages


def ipr_documents(uspto: USPTO, patent_no: str, before: str | None = None) -> pd.DataFrame:
    """The patent owner's IPR papers on the patent, filed before `before` (ISO date).

    The cutoff keeps out papers that postdate the ruling a test scores, since
    such papers can quote it. Papers are downloaded under raw/ptab/<trial>/.
    """
    rows = []
    for trial in trials(uspto, patent_no):
        for doc in trial_papers(uspto, trial):
            k = kind(doc)
            data = doc.get("documentData") or {}
            date = (data.get("documentFilingDate") or "")[:10]
            if k is None or not data.get("fileDownloadURI") or (before and date >= before):
                continue
            dest = uspto.raw_dir.parent / "ptab" / trial / f"{data['documentIdentifier']}.pdf"
            path = uspto.client.get_file(data["fileDownloadURI"], dest)
            pages = pdf_pages(path)
            words = sum(len(p.split()) for p in pages)
            rows.append(
                {
                    "patent_no": patent_no,
                    "trial_number": trial,
                    "doc_id": str(data["documentIdentifier"]),
                    "kind": k,
                    "description": KINDS[k],
                    "date": date,
                    "pages": len(pages),
                    "scanned": words < SCANNED_WORDS_PER_PAGE * max(len(pages), 1),
                    "path": str(path),
                }
            )
    columns = ["patent_no", "trial_number", "doc_id", "kind", "description", "date", "pages"]
    if not rows:
        return pd.DataFrame(columns=[*columns, "scanned", "path"])
    docs = pd.DataFrame(rows).drop_duplicates("doc_id")
    return docs.sort_values(["date", "trial_number", "doc_id"], ignore_index=True)
