"""Task C: what did the parties' agreements on claim terms rest on?

When parties name a term and then agree on its construction, the agreement may
rest on a clear intrinsic record: an express definition in the specification,
or a statement made while the patent was prosecuted or reviewed. If so, the
terms left in dispute are the ones the record did not settle
(docs/causal_model_plan.md, Stage 1; docs/next_steps_2026-10-22.md, Task C).

Two kinds of request read the record:

- **Basis.** Three judges read each agreed term with its agreed construction,
  the joint filing's text around it, the specification's definitional
  sentences for it, and the prosecution and IPR statements that bear on it.
  Each assigns one basis (`BASES`); the majority label stands, and a three-way
  split goes to "S".
- **Record check.** Blind to whether a term was agreed or disputed, judges read
  every named term of a patent, shuffled, with the same definitional sentences
  and statements, and say whether the specification expressly defines it and
  whether a prosecution or IPR statement says what it means. One request per
  patent and judge.

The definitional sentences are found without a model: a sentence of the
description or abstract that contains the term and one of the brief's cues
(`CUES`), a glossary entry that opens with the term, or a sentence that puts
the term in quotation marks. The brief's cues alone miss glossary entries
("Kernel mode: The context in which ..."), the commonest form of express
definition in these patents' specifications.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.contest import normalize

BASES = {
    "D": "the agreed construction tracks an express definition in the specification",
    "P": "it tracks a prosecution statement, amendment or disclaimer (IPR papers included)",
    "C": "the filing cites an earlier court's or the Board's construction",
    "O": "plain and ordinary meaning, with no further construction",
    "S": "a substantive construction with no definition, prosecution statement or ruling behind it",
}
# The brief's cues for a definitional sentence (Task C; T7 uses the same).
CUES = re.compile(
    r"\bas used herein\b|\bmeans\b|\brefers? to\b|\bis defined as\b|\bthe term\b", re.I
)
QUOTES = "\"“”'‘’"
# A glossary entry: a paragraph that opens with a short term and a colon or dash.
GLOSSARY = re.compile(r"^\W{0,3}([A-Za-z][^:.;]{0,80}?)\W{0,3}\s*(?::|—|–| - )\s+\S")
# A sentence ends at a period, question mark or semicolon before a capital or a digit.
SENTENCE_END = re.compile(r"(?<=[.?;])\s+(?=[A-Z0-9(\"“])")
MAX_SENTENCES = 10
MAX_SENTENCE_CHARS = 700
MAX_EXCERPTS = 12
MAX_EXCERPT_CHARS = 900


def fold(text: str) -> str:
    """A crude plural fold: "slices" reads as "slice"."""
    return " ".join(
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in text.split()
    )


def term_forms(text: str, span: str | None = None) -> list[str]:
    """The normalized, plural-folded forms a term goes by: its claim span, and
    each alternative a filing lists with a slash ("a processor / the processor")."""
    pieces = [span] if isinstance(span, str) and span else []
    pieces += re.split(r"\s*/\s*|”\s*/\s*“", str(text))
    forms = []
    for piece in pieces:
        f = fold(normalize(piece))
        if f and f not in forms:
            forms.append(f)
    return forms


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_END.split(text) if s.strip()]


def definitional_hits(texts: list[str], forms: list[str]) -> list[tuple[str, str]]:
    """Sentences of `texts` that contain a form of the term, with the cue that
    marks each as definitional: "cue" (one of the brief's `CUES`), "glossary"
    (a paragraph that opens with the term and a colon, "Kernel mode: The context
    in which ..."; the paragraph's opening is kept), or "quoted" (the term in
    quotation marks). At most `MAX_SENTENCES`, glossary entries first."""
    rank = {"glossary": 0, "cue": 1, "quoted": 2}
    hits: list[tuple[int, int, str, str]] = []
    seen = set()
    for t in texts:
        head = GLOSSARY.match(t)
        if head and fold(normalize(head.group(1))) in forms:
            seen.add(t)
            hits.append((rank["glossary"], len(hits), t[:MAX_SENTENCE_CHARS], "glossary"))
            continue
        for s in sentences(t):
            norm = f" {fold(normalize(s))} "
            found = [f for f in forms if f" {f} " in norm]
            if not found or s in seen:
                continue
            kind = (
                "cue" if CUES.search(s) else "quoted" if any(_quoted(s, f) for f in found) else ""
            )
            if kind:
                seen.add(s)
                hits.append((rank[kind], len(hits), s[:MAX_SENTENCE_CHARS], kind))
    return [(s, k) for _, _, s, k in sorted(hits)[:MAX_SENTENCES]]


def definitional_sentences(texts: list[str], forms: list[str]) -> list[str]:
    return [s for s, _ in definitional_hits(texts, forms)]


def _quoted(sentence: str, form: str) -> bool:
    """Whether the sentence puts the term (in any form) inside quotation marks."""
    for m in re.finditer(f"[{QUOTES}]([^{QUOTES}]{{1,120}})[{QUOTES}]", sentence):
        if fold(normalize(m.group(1))) == form:
            return True
    return False


def filing_section(prompt_text: str, entry: str) -> tuple[str, str]:
    """The text and filing date of docket entry `entry` ("299", or "299-1" for an
    attachment) in an extraction prompt. Falls back to all the filings' text,
    dated by the latest filing, when the entry is not found."""
    head = re.compile(r"^===== Docket entry (\d+)(?:, attachment (\d+))?, filed (\S+) =====$", re.M)
    marks = list(head.finditer(prompt_text))
    sections = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(prompt_text)
        key = m.group(1) + (f"-{m.group(2)}" if m.group(2) else "")
        sections[key] = (prompt_text[m.end() : end], m.group(3))
    if str(entry) in sections:
        return sections[str(entry)]
    if sections:
        return "\n".join(t for t, _ in sections.values()), max(d for _, d in sections.values())
    return prompt_text, ""


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def filing_window(filing: str, construction: str, term: str, width: int = 1500) -> str:
    """The filing's text around the agreed construction, or around the term when
    the construction is not found word for word. At most three windows, merged."""
    flat = _squash(filing)
    low = flat.lower()
    anchors = []
    words = _squash(construction).strip(' "“”').lower().split()
    for k in (12, 6, 3):
        probe = " ".join(words[:k])
        if len(probe) >= 8 and probe in low:
            anchors.append(low.index(probe))
            break
    for piece in re.split(r"\s*/\s*|”\s*/\s*“", str(term)):
        tw = _squash(piece).strip(' "“”').lower().split()
        for k in (len(tw), 3, 2):
            p = " ".join(tw[:k])
            found = [m.start() for m in re.finditer(re.escape(p), low)] if len(p) >= 3 else []
            if found:
                anchors += found[:3]
                break
    if not anchors:
        return ""
    spans = []
    for a in sorted(set(anchors))[:6]:
        lo, hi = max(0, a - width), min(len(flat), a + width)
        if spans and lo <= spans[-1][1]:
            spans[-1] = (spans[-1][0], hi)
        else:
            spans.append((lo, hi))
    return "\n[...]\n".join(flat[lo:hi] for lo, hi in spans[:3])


def excerpt_listing(excerpts: list[dict[str, Any]]) -> str:
    """Prosecution and IPR statements as prompt text, oldest first."""
    rows = sorted(excerpts, key=lambda e: (e["date"], e["source"]))[:MAX_EXCERPTS]
    return "\n\n".join(
        f"- ({e['source']}, {e['date']}) {e['text'][:MAX_EXCERPT_CHARS]}" for e in rows
    )


def basis_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "basis": {"type": "string", "enum": list(BASES)},
            "definition_in_record": {"type": "boolean"},
            "prosecution_in_record": {"type": "boolean"},
            "earlier_construction_cited": {"type": "boolean"},
            "evidence": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": [
            "basis",
            "definition_in_record",
            "prosecution_in_record",
            "earlier_construction_cited",
            "evidence",
            "reason",
        ],
        "additionalProperties": False,
    }


def basis_prompt(item: dict[str, Any]) -> tuple[str, str]:
    template, prompt_id = prompts.load("agreed_basis")
    text = template.substitute(
        patent_no=item["patent_no"],
        term=item["term"],
        construction=item["construction"],
        filing_date=item["filing_date"] or "unknown",
        filing=item["filing"] or "(the term was not found in the filing's text)",
        definitions="\n".join(f"- {s}" for s in item["definitions"]) or "(none found)",
        statements=excerpt_listing(item["excerpts"]) or "(none found)",
    )
    return text, prompt_id


def elicit_basis(elicitor: Elicitor, agent: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """One judge's basis for one agreed term."""
    prompt, prompt_id = basis_prompt(item)
    result = elicitor.ask(prompt, basis_schema())
    d = result.data
    return {
        "unit_id": item["unit_id"],
        "agent_id": agent["agent_id"],
        "basis": d["basis"],
        "definition_in_record": bool(d["definition_in_record"]),
        "prosecution_in_record": bool(d["prosecution_in_record"]),
        "earlier_construction_cited": bool(d["earlier_construction_cited"]),
        "evidence": d["evidence"],
        "reason": d["reason"],
        "model": result.model,
        "prompt_id": prompt_id,
    }


def record_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "terms": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "term_id": {"type": "string", "enum": ids},
                        "definition": {"type": "boolean"},
                        "prosecution": {"type": "boolean"},
                    },
                    "required": ["term_id", "definition", "prosecution"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["terms"],
        "additionalProperties": False,
    }


