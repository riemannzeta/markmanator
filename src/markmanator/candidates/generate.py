"""Stage 3a: build each term's candidate set.

Courts often adopt neither party's construction, so the candidate set starts
from the parties' proposals and adds:

- "plain and ordinary meaning, no construction needed", for every term. The
  plan seeds it only when a party asks for it; courts give that ruling on
  terms where neither party did, so the pilot seeds it everywhere and reports
  coverage with and without it.
- constructions an agent proposes along deliberate axes (broadest,
  narrowest, intermediate, the spec's own terminology, dictionary), reading
  the claim, the spec, and both proposals;
- the construction an agent would adopt as a neutral judge, and its closest
  alternative, written without seeing either party's proposal.

The axis request also reports the words the spec uses for the claimed
element, which mismatch detection counts (`mismatch.detect`).
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing

AXES = ["broadest", "narrowest", "intermediate", "spec_terminology", "dictionary"]
PLAIN_TEXT = "Plain and ordinary meaning; no construction necessary."
_INDEFINITE = re.compile(r"^\W*(this term is |the term is )?indefinite\b[^.;]{0,80}\W*$", re.I)


def is_indefiniteness(text: str) -> bool:
    """A proposal that the term is indefinite states no meaning to score."""
    return bool(_INDEFINITE.match(text or ""))


def seeds(term_id: str, proposals: pd.DataFrame) -> pd.DataFrame:
    """Each party's proposal that states a meaning, plus plain meaning."""
    rows = [
        {
            "cand_id": p.cand_id,
            "term_id": term_id,
            "text": p.text,
            "source": p.source,
            "axis": None,
            "agent_id": None,
        }
        for p in proposals.sort_values("source").itertuples()
        if not is_indefiniteness(p.text)
    ]
    rows.append(
        {
            "cand_id": f"{term_id}:plain",
            "term_id": term_id,
            "text": PLAIN_TEXT,
            "source": "plain_meaning",
            "axis": None,
            "agent_id": None,
        }
    )
    return pd.DataFrame(rows)


def axis_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "axis": {"type": "string", "enum": AXES},
                        "text": {"type": "string"},
                        "same_as": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["axis", "text", "same_as", "reason"],
                    "additionalProperties": False,
                },
            },
            "spec_terms": {"type": "array", "items": {"type": "string"}},
            "explicit_link": {"type": "boolean"},
            "link_passage": {"type": "string"},
        },
        "required": ["candidates", "spec_terms", "explicit_link", "link_passage"],
        "additionalProperties": False,
    }


def neutral_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "constructions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string", "enum": ["adopt", "alternative"]},
                        "plain_meaning": {"type": "boolean"},
                        "text": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["role", "plain_meaning", "text", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["constructions"],
        "additionalProperties": False,
    }


def _proposal_listing(proposals: pd.DataFrame) -> str:
    labels = {"party_a": "Plaintiff", "party_b": "Defendant"}
    return "\n".join(
        f"- {labels.get(p.source, p.source)}: {p.text}"
        for p in proposals.sort_values("source").itertuples()
    )


def generate_axes(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    proposals: pd.DataFrame,
    passages: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """One agent's axis candidates, and what it reports about the spec's terms."""
    template, prompt_id = prompts.load("generate_candidates")
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        passages=listing,
        term_text=term_text,
        claim_text=claim_text,
        proposals=_proposal_listing(proposals),
    )
    result = elicitor.ask(prompt, axis_schema())
    rows, seen = [], {}
    for item in result.data["candidates"]:
        text = (item["text"] or "").strip()
        if not text:
            continue
        seen[item["axis"]] = seen.get(item["axis"], 0) + 1
        suffix = "" if seen[item["axis"]] == 1 else f"-{seen[item['axis']]}"
        rows.append(
            {
                "cand_id": f"{term_id}:{agent['agent_id']}-{item['axis']}{suffix}",
                "term_id": term_id,
                "text": text,
                "source": "generated",
                "axis": item["axis"],
                "agent_id": agent["agent_id"],
                "reason": item["reason"],
                "model": result.model,
                "prompt_id": prompt_id,
            }
        )
    spec = {
        "term_id": term_id,
        "agent_id": agent["agent_id"],
        "spec_terms": [s.strip() for s in result.data["spec_terms"] if s.strip()][:3],
        "explicit_link": bool(result.data["explicit_link"]),
        "link_passage": result.data["link_passage"],
    }
    return pd.DataFrame(rows), spec


def generate_neutral(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    passages: pd.DataFrame,
) -> pd.DataFrame:
    """One agent's construction as a neutral judge, and its closest alternative."""
    template, prompt_id = prompts.load("generate_neutral")
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(passages=listing, term_text=term_text, claim_text=claim_text)
    result = elicitor.ask(prompt, neutral_schema())
    rows, seen = [], {}
    for item in result.data["constructions"]:
        text = PLAIN_TEXT if item["plain_meaning"] else (item["text"] or "").strip()
        if not text:
            continue
        role = f"neutral_{item['role']}"
        seen[role] = seen.get(role, 0) + 1
        suffix = "" if seen[role] == 1 else f"-{seen[role]}"
        rows.append(
            {
                "cand_id": f"{term_id}:{agent['agent_id']}-{role}{suffix}",
                "term_id": term_id,
                "text": text,
                "source": "plain_meaning" if item["plain_meaning"] else "generated",
                "axis": role,
                "agent_id": agent["agent_id"],
                "reason": item["reason"],
                "model": result.model,
                "prompt_id": prompt_id,
            }
        )
    return pd.DataFrame(rows)


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split())


def drop_verbatim(candidates: pd.DataFrame) -> pd.DataFrame:
    """Drop a candidate whose text repeats an earlier one's word for word.

    Seeds come first, so a generated copy of a proposal or of plain meaning
    yields to the seed. Equivalence beyond identical wording is left to the
    judges (`candidates.dedupe`).
    """
    key = candidates["text"].map(_norm)
    return candidates[~pd.DataFrame({"t": candidates["term_id"], "k": key}).duplicated()]
