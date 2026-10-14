"""Stage 2a: split a specification into passages.

USPTO publications number their paragraphs ("[0012]"); those numbers become
passage ids, so a passage can be cited the way courts cite the spec. Text
without paragraph numbers falls back to blank-line splitting. Each claim is
its own passage, for the other-claims channel. Where the source marks
headings, each passage records the section it falls under.
"""

from __future__ import annotations

import re

import pandas as pd

PARA_NUMBER = re.compile(r"^\s*\[(\d{4,5})\]\s*", re.MULTILINE)


def split_spec(text: str, patent_no: str) -> pd.DataFrame:
    """Passages of a plain-text specification, one row per numbered paragraph."""
    marks = list(PARA_NUMBER.finditer(text))
    rows = []
    if marks:
        for mark, nxt in zip(marks, [*marks[1:], None], strict=True):
            body = text[mark.end() : nxt.start() if nxt else len(text)]
            rows.append((f"{patent_no}:p{mark.group(1)}", _clean(body), None))
    else:
        blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
        rows = [(f"{patent_no}:b{i:04d}", _clean(b), None) for i, b in enumerate(blocks, start=1)]
    return _frame(rows, patent_no)


def paragraph_passages(
    paragraphs: list[tuple[str, str, str | None]], patent_no: str
) -> pd.DataFrame:
    """Passages from already-numbered paragraphs: (number, text, section)."""
    rows = [(f"{patent_no}:p{num}", _clean(text), section) for num, text, section in paragraphs]
    return _frame(rows, patent_no)


def claim_passages(claims: list[str], patent_no: str) -> pd.DataFrame:
    """One passage per claim, numbered from 1."""
    rows = [(f"{patent_no}:c{i:03d}", _clean(c), "claims") for i, c in enumerate(claims, start=1)]
    return _frame(rows, patent_no)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _frame(rows: list[tuple[str, str, str | None]], patent_no: str) -> pd.DataFrame:
    rows = [r for r in rows if r[1]]
    return pd.DataFrame(
        {
            "passage_id": [r[0] for r in rows],
            "patent_no": patent_no,
            "text": [r[1] for r in rows],
            "channel": pd.Series([None] * len(rows), dtype="string"),
            "channel_agreement": float("nan"),
            "section": pd.Series([r[2] for r in rows], dtype="string"),
        }
    )
