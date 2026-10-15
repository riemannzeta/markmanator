"""Phase 1: disputed terms, party proposals, and adopted constructions.

Claim construction filings lay out terms in tables whose layout varies by
district, firm, and judge, and many orders state their rulings only in prose.
An agent therefore reads each case's filings and returns structured
extractions under a JSON schema, one for the parties' statements and one for
the court's order. Extractions are stored per case before any table is built,
so a hand check can compare them with the PDFs and a rerun needs no model.

The tables follow the plan: `terms` (one row per term in the statements),
`candidates` (each side's proposal), and `outcomes` (the court's ruling,
matched to a term).
"""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd
import pdfplumber

from markmanator import prompts
from markmanator.scoring.backends import Elicitor

RULINGS = [
    "construed",
    "plain_meaning",
    "indefinite",
    "means_plus_function",
    "agreed",
    "not_reached",
]
ADOPTED_FROM = ["plaintiff", "defendant", "both", "neither", "none"]  # none: no ruling


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}

STATEMENT_SCHEMA = _obj(
    {
        "terms": {
            "type": "array",
            "items": _obj(
                {
                    "term": _STR,
                    "patents": _STRS,
                    "claims": _STR,
                    "disputed": {"type": "boolean"},
                    "plaintiff_proposal": _STR,
                    "defendant_proposal": _STR,
                    "agreed_construction": _STR,
                    "proposed_by": _STR,
                    "source_entry": _STR,
                }
            ),
        },
        "withdrawn_terms": _STRS,
        "notes": _STR,
    }
)

ORDER_SCHEMA = _obj(
    {
        "rulings": {
            "type": "array",
            "items": _obj(
                {
                    "term": _STR,
                    "patents": _STRS,
                    "claims": _STR,
                    "plaintiff_proposal": _STR,
                    "defendant_proposal": _STR,
                    "ruling": {"type": "string", "enum": RULINGS},
                    "court_construction": _STR,
                    "adopted_from": {"type": "string", "enum": ADOPTED_FROM},
                    "page": _STR,
                }
            ),
        },
        "notes": _STR,
    }
)

SCHEMAS = {"statement": STATEMENT_SCHEMA, "order": ORDER_SCHEMA}
TEMPLATES = {"statement": "extract_statement", "order": "extract_order"}
ITEMS = {"statement": "terms", "order": "rulings"}


def layout_text(path: Path) -> str:
    """Text with columns kept apart, page by page, so tables survive extraction."""
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text(layout=True) or ""
            # Layout mode pads with runs of spaces; keep column gaps, drop the excess.
            text = re.sub(r"[ \t]{6,}", "      ", text)
            text = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", text)
            pages.append(f"[page {i}]\n{text.strip()}")
    return "\n\n".join(pages)


def document_block(docs: pd.DataFrame, texts: dict[str, str]) -> str:
    """The filings for one prompt, each headed by entry number and date."""
    parts = []
    for d in docs.sort_values(["entry_date", "entry_number", "attachment_number"]).itertuples():
        att = "" if pd.isna(d.attachment_number) else f", attachment {int(d.attachment_number)}"
        head = f"===== Docket entry {int(d.entry_number)}{att}, filed {d.entry_date} ====="
        parts.append(f"{head}\n{texts[d.doc_id]}")
    return "\n\n".join(parts)


def parties(case_name: str) -> tuple[str, str]:
    """Plaintiff and defendant sides from a caption such as 'A, Inc. v. B LLC'."""
    left, sep, right = re.sub(r"<[^>]+>", "", case_name).partition(" v. ")
    return (left.strip(), right.strip()) if sep else (case_name.strip(), "")


def build_prompt(kind: str, case_name: str, documents: str) -> tuple[str, str]:
    template, prompt_id = prompts.load(TEMPLATES[kind])
    plaintiff, defendant = parties(case_name)
    if not defendant:
        plaintiff, defendant = "(see filings)", "(see filings)"
    text = template.substitute(
        case_name=case_name, plaintiff=plaintiff, defendant=defendant, documents=documents
    )
    return text, prompt_id


def extract(elicitor: Elicitor, kind: str, case_name: str, documents: str) -> dict[str, Any]:
    prompt, prompt_id = build_prompt(kind, case_name, documents)
    result = elicitor.ask(prompt, SCHEMAS[kind])
    return result.data | {"model": result.model, "prompt_id": prompt_id}


def validate(data: dict[str, Any], kind: str) -> None:
    """Check an extraction against its schema's required keys and enums."""
    schema = SCHEMAS[kind]
    missing = set(schema["required"]) - set(data)
    if missing:
        raise ValueError(f"{kind} extraction missing {sorted(missing)}")
    item_schema = schema["properties"][ITEMS[kind]]["items"]
    for i, item in enumerate(data[ITEMS[kind]]):
        gaps = set(item_schema["required"]) - set(item)
        if gaps:
            raise ValueError(f"{kind} item {i} missing {sorted(gaps)}")
        for key, spec in item_schema["properties"].items():
            if "enum" in spec and item[key] not in spec["enum"]:
                raise ValueError(f"{kind} item {i}: {key}={item[key]!r} not in {spec['enum']}")


