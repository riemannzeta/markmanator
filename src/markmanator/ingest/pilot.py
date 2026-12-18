"""Phase 0 gate and Phase 1 seed: find pilot cases with free filings.

A pilot case needs three things reachable without PACER fees: a joint claim
construction statement (the disputed terms and both parties' proposals), the
court's claim construction order (the adopted constructions), and the full
text of at least one asserted software patent. The finder searches the RECAP
archive court by court, pairs statements with orders on the same docket,
reads patent numbers from the filings, and confirms each patent and its CPC
classes through the USPTO.

Every docket screened gets a row saying why it was kept or dropped, so the
selection can be audited.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from pypdf import PdfReader

from markmanator.config import Config
from markmanator.ingest.courtlistener import CourtListener
from markmanator.ingest.uspto import USPTO, normalize_patent_no, summarize

PHILLIPS_DATE = date(2005, 7, 12)

# pypdf reports every malformed cross-reference; the text still extracts.
logging.getLogger("pypdf").setLevel(logging.ERROR)

# The filings a case needs by default: a joint statement and the order construing its terms.
ROLES = ("statement", "order")

_STATEMENT = re.compile(
    r"joint claim construction (?:and prehearing )?(?:statement|chart|brief)", re.I
)
_STATEMENT_REJECT = re.compile(
    r"\b(?:motion|stipulat\w*|proposed order|notice of|order (?:granting|denying|re))\b", re.I
)
_ORDER_TOPIC = re.compile(r"claim[- ]construction|construing|markman", re.I)
_ORDER_REJECT = re.compile(
    r"\b(?:motion|stipulat\w*|proposed|reconsider\w*|schedul\w*|transcript|tutorial|"
    r"hearing|extend\w*|deadline|brief|statement|filed by|referr\w*|docket control)\b",
    re.I,
)
_PATENT_NO = re.compile(r"(?<![\d,])(?:RE\s?\d{2},\d{3}|\d{1,2},\d{3},\d{3})(?![\d,])", re.I)


def _label(doc: dict[str, Any]) -> str:
    """Attachment descriptions live in short_description; main filings in description."""
    if doc.get("attachment_number"):
        return doc.get("short_description") or ""
    return doc.get("description") or ""


def classify(doc: dict[str, Any]) -> str | None:
    """'statement', 'order', or None for any other filing."""
    label = _label(doc)
    head = re.split(r"signed by", label, maxsplit=1, flags=re.I)[0][:200]
    short = (doc.get("short_description") or "").lower()
    if _STATEMENT.search(head[:150]) and not _STATEMENT_REJECT.search(
        head[: _STATEMENT.search(head).start()]
    ):
        return "statement"
    signed = "signed by" in label.lower() or short.startswith(("order", "memorandum", "opinion"))
    if signed and _ORDER_TOPIC.search(head) and not _ORDER_REJECT.search(head):
        return "order"
    return None


def patent_numbers(text: str, lo: int = 4_000_000, hi: int = 13_000_000) -> list[str]:
    """Utility and reissue patent numbers cited in a filing, most frequent first."""
    counts: Counter[str] = Counter()
    for match in _PATENT_NO.finditer(text):
        number = normalize_patent_no(match.group(0))
        if number.startswith("RE") or lo <= int(number) < hi:
            counts[number] += 1
    return [n for n, _ in counts.most_common()]


_SHORT_FORM = re.compile(r"[\u2019'\u2018`]\s?(\d{3})\s+(?:patent|pat\b)", re.I)


def asserted_patents(text: str, min_short_forms: int = 3, min_full: int = 2) -> list[str]:
    """Patents a filing litigates, as opposed to prior art it merely cites.

    Asserted patents get short forms ("the '814 patent") throughout a filing,
    while cited art is named once in full. Filings that use no short forms
    ("the Asserted Patent") fall back to numbers named in full at least
    `min_full` times; D4 lowers it to once for arm 3b, whose Texas statements
    name each asserted patent once.
    """
    cited = patent_numbers(text)
    short = Counter(_SHORT_FORM.findall(text))
    asserted = [n for n in cited if short[n[-3:]] >= min_short_forms]
    if asserted:
        return asserted
    full = Counter(normalize_patent_no(m.group(0)) for m in _PATENT_NO.finditer(text))
    # A filing that keeps using short forms none of its full numbers match names
    # its asserted patents only by short form; its full numbers are cited art.
    heavy = any(c >= min_short_forms for c in short.values())
    need = max(min_full, 2) if heavy else min_full
    return [n for n in cited if full[n] >= need]


def pdf_text(path: Path) -> str:
    try:
        reader = PdfReader(path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:  # damaged or encrypted PDFs read as scans
        return ""


def is_software(cpc: list[str], subclasses: list[str] | None) -> bool:
    """True when the first-listed CPC symbol falls in a software subclass.

    `subclasses` None admits every field (D4's arm 3b).
    """
    if subclasses is None:
        return True
    return bool(cpc) and cpc[0].replace(" ", "")[:4] in subclasses


def _searches(section: dict[str, Any]) -> list[tuple[str | None, str, int, dict[str, Any]]]:
    """(court, query, pages, extra params) for every RECAP search a section asks for.

    A section's `recent` block adds searches across every court (or the courts
    it lists) for filings since a date: orders since the test split's start,
    and statements from a year before it, since a statement precedes its
    order by months.
    """
    out = [
        (court, query, section["pages_per_query"], {})
        for court in section["courts"]
        for query in section["queries"].values()
    ]
    recent = section.get("recent")
    if recent:
        after = date.fromisoformat(str(section["test_after"]))
        since = {
            "order": after.isoformat(),
            "statement": after.replace(year=after.year - 1).isoformat(),
        }
        if "order" not in section["queries"]:
            # Without orders, a case's split follows its statement's date.
            since["statement"] = after.isoformat()
        for court in recent.get("courts") or [None]:
            for role, query in section["queries"].items():
                params = {
                    "entry_date_filed_after": since[role],
                    "order_by": "entry_date_filed desc",
                }
                out.append((court, query, recent["pages_per_query"], params))
    return out


def harvest(cl: CourtListener, config: Config, section: str = "pilot") -> pd.DataFrame:
    """Every statement and order the RECAP searches return, one row per filing."""
    pilot = config[section]
    rows = []
    for court, query, pages, params in _searches(pilot):
        dockets = cl.search_recap(
            query,
            court=court,
            max_pages=pages,
            available_only="on",
            page_size=pilot["page_size"],
            **params,
        )
        for d in dockets:
            for doc in d.get("recap_documents", []):
                if doc.get("id") is None:
                    continue  # not a PACER filing (Supreme Court records from Dec 2026)
                role = classify(doc)
                if role is None or not doc.get("filepath_local"):
                    continue
                rows.append(
                    {
                        "docket_id": str(d["docket_id"]),
                        "court": d["court_id"],
                        "case_name": re.sub(r"<[^>]+>", "", d["caseName"]).strip(),
                        "docket_number": d["docketNumber"],
                        "judge": d.get("assignedTo") or "",
                        "filing_date": d.get("dateFiled") or "",
                        "cause": d.get("cause") or "",
                        "role": role,
                        "doc_id": str(doc["id"]),
                        "entry_number": doc.get("entry_number"),
                        "attachment_number": doc.get("attachment_number"),
                        "entry_date": doc.get("entry_date_filed") or "",
                        "label": _label(doc)[:300],
                        "filepath_local": doc["filepath_local"],
                    }
                )
    docs = pd.DataFrame(rows)
    return docs.drop_duplicates("doc_id") if not docs.empty else docs


def paired_dockets(
    docs: pd.DataFrame, first_after: str | None = None, need: Iterable[str] = ROLES
) -> list[str]:
    """Dockets with every role in `need`, alternating across courts.

    Within a court, dockets with the most recent order come first (the most
    recent statement, when orders are not needed). With `first_after`, every
    docket whose order came on or after that date leads the list, most recent
    first, so the test split is screened before the target is reached.
    """
    if docs.empty:
        return []
    need = set(need)
    anchor = "order" if "order" in need else "statement"
    roles = docs.groupby("docket_id")["role"].agg(set)
    both = roles[roles.map(lambda r: need <= r)].index
    orders = docs[docs["docket_id"].isin(both) & (docs["role"] == anchor)]
    latest = orders.groupby(["court", "docket_id"])["entry_date"].max().reset_index()
    lead = []
    if first_after:
        recent = latest[latest["entry_date"] >= str(first_after)]
        lead = list(recent.sort_values("entry_date", ascending=False)["docket_id"])
        latest = latest[latest["entry_date"] < str(first_after)]
    latest = latest.sort_values(["court", "entry_date"], ascending=[True, False])
    queues = [list(g["docket_id"]) for _, g in latest.groupby("court", sort=True)]
    out = lead
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


@dataclass
class PilotResult:
    cases: pd.DataFrame
    documents: pd.DataFrame
    patents: pd.DataFrame
    screen: pd.DataFrame


def find_pilot(
    cl: CourtListener, uspto: USPTO, config: Config, section: str = "pilot"
) -> PilotResult:
    """Screen paired dockets until `target_cases` pass, under one config section.

    `pilot` is Phase 1's corpus; `validation` is Phase 5's, which screens the
    post-cutoff test split first and marks each case's split.
    """
    pilot = config[section]
    docs = harvest(cl, config, section)
    need = set(pilot.get("require", ROLES))
    anchor = "order" if "order" in need else "statement"
    test_after = str(pilot["test_after"]) if pilot.get("test_after") else None
    cases, kept_docs, patents, screen = [], [], {}, []
    excluded = {
        str(k): v
        for sec in sorted({"pilot", section})
        for k, v in (config[sec].get("exclude_dockets") or {}).items()
    }
    for docket_id in paired_dockets(docs, test_after, need):
        if len(cases) >= pilot["target_cases"]:
            break
        mine = docs[docs["docket_id"] == docket_id].copy()
        first = mine.iloc[0]
        row = {"docket_id": docket_id, "court": first["court"], "case_name": first["case_name"]}
        if docket_id in excluded:
            screen.append(row | {"kept": False, "reason": f"excluded: {excluded[docket_id]}"})
            continue
        mine["path"] = [str(cl.download(p)) for p in mine["filepath_local"]]
        texts = dict(zip(mine["doc_id"], (pdf_text(Path(p)) for p in mine["path"]), strict=True))
        mine["text_chars"] = [len(texts[i]) for i in mine["doc_id"]]
        readable = mine[mine["text_chars"] >= pilot["min_text_chars"]]
        if not need <= set(readable["role"]):
            screen.append(
                row | {"kept": False, "reason": f"{' or '.join(sorted(need))} not machine-readable"}
            )
            continue
        cited = asserted_patents(
            "\n".join(texts[i] for i in readable["doc_id"]),
            min_full=pilot.get("min_full_mentions", 2),
        )
        found = []
        for number in cited[:10]:
            if number not in patents:
                record = uspto.application(number)
                patents[number] = summarize(record) | {"record": record} if record else None
            if patents[number] is not None:
                found.append(number)
        if not found:
            screen.append(row | {"kept": False, "reason": "no patent number confirmed by USPTO"})
            continue
        software = [n for n in found if is_software(patents[n]["cpc"], pilot["software_cpc"])]
        if not software:
            primary = ", ".join(sorted({patents[n]["cpc"][0] for n in found if patents[n]["cpc"]}))
            screen.append(row | {"kept": False, "reason": f"not software (primary CPC {primary})"})
            continue
        covered = [c["case_id"] for c in cases if set(software) <= set(c["patent_no"].split(";"))]
        if covered:
            screen.append(row | {"kept": False, "reason": f"patents already in {covered[0]}"})
            continue
        for number in software:
            xml = uspto.grant_xml(patents[number]["record"])
            patents[number]["grant_xml"] = str(xml) if xml else ""
        if not any(patents[n].get("grant_xml") for n in software):
            screen.append(row | {"kept": False, "reason": "no grant full text"})
            continue
        order_date = readable.loc[readable["role"] == "order", "entry_date"].min()
        order_date = order_date if isinstance(order_date, str) else ""
        statement_date = readable.loc[readable["role"] == "statement", "entry_date"].max()
        # The split follows the order, or the latest statement when orders are not needed.
        split_date = order_date if anchor == "order" else statement_date
        case_id = f"{first['court']}-{first['docket_number']}"
        cases.append(
            {
                "case_id": case_id,
                "court": first["court"],
                "judge": first["judge"],
                "filing_date": first["filing_date"],
                "patent_no": ";".join(software),
                "cpc_classes": ";".join(sorted({c for n in software for c in patents[n]["cpc"]})),
                "phillips_era": bool(split_date) and date.fromisoformat(split_date) > PHILLIPS_DATE,
                "docket_id": docket_id,
                "case_name": first["case_name"],
                "order_date": order_date,
                "statement_date": statement_date,
                "other_patents": ";".join(n for n in found if n not in software),
            }
            | ({"test_split": bool(split_date) and split_date >= test_after} if test_after else {})
        )
        kept_docs.append(readable.assign(case_id=case_id).drop(columns=["case_name"]))
        screen.append(row | {"kept": True, "reason": ""})

    patents_df = pd.DataFrame(
        [
            {k: v for k, v in p.items() if k != "record"} | {"cpc": ";".join(p["cpc"])}
            for p in patents.values()
            if p is not None
        ]
    )
    return PilotResult(
        cases=pd.DataFrame(cases),
        documents=pd.concat(kept_docs, ignore_index=True) if kept_docs else pd.DataFrame(),
        patents=patents_df,
        screen=pd.DataFrame(screen),
    )


def construction_filings(
    cl: CourtListener, cases: pd.DataFrame, known: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Every free statement and order filing on each case's docket, attachments included.

    Search hits nest at most three filings per docket, which misses the
    exhibits that usually hold a statement's term chart. A flat document search
    (`type=rd`) per docket returns attachments too; an attachment takes the
    role of its docket entry. To save quota, each docket gets one broad page
    and, if that overflows, one narrower page; `known` (the finder's documents)
    fills any order the pages miss.
    """
    broad = '"claim construction" OR markman OR construing OR construction'
    narrow = (
        '"joint claim construction" OR "claim construction chart" OR '
        '"claim construction statement" OR "claim construction order" OR "construing"'
    )
    rows = []
    for case in cases.itertuples():
        hits = []
        for q in (broad, narrow):
            page = cl.get(
                "search/",
                {
                    "type": "rd",
                    "q": f"docket_id:{case.docket_id} AND ({q})",
                    "available_only": "on",
                    "page_size": 100,  # the server caps pages at 20
                    "order_by": "entry_date_filed asc",
                },
            )
            hits.extend(page.get("results", []))
            if not page.get("next"):
                break
        for doc in hits:
            if doc.get("id") is not None and doc.get("filepath_local"):
                rows.append(
                    {
                        "case_id": case.case_id,
                        "doc_id": str(doc["id"]),
                        "entry_number": doc.get("entry_number"),
                        "attachment_number": doc.get("attachment_number"),
                        "entry_date": doc.get("entry_date_filed") or "",
                        "page_count": doc.get("page_count"),
                        "label": _label(doc)[:300],
                        "doc_role": classify(doc),
                        "filepath_local": doc["filepath_local"],
                    }
                )
    docs = pd.DataFrame(rows)
    if known is not None and not known.empty:
        extra = known.rename(columns={"role": "doc_role"})[
            [c for c in docs.columns if c in known.columns or c == "doc_role"]
        ]
        docs = pd.concat([docs, extra], ignore_index=True)
    docs = docs.drop_duplicates("doc_id")
    entry_role = docs.groupby(["case_id", "entry_number"])["doc_role"].agg(
        lambda roles: next((r for r in roles if isinstance(r, str)), None)
    )
    docs = docs.join(entry_role.rename("role"), on=["case_id", "entry_number"])
    return docs[docs["role"].notna()].drop(columns="doc_role").reset_index(drop=True)
