"""Read a USPTO grant full-text XML file into spec and claim passages.

Grant XML numbers each description paragraph (`<p num="0012">`); those numbers
become passage ids, so a passage can be cited the way courts cite the spec.
Each paragraph also carries the heading it falls under ("BACKGROUND", "SUMMARY
OF THE INVENTION"), which helps the channel taggers. Each claim is its own
passage, for the other-claims channel.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

_DOCTYPE = re.compile(r"<!DOCTYPE[^>\[]*(\[[^\]]*\])?\s*>")


@dataclass(frozen=True)
class Grant:
    patent_no: str
    title: str
    paragraphs: list[tuple[str, str, str]]  # (num, heading, text)
    claims: list[tuple[int, str]]  # (number, text)

    def claim(self, number: int) -> str:
        return next((text for n, text in self.claims if n == number), "")


def _text(element: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(element.itertext())).strip()


def parse_grant(path: str | Path, patent_no: str) -> Grant:
    raw = Path(path).read_text(encoding="utf-8")
    root = ET.fromstring(_DOCTYPE.sub("", raw, count=1))
    paragraphs, heading = [], ""
    description = root.find(".//description")
    if description is not None:
        for el in description.iter():
            if el.tag == "heading":
                heading = _text(el)
            elif el.tag == "p" and el.get("num"):
                body = _text(el)
                if body:
                    paragraphs.append((el.get("num"), heading, body))
    claims = []
    for el in root.findall(".//claims/claim"):
        number = int(el.get("num", "0"))
        claims.append((number, _text(el)))
    return Grant(
        patent_no=patent_no,
        title=root.findtext(".//invention-title", default="").strip(),
        paragraphs=paragraphs,
        claims=claims,
    )


def grant_passages(grant: Grant) -> pd.DataFrame:
    """One row per spec paragraph and per claim, in the passages table's shape.

    Paragraph ids repeat in a few grants (two `num="0000"` paragraphs, for
    example); later repeats get a letter suffix so every id stays unique.
    """
    rows, seen = [], {}
    for num, heading, text in grant.paragraphs:
        pid = f"{grant.patent_no}:p{num}"
        seen[pid] = seen.get(pid, 0) + 1
        if seen[pid] > 1:
            pid += chr(ord("a") + seen[pid] - 2)
        rows.append((pid, heading, text))
    rows += [(f"{grant.patent_no}:c{n:03d}", "CLAIMS", text) for n, text in grant.claims]
    return pd.DataFrame(
        {
            "passage_id": [r[0] for r in rows],
            "patent_no": grant.patent_no,
            "text": [r[2] for r in rows],
            "channel": pd.Series([None] * len(rows), dtype="string"),
            "channel_agreement": float("nan"),
            "section": [r[1] for r in rows],
        }
    )
