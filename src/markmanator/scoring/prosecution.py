"""Prosecution-history passages for the rebuilt scoring core (rebuild step 3).

One request per file-wrapper paper asks a model, reading the scanned pages,
to transcribe each statement that bears on a disputed term. The excerpts join
the patent's passages, so every Bayes factor request reads them beside the
specification and claims, and the channel vote files them as disclaimer or
other prosecution statements.

The patent owner's papers in an inter partes review join the same way
(`elicit_ipr_excerpts`, `ipr_passages`). Most carry a text layer, so the
request quotes their text page by page; a scan goes as a PDF.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.backends.claude import pdf_mark


def excerpts_schema(term_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "excerpts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "term_ids": {
                            "type": "array",
                            "items": {"type": "string", "enum": term_ids},
                        },
                        "page": {"type": "integer"},
                    },
                    "required": ["text", "term_ids", "page"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["excerpts"],
        "additionalProperties": False,
    }


def elicit_excerpts(
    elicitor: Elicitor, doc: pd.Series, terms: pd.DataFrame, prompt: str = "prosecution"
) -> pd.DataFrame:
    """The statements in one paper that bear on the patent's disputed terms.

    `prompt` names the template; "prosecution_named" lists the terms as named
    for construction rather than disputed, for Task C's agreed terms."""
    template, prompt_id = prompts.load(prompt)
    listing = "\n".join(f'- [{t.term_id}] "{t.term}"' for t in terms.itertuples())
    text = (
        pdf_mark(doc["path"])
        + "\n"
        + template.substitute(
            description=doc["description"],
            date=doc["date"],
            patent_no=doc["patent_no"],
            application_no=doc["application_no"],
            terms=listing,
        )
    )
    result = elicitor.ask(text, excerpts_schema(sorted(terms["term_id"])))
    rows = [
        {
            "doc_id": doc["doc_id"],
            "text": " ".join(e["text"].split()),
            "term_ids": list(e["term_ids"]),
            "page": int(e["page"]),
        }
        for e in result.data["excerpts"]
        if e["text"].strip()
    ]
    return pd.DataFrame(rows, columns=["doc_id", "text", "term_ids", "page"]).assign(
        model=result.model, prompt_id=prompt_id
    )


def ipr_text(doc: pd.Series) -> str:
    """The paper as the request shows it: its pages' text, or the PDF itself if scanned."""
    from markmanator.ingest.ptab import pdf_pages

    if doc["scanned"]:
        return pdf_mark(doc["path"])
    pages = pdf_pages(Path(doc["path"]))
    return "\n\n".join(f"[Page {i}]\n{text.strip()}" for i, text in enumerate(pages, 1))


def elicit_ipr_excerpts(
    elicitor: Elicitor, doc: pd.Series, terms: pd.DataFrame, prompt: str = "ipr"
) -> pd.DataFrame:
    """The patent owner's statements in one IPR paper that bear on the disputed terms."""
    template, prompt_id = prompts.load(prompt)
    listing = "\n".join(f'- [{t.term_id}] "{t.term}"' for t in terms.itertuples())
    text = (
        ipr_text(doc)
        + "\n\n"
        + template.substitute(
            description=doc["description"],
            trial_number=doc["trial_number"],
            date=doc["date"],
            patent_no=doc["patent_no"],
            terms=listing,
        )
    )
    result = elicitor.ask(text, excerpts_schema(sorted(terms["term_id"])))
    rows = [
        {
            "doc_id": doc["doc_id"],
            "text": " ".join(e["text"].split()),
            "term_ids": list(e["term_ids"]),
            "page": int(e["page"]),
        }
        for e in result.data["excerpts"]
        if e["text"].strip()
    ]
    return pd.DataFrame(rows, columns=["doc_id", "text", "term_ids", "page"]).assign(
        model=result.model, prompt_id=prompt_id
    )


def ipr_passages(docs: pd.DataFrame, excerpts: pd.DataFrame) -> pd.DataFrame:
    """IPR excerpts as passages, numbered by date within each patent (ids `<patent>:r001`).

    A patent owner often files the same brief in joined trials; an excerpt
    repeated word for word under one patent keeps its first filing.
    """
    if excerpts.empty:
        return _passages(pd.DataFrame(columns=["patent_no", "text", "section"]), "r")
    x = excerpts.merge(
        docs[["doc_id", "patent_no", "trial_number", "description", "date"]], on="doc_id"
    )
    x = x.sort_values(["patent_no", "date", "doc_id", "page"], kind="stable", ignore_index=True)
    x = x.drop_duplicates(["patent_no", "text"], ignore_index=True)
    x["section"] = (
        "INTER PARTES REVIEW ("
        + x["description"]
        + ", "
        + x["trial_number"]
        + ", "
        + x["date"]
        + ")"
    )
    return _passages(x, "r")


def _passages(x: pd.DataFrame, letter: str) -> pd.DataFrame:
    """Rows sorted by patent and date as passages `<patent>:<letter>001`, ..."""
    n = x.groupby("patent_no").cumcount() + 1
    return pd.DataFrame(
        {
            "passage_id": x["patent_no"] + f":{letter}" + n.map("{:03d}".format),
            "patent_no": x["patent_no"],
            "text": x["text"],
            "channel": pd.Series([None] * len(x), dtype="string"),
            "channel_agreement": float("nan"),
            "section": x["section"],
            "term_ids": x.get("term_ids"),
            "doc_id": x.get("doc_id"),
            "page": x.get("page"),
        }
    )


def prosecution_passages(docs: pd.DataFrame, excerpts: pd.DataFrame) -> pd.DataFrame:
    """Excerpts as passages, numbered by date within each patent (ids `<patent>:h001`)."""
    if excerpts.empty:
        return pd.DataFrame(
            columns=["passage_id", "patent_no", "text", "channel", "channel_agreement", "section"]
        )
    x = excerpts.merge(docs[["doc_id", "patent_no", "code", "description", "date"]], on="doc_id")
    x = x.sort_values(["patent_no", "date", "doc_id", "page"], kind="stable", ignore_index=True)
    x["n"] = x.groupby("patent_no").cumcount() + 1
    return pd.DataFrame(
        {
            "passage_id": x["patent_no"] + ":h" + x["n"].map("{:03d}".format),
            "patent_no": x["patent_no"],
            "text": x["text"],
            "channel": pd.Series([None] * len(x), dtype="string"),
            "channel_agreement": float("nan"),
            "section": "PROSECUTION HISTORY (" + x["description"] + ", " + x["date"] + ")",
            "term_ids": x["term_ids"],
            "doc_id": x["doc_id"],
            "page": x["page"],
        }
    )
