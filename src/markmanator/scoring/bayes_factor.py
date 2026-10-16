"""Elicit per-passage log Bayes factors for a pair of constructions.

One request asks an agent to read every passage for one pair and list those
that discriminate; a passage the agent leaves out is stored as log B = 0, so
every passage still gets a measurement. Agents see the passages in their own
order, and half see the pair reversed, so passage-order and position effects
show up as dispersion instead of bias. Stored log B is always oriented as
ln P(passage | cand_a) / P(passage | cand_b).

An agent's passage order depends on its seed and the patent, not the term, so
the passage block forms a prompt prefix that every term scored against that
patent shares (see `CACHE_MARK`).
"""

from __future__ import annotations

import hashlib
import logging
import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.tables import BASE_PARAPHRASE, NO_BRANCH

log = logging.getLogger(__name__)

VARIANTS = {
    "plain": "",
    "adversarial": (
        "\nBefore scoring a passage, ask how the other drafter would have written the "
        "same point. Score only what the passage's actual wording reveals.\n"
    ),
}


def passage_listing(passages: pd.DataFrame, order_seed: int) -> tuple[str, list[str]]:
    """The passages as prompt text, in an order fixed by the agent and the patent."""
    cols = ["passage_id", "text"] + (["section"] if "section" in passages else [])
    rows = passages[cols].to_records(index=False).tolist()
    patents = (
        ",".join(sorted(passages["patent_no"].astype(str).unique()))
        if ("patent_no" in passages)
        else ""
    )
    random.Random(f"{order_seed}|{patents}").shuffle(rows)
    blocks = []
    for row in rows:
        pid, text = row[0], row[1]
        section = row[2] if len(row) > 2 and row[2] else ""
        blocks.append(f"[{pid}]{f' ({section})' if section else ''} {text}")
    return "\n\n".join(blocks), sorted(r[0] for r in rows)


def bayes_factor_schema() -> dict[str, Any]:
    """Passage ids are checked after the response, not by enum: a long spec's
    ids would exceed what a structured-output schema can hold."""
    return {
        "type": "object",
        "properties": {
            "passages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "passage_id": {"type": "string"},
                        "log_bf": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["passage_id", "log_bf", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["passages"],
        "additionalProperties": False,
    }


def model_family(model: str) -> str:
    return model.split("-")[0] if model else "unknown"


def measurement_id(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _resolve_id(pid: str, ids: list[str]) -> str:
    """A listed id, or the one listed id ending in ":<pid>".

    In about 2% of the pilot's responses the agent dropped the "<patent>:"
    prefix from every id it cited, which would silently record them all as 0.
    """
    if pid in ids:
        return pid
    matches = [i for i in ids if i.endswith(f":{pid}")]
    return matches[0] if len(matches) == 1 else pid


def elicit_bayes_factors(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    cand_a: tuple[str, str],
    cand_b: tuple[str, str],
    passages: pd.DataFrame,
    paraphrase_id: str = BASE_PARAPHRASE,
) -> pd.DataFrame:
    """One agent's log B for every passage, as rows of the measurements table.

    `cand_a` and `cand_b` are (cand_id, text); pass paraphrased texts with a
    matching `paraphrase_id` to measure paraphrase stability.
    """
    template, prompt_id = prompts.load("bayes_factor")
    variant = agent.get("prompt_variant", "plain")
    rng = random.Random(f"{agent['order_seed']}|{term_id}|{cand_a[0]}|{cand_b[0]}")
    flip = rng.random() < 0.5
    first, second = (cand_b, cand_a) if flip else (cand_a, cand_b)

    listing, ids = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        term_text=term_text,
        claim_text=claim_text,
        text_a=first[1],
        text_b=second[1],
        variant_instruction=VARIANTS[variant],
        passages=listing,
    )
    result = elicitor.ask(prompt, bayes_factor_schema())

    scored = {
        _resolve_id(p["passage_id"], ids): float(p["log_bf"]) for p in result.data["passages"]
    }
    unknown = set(scored) - set(ids)
    if unknown:
        log.warning(
            "%s on %s: ignored unknown passage ids %s",
            agent["agent_id"],
            term_id,
            sorted(unknown)[:5],
        )
    full_prompt_id = f"{prompt_id}/{variant}"
    sign = -1.0 if flip else 1.0
    return pd.DataFrame(
        [
            {
                "meas_id": measurement_id(
                    term_id,
                    cand_a[0],
                    cand_b[0],
                    pid,
                    agent["agent_id"],
                    full_prompt_id,
                    paraphrase_id,
                ),
                "term_id": term_id,
                "cand_a": cand_a[0],
                "cand_b": cand_b[0],
                "passage_id": pid,
                "agent_id": agent["agent_id"],
                "model_family": model_family(result.model),
                "model": result.model,
                "prompt_id": full_prompt_id,
                "paraphrase_id": paraphrase_id,
                "synonym_branch": NO_BRANCH,
                "p_same": float("nan"),
                "log_bf": sign * scored.get(pid, 0.0),
            }
            for pid in ids
        ]
    )
