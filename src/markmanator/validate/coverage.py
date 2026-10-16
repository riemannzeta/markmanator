"""Candidate coverage: is the court's adopted construction in the candidate set?

Judges compare the court's ruling with each cluster's representative. A term
is covered when a clear majority of judges find at least one candidate of
the same scope. Coverage below about 80% would mean the generator, not the
scorer, limits accuracy (plan, "Candidate generation").
"""

from __future__ import annotations

import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.candidates.dedupe import short_ids
from markmanator.scoring.backends import Elicitor

RULING_TEXT = {
    "plain_meaning": "Plain and ordinary meaning",
}


def coverage_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "matches": {"type": "array", "items": {"type": "string", "enum": ids}},
            "closest": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": ["matches", "closest", "reason"],
        "additionalProperties": False,
    }


def ruling_text(outcome: pd.Series) -> str:
    """The court's ruling as the judges read it."""
    text = (outcome.get("district_construction") or "").strip()
    if outcome.get("ruling") == "plain_meaning" and not text:
        return RULING_TEXT["plain_meaning"]
    if outcome.get("ruling") == "plain_meaning" and "plain" not in text.lower():
        return f"Plain and ordinary meaning: {text}"
    return text


def judge_coverage(
    elicitor: Elicitor,
    judge: int,
    claim_text: str,
    term_text: str,
    ruling: str,
    candidates: pd.DataFrame,
) -> list[str]:
    """The cand_ids one judge finds equivalent to the court's ruling."""
    template, _ = prompts.load("coverage")
    labels = short_ids(candidates)
    back = {v: k for k, v in labels.items()}
    rows = list(candidates[["cand_id", "text"]].itertuples(index=False))
    random.Random(f"coverage|{judge}|{candidates['term_id'].iloc[0]}").shuffle(rows)
    listing = "\n".join(f"- [{labels[cid]}] {text}" for cid, text in rows)
    prompt = template.substitute(
        claim_text=claim_text, term_text=term_text, ruling=ruling, candidates=listing
    )
    data = elicitor.ask(prompt, coverage_schema(sorted(back))).data
    return [back[m] for m in dict.fromkeys(data["matches"]) if m in back]


def covered(term_id: str, votes: list[list[str]], majority: float) -> dict[str, Any]:
    """Coverage of one term from each judge's matches.

    `matched` lists candidates a share of judges above `majority` matched to
    the ruling. A term is covered when some candidate is matched, or when a
    majority of judges each matched some candidate (they may disagree on
    which of two near-equivalent candidates is the match).
    """
    counts: dict[str, int] = {}
    for v in votes:
        for cid in v:
            counts[cid] = counts.get(cid, 0) + 1
    n = len(votes)
    matched = sorted(c for c, k in counts.items() if k / n > majority)
    any_share = sum(1 for v in votes if v) / n if n else 0.0
    return {
        "term_id": term_id,
        "judges": n,
        "matched": matched,
        "any_match_share": any_share,
        "covered": bool(matched) or any_share > majority,
    }
