"""Parallel spec terms for every claim phrase the dispersion study read.

`detect` flags a terminology mismatch when the specification names a claim
element in other words far more often than in the claim's own. Its parallel
terms came from the candidate generators, which read only the terms a court
construed. This asks for them on every phrase of the dispersion study
(disputed, agreed and unflagged), blind to the tier, so the flag can be
compared across tiers (docs/absent_terms.md, follow-ups).

One request per patent and agent lists all the patent's phrases, shuffled,
after the patent's grant passages.
"""

from __future__ import annotations

import random
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.mismatch.detect import detect
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing
from markmanator.scoring.pilot import ResponseStore, _run


def spec_terms_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "terms": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "term_id": {"type": "string", "enum": ids},
                        "spec_terms": {"type": "array", "items": {"type": "string"}},
                        "explicit_link": {"type": "boolean"},
                    },
                    "required": ["term_id", "spec_terms", "explicit_link"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["terms"],
        "additionalProperties": False,
    }


def elicit_spec_terms(
    elicitor: Elicitor, agent: dict[str, Any], units: pd.DataFrame, passages: pd.DataFrame
) -> list[dict[str, Any]]:
    """One agent's report on every phrase of one patent."""
    template, prompt_id = prompts.load("spec_terms")
    listed = units[["unit_id", "text"]].to_records(index=False).tolist()
    random.Random(agent["order_seed"]).shuffle(listed)
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        passages=listing, terms="\n".join(f'- [{uid}] "{text}"' for uid, text in listed)
    )
    ids = sorted(units["unit_id"])
    result = elicitor.ask(prompt, spec_terms_schema(ids))
    got = {a["term_id"]: a for a in result.data["terms"]}
    missing = set(ids) - set(got)
    if missing:
        raise ValueError(f"agent {agent['agent_id']} skipped {len(missing)} term(s)")
    return [
        {
            "unit_id": uid,
            "agent_id": agent["agent_id"],
            "spec_terms": [s.strip() for s in got[uid]["spec_terms"] if s.strip()][:3],
            "explicit_link": bool(got[uid]["explicit_link"]),
            "model": result.model,
            "prompt_id": prompt_id,
        }
        for uid in ids
    ]


def spec_terms(
    units: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    passages_by_patent: dict[str, pd.DataFrame],
    workers: int = 8,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every agent's reports on every patent's phrases."""

    def job(patent: str, agent: dict[str, Any]) -> list[dict[str, Any]]:
        view = store.view("spec_terms", agent["agent_id"])
        on_patent = units[units["patent_no"] == patent]
        return elicit_spec_terms(view, agent, on_patent, passages_by_patent[patent])

    jobs = [
        (f"spec_terms|{a['agent_id']}|{p}", lambda p=p, a=a: job(p, a))
        for p in sorted(units["patent_no"].unique())
        for a in agents
    ]
    results, failures = _run(jobs, workers)
    rows = [r for k in sorted(results) for r in results[k]]
    return pd.DataFrame(rows), pd.DataFrame(failures)


def mismatch_rows(
    units: pd.DataFrame, spec_text: dict[str, str], reports: pd.DataFrame, ratio: float
) -> pd.DataFrame:
    """`detect` on each phrase, from its patent's spec text and the agents' reports."""
    by_unit = (
        {u: g.to_dict("records") for u, g in reports.groupby("unit_id")} if len(reports) else {}
    )
    return pd.DataFrame(
        [
            detect(u.unit_id, u.text, spec_text[u.patent_no], by_unit.get(u.unit_id, []), ratio)
            for u in units.itertuples()
        ]
    )