def save_extraction(data: dict[str, Any], kind: str, out_dir: Path, case_id: str) -> Path:
    validate(data, kind)
    path = Path(out_dir) / _slug(case_id) / f"{kind}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    return path


def load_extraction(out_dir: Path, case_id: str, kind: str) -> dict[str, Any] | None:
    path = Path(out_dir) / _slug(case_id) / f"{kind}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    validate(data, kind)
    return data


def _slug(case_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", case_id)


# Matching terms across documents.

_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "ʼ": "'", "`": "'"})


def normalize_term(text: str) -> str:
    """Lower-case term text without quotes, brackets, claim cites, or extra spaces."""
    t = unicodedata.normalize("NFKC", text).translate(_QUOTES).lower()
    t = re.sub(r"\((?:claims?|cl\.|'\d{3}|patent)[^)]*\)", " ", t)
    t = re.sub(r"[\"'\[\]]", "", t)
    t = re.sub(r"-\s+", "", t)  # words hyphenated across a line break
    return re.sub(r"\s+", " ", t).strip(" .;:,")


def term_similarity(a: str, b: str) -> float:
    na, nb = normalize_term(a), normalize_term(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.9 * min(len(na), len(nb)) / max(len(na), len(nb)) + 0.1
    return SequenceMatcher(None, na, nb).ratio()


def match_terms(left: list[str], right: list[str], threshold: float = 0.75) -> dict[int, int]:
    """Greedy one-to-one matching of term lists by similarity, best pairs first."""
    pairs = sorted(
        ((term_similarity(a, b), i, j) for i, a in enumerate(left) for j, b in enumerate(right)),
        reverse=True,
    )
    used_l, used_r, out = set(), set(), {}
    for score, i, j in pairs:
        if score < threshold:
            break
        if i not in used_l and j not in used_r:
            out[i] = j
            used_l.add(i)
            used_r.add(j)
    return out


# Building the plan's tables.

PLAIN = re.compile(
    r"^\s*(?:no construction (?:is )?(?:needed|necessary|required)[;,.]?\s*)?"
    r"plain and ordinary meaning\.?\s*$|^\s*no construction (?:is )?"
    r"(?:needed|necessary|required)\.?\s*$",
    re.I,
)


def is_plain_meaning(text: str) -> bool:
    return bool(PLAIN.match(text or ""))


def case_tables(
    case_id: str, statement: dict[str, Any], order: dict[str, Any] | None
) -> dict[str, pd.DataFrame]:
    """Terms, candidates, and outcomes for one case.

    Terms come from the statements. An order ruling with no matching statement
    term still yields a term (source "order"), so no adjudicated term is lost
    when a statement exhibit is missing from RECAP.
    """
    st_terms = statement["terms"]
    entries = [_entry_no(t.get("source_entry", "")) for t in st_terms]
    final_entry = max((e for e in entries if e is not None), default=None)
    rulings = order["rulings"] if order else []
    matched = match_terms([t["term"] for t in st_terms], [r["term"] for r in rulings])
    terms, cands, outcomes = [], [], []

    def add(n: int, t: dict[str, Any], ruling: dict[str, Any] | None, source: str) -> None:
        term_id = f"{case_id}#t{n:02d}"
        terms.append(
            {
                "term_id": term_id,
                "case_id": case_id,
                "claim_text": t["term"],
                "disputed": bool(t.get("disputed", True)),
                "agreed_construction": t.get("agreed_construction", ""),
                "mismatch_flag": False,
                "parallel_spec_term": "",
                "patents": ";".join(t.get("patents", [])),
                "claims": t.get("claims", ""),
                "term_source": source,
                "source_entry": t.get("source_entry", ""),
                # Terms only in an earlier statement were dropped from the dispute
                # unless the court still ruled on them.
                "in_final_statement": source == "order"
                or final_entry is None
                or _entry_no(t.get("source_entry", "")) in (None, final_entry),
            }
        )
        for side in ("plaintiff", "defendant"):
            text, origin = t.get(f"{side}_proposal", ""), source
            if not text and ruling is not None:
                # A statement exhibit missing from RECAP: take the order's restatement.
                text, origin = ruling.get(f"{side}_proposal", ""), "order"
            if text:
                cands.append(
                    {
                        "cand_id": f"{term_id}:{side}",
                        "term_id": term_id,
                        "text": text,
                        "source": "party_a" if side == "plaintiff" else "party_b",
                        "axis": "plain_meaning" if is_plain_meaning(text) else "",
                        "cluster_id": "",
                        "proposal_source": origin,
                    }
                )
        if ruling is not None:
            outcomes.append(
                {
                    "term_id": term_id,
                    "district_construction": ruling["court_construction"],
                    "cafc_construction": "",
                    "final_cand_id": _final_cand(term_id, ruling),
                    "equivalence_score": float("nan"),
                    "ruling": ruling["ruling"],
                    "adopted_from": (
                        "none" if ruling["ruling"] == "not_reached" else ruling["adopted_from"]
                    ),
                    "order_term": ruling["term"],
                    "match_score": term_similarity(t["term"], ruling["term"]),
                    "page": ruling.get("page", ""),
                }
            )

    for i, t in enumerate(st_terms):
        add(i + 1, t, rulings[matched[i]] if i in matched else None, "statement")
    used = set(matched.values())
    n = len(st_terms)
    for j, r in enumerate(rulings):
        if j not in used:
            n += 1
            proxy = {
                "term": r["term"],
                "patents": r.get("patents", []),
                "claims": r.get("claims", ""),
                "disputed": r["ruling"] != "agreed",
                "plaintiff_proposal": r.get("plaintiff_proposal", ""),
                "defendant_proposal": r.get("defendant_proposal", ""),
                "agreed_construction": r["court_construction"] if r["ruling"] == "agreed" else "",
            }
            add(n, proxy, r, "order")
    return {
        "terms": pd.DataFrame(terms),
        "candidates": pd.DataFrame(cands),
        "outcomes": pd.DataFrame(outcomes),
    }


def _entry_no(text: str) -> int | None:
    """Docket entry number from '84', '84-1', or 'Dkt. 84, attachment 1'."""
    m = re.search(r"\d+", text or "")
    return int(m.group()) if m else None


def _final_cand(term_id: str, ruling: dict[str, Any]) -> str:
    """The party candidate the court adopted, when it adopted one outright."""
    side = ruling["adopted_from"]
    return f"{term_id}:{side}" if side in ("plaintiff", "defendant") else ""


def prepare_prompts(
    cases: pd.DataFrame, docs: pd.DataFrame, min_chars: int = 500
) -> dict[tuple[str, str], tuple[str, str]]:
    """The extraction prompt for each (case_id, kind), with its prompt id.

    Statements filed after the case's last order are left out, and so are
    filings whose text layer is empty (scans). `docs` needs a local `path`.
    """
    out = {}
    for case in cases.itertuples():
        mine = docs[docs["case_id"] == case.case_id]
        last_order = mine.loc[mine["role"] == "order", "entry_date"].max()
        texts = {d.doc_id: layout_text(Path(d.path)) for d in mine.itertuples()}
        readable = mine[[len(texts[i]) >= min_chars for i in mine["doc_id"]]]
        for kind in ("statement", "order"):
            chosen = readable[readable["role"] == kind]
            if kind == "statement" and isinstance(last_order, str) and last_order:
                chosen = chosen[chosen["entry_date"] <= last_order]
            if not chosen.empty:
                out[(case.case_id, kind)] = build_prompt(
                    kind, case.case_name, document_block(chosen, texts)
                )
    return out


def _norm_text(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").translate(_QUOTES).lower()
    t = re.sub(r"-\s+", "", t)
    return re.sub(r"[\s\"']+", " ", t).strip(" .;")


def compare_statements(a: dict[str, Any], b: dict[str, Any]) -> pd.DataFrame:
    """Field-by-field agreement between two extractions of the same statements.

    One row per term found by either pass. A term both passes found agrees on
    a field when the normalized texts match closely (ratio of at least 0.9),
    which forgives layout noise but not a missing clause.
    """
    ta, tb = a["terms"], b["terms"]
    matched = match_terms([t["term"] for t in ta], [t["term"] for t in tb])
    fields = ["plaintiff_proposal", "defendant_proposal", "agreed_construction", "disputed"]
    rows = []
    for i, t in enumerate(ta):
        row = {"term_a": t["term"], "term_b": "", "found": "a_only"}
        if i in matched:
            u = tb[matched[i]]
            row |= {"term_b": u["term"], "found": "both"}
            for f in fields:
                if f == "disputed":
                    row[f] = bool(t[f]) == bool(u[f])
                else:
                    x, y = _norm_text(t[f]), _norm_text(u[f])
                    row[f] = x == y or SequenceMatcher(None, x, y).ratio() >= 0.9
        rows.append(row)
    for j, u in enumerate(tb):
        if j not in matched.values():
            rows.append({"term_a": "", "term_b": u["term"], "found": "b_only"})
    df = pd.DataFrame(rows)
    for f in fields:
        if f not in df:
            df[f] = pd.NA
    df["agree"] = (df["found"] == "both") & df[fields].fillna(False).all(axis=1)
    return df
