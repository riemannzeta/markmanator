"""Joint scoring: a term's whole candidate set in one response.

Pairwise requests let a passage's weight depend on which rival it is read
against, so log B around a loop of three candidates need not sum to zero
(docs/phase4_gate.md, section 6). A joint request shows an agent the whole
candidate set, as the prior's request does, and asks, passage by passage,
for each candidate's log B against one reference construction. Every pair's
log B is then a difference of two scores from the same response, so loops
close by construction.

Closure alone proves little: scoring each candidate against one reference in
separate requests closes loops too, and there the answer moves with the
reference. The test is reference invariance. Agents who score against the
plaintiff's proposal and agents who score against the defendant's should
imply the same differences between any two candidates, up to noise. A
centered design avoids the question by naming no reference: the agent scores
every candidate, and only differences between scores count.
"""

from __future__ import annotations

import itertools
import logging
import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import (
    VARIANTS,
    _resolve_id,
    measurement_id,
    model_family,
    passage_listing,
)
from markmanator.tables import BASE_PARAPHRASE, NO_BRANCH

log = logging.getLogger(__name__)


def joint_schema(labels: list[str]) -> dict[str, Any]:
    scores = {
        "type": "object",
        "properties": {label: {"type": "number"} for label in labels},
        "required": labels,
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "passages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "passage_id": {"type": "string"},
                        "log_bf": scores,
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


def elicit_joint(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    candidates: list[tuple[str, str]],
    reference: str | None,
    passages: pd.DataFrame,
) -> pd.DataFrame:
    """One agent's score for every candidate on every passage.

    `candidates` is (cand_id, text) for the whole set, reference included.
    With a reference, the reference scores 0 and the others are scored against
    it. With `reference=None` no candidate is special: the agent scores all of
    them, and each passage's scores are centered to sum to 0. Candidates appear
    in an order fixed by the agent and the term, labeled C1, C2, ... so that
    no label carries a source.
    """
    centered = reference is None
    template, prompt_id = prompts.load(
        "bayes_factor_centered" if centered else "bayes_factor_joint"
    )
    variant = agent.get("prompt_variant", "plain")
    texts = dict(candidates)
    others = sorted(c for c in texts if c != reference)
    random.Random(f"{agent['order_seed']}|{term_id}|joint").shuffle(others)
    labels = [f"C{i + 1}" for i in range(len(others))]
    listing, ids = passage_listing(passages, agent["order_seed"])
    fields = {
        "passages": listing,
        "term_text": term_text,
        "claim_text": claim_text,
        "constructions": "\n".join(
            f"{lab}: {texts[c]}" for lab, c in zip(labels, others, strict=True)
        ),
        "labels": ", ".join(labels),
        "variant_instruction": VARIANTS[variant],
    }
    if not centered:
        fields["reference"] = texts[reference]
    result = elicitor.ask(template.substitute(fields), joint_schema(labels))
    scored = {_resolve_id(p["passage_id"], ids): p["log_bf"] for p in result.data["passages"]}
    unknown = set(scored) - set(ids)
    if unknown:
        log.warning(
            "%s on %s: ignored unknown passage ids %s",
            agent["agent_id"],
            term_id,
            sorted(unknown)[:5],
        )
    if scored and not set(scored) - unknown:
        # Sonnet 5.5 at high effort sometimes answers with one placeholder entry.
        log.warning("%s on %s: listed no known passage", agent["agent_id"], term_id)
    by_label = dict(zip(labels, others, strict=True))
    rows = []
    for pid in ids:
        given = scored.get(pid, {})
        values = {c: float(given.get(lab, 0.0)) for lab, c in by_label.items()}
        if centered:
            mean = sum(values.values()) / len(values)
            values = {c: v - mean for c, v in values.items()}
        else:
            values = {reference: 0.0} | values
        rows += [
            {
                "term_id": term_id,
                "agent_id": agent["agent_id"],
                "reference": reference or "centered",
                "cand_id": c,
                "passage_id": pid,
                "score": v,
                "model": result.model,
                "prompt_id": f"{prompt_id}/{variant}",
            }
            for c, v in values.items()
        ]
    return pd.DataFrame(rows)


def pairwise(scores: pd.DataFrame) -> pd.DataFrame:
    """Joint scores as rows of the measurements table, for every pair of candidates.

    log B(a : b) on a passage is the agent's score for a minus its score for b,
    so the aggregation code reads joint and pairwise measurements alike.
    """
    out = []
    for (term_id, agent_id), g in scores.groupby(["term_id", "agent_id"]):
        wide = g.pivot_table(index="passage_id", columns="cand_id", values="score")
        model, prompt_id = g["model"].iloc[0], g["prompt_id"].iloc[0]
        for a, b in itertools.combinations(sorted(wide.columns), 2):
            diff = wide[a] - wide[b]
            out += [
                {
                    "meas_id": measurement_id(
                        term_id, a, b, pid, agent_id, prompt_id, BASE_PARAPHRASE
                    ),
                    "term_id": term_id,
                    "cand_a": a,
                    "cand_b": b,
                    "passage_id": pid,
                    "agent_id": agent_id,
                    "model_family": model_family(model),
                    "model": model,
                    "prompt_id": prompt_id,
                    "paraphrase_id": BASE_PARAPHRASE,
                    "synonym_branch": NO_BRANCH,
                    "p_same": float("nan"),
                    "log_bf": float(v),
                }
                for pid, v in diff.items()
            ]
    return pd.DataFrame(out)


def reference_invariance(scores: pd.DataFrame, base: str) -> pd.DataFrame:
    """Each candidate's summed log B against `base`, by the reference agents scored against.

    Summing an agent's scores over passages and subtracting its total for
    `base` puts every agent on a common footing. If joint scoring is
    reference invariant, the columns agree up to agent noise.
    """
    totals = scores.groupby(["reference", "agent_id", "cand_id"])["score"].sum().unstack("cand_id")
    totals = totals.sub(totals[base], axis=0)
    mean = totals.groupby(level="reference").mean().T
    sd = totals.groupby(level="reference").std().T.add_suffix(" sd")
    return pd.concat([mean, sd], axis=1)
