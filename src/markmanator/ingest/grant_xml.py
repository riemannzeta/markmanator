"""Parse USPTO patent grant full-text XML (the `us-patent-grant` v4.x format, 2005 on).

The parse keeps what claim construction reads: the numbered description
paragraphs with the heading each falls under, the abstract, and the claims
with their dependencies. Older grants (APS text before 2001, and the v2.x
SGML-derived XML of 2001-2004) use other formats and are not handled here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

CLAIM_NUMBER = re.compile(r"^\s*\d+\s*\.\s*")


@dataclass(frozen=True)
class Claim:
    number: int
    text: str
    depends_on: tuple[int, ...] = ()

    @property
    def independent(self) -> bool:
        return not self.depends_on


@dataclass(frozen=True)
class Grant:
    patent_no: str  # digits only, no leading zeros, e.g. "7818399"
    kind: str
    title: str
    abstract: str
    # (paragraph number, text, heading it falls under)
    paragraphs: list[tuple[str, str, str | None]] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)


def _text(el: Element | None) -> str:
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _claim_number(claim_id: str | None) -> int | None:
    digits = re.sub(r"\D", "", claim_id or "")
    return int(digits) if digits else None


def parse_grant(xml: bytes) -> Grant:
    root = ElementTree.fromstring(xml)
    if root.tag != "us-patent-grant":
        raise ValueError(f"not a v4 us-patent-grant document (root <{root.tag}>)")
    biblio = root.find("us-bibliographic-data-grant")
    doc = biblio.find("publication-reference/document-id") if biblio is not None else None
    number = _text(doc.find("doc-number")) if doc is not None else ""
    kind = _text(doc.find("kind")) if doc is not None else ""
    title = _text(biblio.find("invention-title")) if biblio is not None else ""

    paragraphs: list[tuple[str, str, str | None]] = []
    heading: str | None = None
    description = root.find("description")
    if description is not None:
        for el in description.iter():
            if el.tag == "heading":
                heading = _text(el) or heading
            elif el.tag == "p" and el.get("num"):
                text = _text(el)
                if text:
                    paragraphs.append((el.get("num"), text, heading))

    claims = []
    for el in root.findall("claims/claim"):
        num = _claim_number(el.get("num")) or _claim_number(el.get("id"))
        refs = {_claim_number(ref.get("idref")) for ref in el.iter("claim-ref")}
        text = CLAIM_NUMBER.sub("", _text(el), count=1)
        claims.append(Claim(number=num, text=text, depends_on=tuple(sorted(r for r in refs if r))))

    return Grant(
        patent_no=number.lstrip("0") if number.isdigit() else number,  # "RE043000" stays as is
        kind=kind,
        title=title,
        abstract=_text(root.find("abstract")),
        paragraphs=paragraphs,
        claims=claims,
    )