def record_prompt(patent_no: str, items: list[dict[str, Any]], order_seed: int) -> tuple[str, str]:
    template, prompt_id = prompts.load("record_check")
    rows = sorted(items, key=lambda i: i["unit_id"])
    random.Random(f"{order_seed}|{patent_no}").shuffle(rows)
    blocks = []
    for i in rows:
        defs = "\n".join(f"  - {s}" for s in i["definitions"]) or "  (none found)"
        stmts = excerpt_listing(i["excerpts"]).replace("\n\n", "\n") or "(none found)"
        stmts = "\n".join(f"  {line}" for line in stmts.splitlines())
        blocks.append(
            f'[{i["unit_id"]}] "{i["term"]}"\n'
            f"Specification sentences:\n{defs}\n"
            f"Prosecution and IPR statements:\n{stmts}"
        )
    return template.substitute(patent_no=patent_no, terms="\n\n".join(blocks)), prompt_id


def elicit_record(
    elicitor: Elicitor, agent: dict[str, Any], patent_no: str, items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """One judge's record check on every named term of one patent."""
    prompt, prompt_id = record_prompt(patent_no, items, agent["order_seed"])
    ids = sorted(i["unit_id"] for i in items)
    result = elicitor.ask(prompt, record_schema(ids))
    got = {t["term_id"]: t for t in result.data["terms"]}
    missing = set(ids) - set(got)
    if missing:
        raise ValueError(f"judge {agent['agent_id']} skipped {len(missing)} term(s) on {patent_no}")
    return [
        {
            "unit_id": uid,
            "agent_id": agent["agent_id"],
            "definition": bool(got[uid]["definition"]),
            "prosecution": bool(got[uid]["prosecution"]),
            "model": result.model,
            "prompt_id": prompt_id,
        }
        for uid in ids
    ]


def majority(labels: list[str]) -> str:
    """The label most judges gave; a tie for the top goes to "S"."""
    if not labels:
        return "S"
    counts = Counter(labels).most_common()
    if len(counts) > 1 and counts[0][1] == counts[1][1]:
        return "S"
    return counts[0][0]


def named_units(per_term: pd.DataFrame, spans: pd.DataFrame) -> pd.DataFrame:
    """The named terms (agreed or disputed) on every patent with an agreed term,
    with each term's claim span from Task B."""
    u = per_term.rename(columns={"patent": "patent_no", "category": "tier", "term_id": "unit_id"})
    u = u[u["tier"].isin(["agreed", "disputed"])]
    u = u[u["patent_no"].isin(u.loc[u["tier"] == "agreed", "patent_no"])]
    span = spans.set_index("term_id")["span"]
    u = u.assign(span=u["unit_id"].map(span))
    return u[
        ["unit_id", "patent_no", "tier", "text", "span", "source_term_ids", "set"]
    ].reset_index(drop=True)


def item_excerpts(excerpts: pd.DataFrame, unit_id: str) -> list[dict[str, Any]]:
    """The excerpts a reader marked as bearing on the unit, deduplicated by text."""
    if excerpts.empty:
        return []
    hit = excerpts[excerpts["term_ids"].map(lambda ids: unit_id in list(ids))]
    hit = hit.drop_duplicates("text")
    return hit[["source", "date", "text"]].to_dict("records")
