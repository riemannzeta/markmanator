"""Elicit the ordinary-usage prior over candidate constructions.

The prior is elicited from the claim language without the spec. The legal
standard is meaning to a person of ordinary skill at the filing date, and
model training postdates most filings; version 1 accepts that gap and records
the serving model with every prior.
"""

from __future__ import annotations

import math
import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor

PRIOR_TEMPLATES = {"ordinary": "prior_ordinary", "dictionary": "prior_dictionary"}


def prior_schema(cand_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "assessments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "cand_id": {"type": "string", "enum": cand_ids},
                        "probability": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["cand_id", "probability", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["assessments"],
        "additionalProperties": False,
    }


def elicit_prior(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    candidates: pd.DataFrame,
    source: str = "ordinary",
    floor: float = 1e-4,
    reverse: bool = False,
) -> pd.DataFrame:
    """One agent's prior over the candidates, as rows of the priors table.

    Probabilities below `floor` are raised to it before renormalizing: a zero
    prior would let no evidence revive a construction. `reverse` lists the
    agent's candidates in the opposite order (rebuild step 4 checks that the
    order does not move the prior); its rows' prompt id ends in "/reversed".
    """
    template, prompt_id = prompts.load(PRIOR_TEMPLATES[source])
    cands = candidates[["cand_id", "text"]].to_records(index=False).tolist()
    random.Random(agent["order_seed"]).shuffle(cands)
    if reverse:
        cands.reverse()
    listing = "\n".join(f"- [{cid}] {text}" for cid, text in cands)
    prompt = template.substitute(claim_text=claim_text, term_text=term_text, candidates=listing)
    ids = sorted(cid for cid, _ in cands)
    result = elicitor.ask(prompt, prior_schema(ids))

    probs = {a["cand_id"]: float(a["probability"]) for a in result.data["assessments"]}
    missing = set(ids) - set(probs)
    if missing:
        raise ValueError(f"agent {agent['agent_id']} gave no probability for {sorted(missing)}")
    raised = {cid: max(p, floor) for cid, p in probs.items() if cid in ids}
    total = sum(raised.values())
    return pd.DataFrame(
        {
            "term_id": term_id,
            "cand_id": list(raised),
            "agent_id": agent["agent_id"],
            "log_prior": [math.log(p / total) for p in raised.values()],
            "prior_source": source,
            "model": result.model,
            "prompt_id": f"{prompt_id}/reversed" if reverse else prompt_id,
        }
    )
