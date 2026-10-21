"""The file-wrapper papers that can narrow a claim term, from the USPTO.

Disclaimer narrows a claim when the applicant clearly disavows scope during
prosecution (Omega Engineering v. Raytek, Fed. Cir. 2003). The papers that
carry such statements are the applicant's remarks and amendments, the
examiner's reasons for allowance, and interview summaries. The Open Data
Portal serves them as scanned PDFs, so a model reads them page by page.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from markmanator.ingest.uspto import USPTO

log = logging.getLogger(__name__)

# Document codes worth reading, with the description the prompt gives.
CODES = {
    "REM": "applicant's remarks made in an amendment",
    "NOA": "notice of allowance, with any reasons for allowance",
    "EXIN": "examiner interview summary",
    "A...": "amendment after a non-final rejection",
    "A.NE": "amendment after a final rejection",
    "AMSB": "amendment filed with a request for continued examination",
}
MAX_PAGES = 100  # a document block holds at most 100 pages


def wrapper_documents(uspto: USPTO, patent_no: str) -> pd.DataFrame:
    """The patent's readable file-wrapper papers, downloaded under raw/uspto/wrapper/.

    One-page amendment forms carry no argument and are left out.
    """
    record = uspto.application(patent_no)
    if record is None:
        return pd.DataFrame()
    application_no = record["applicationNumberText"]
    rows: list[dict[str, Any]] = []
    for doc in uspto.documents(application_no):
        code = doc.get("documentCode")
        pdf = next(
            (o for o in doc.get("downloadOptionBag") or [] if o.get("mimeTypeIdentifier") == "PDF"),
            None,
        )
        if code not in CODES or pdf is None:
            continue
        pages = int(pdf.get("pageTotalQuantity") or 0)
        if pages > MAX_PAGES or (code.startswith("A") and pages <= 1):
            continue
        dest = uspto.raw_dir / "wrapper" / patent_no / f"{doc['documentIdentifier']}.pdf"
        path = uspto.client.get_file(pdf["downloadUrl"], dest)
        rows.append(
            {
                "patent_no": patent_no,
                "application_no": application_no,
                "doc_id": doc["documentIdentifier"],
                "code": code,
                "description": CODES[code],
                "date": (doc.get("officialDate") or "")[:10],
                "pages": pages,
                "path": str(path),
            }
        )
    if not rows:  # an old wrapper may hold no readable paper of these kinds
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(["date", "doc_id"], ignore_index=True)
