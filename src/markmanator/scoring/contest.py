"""Contestedness: a blind reading of claim terms, litigated or not.

The dispersion study (docs/dispersion_pilot.md, Part L) asks whether the
terms parties fight over read as more contested than the terms they leave
alone in the same claims. Every instrument before this one needed both
parties' proposals, so it could not read a term nobody disputed. This one
needs none: each agent reads the whole patent and rates a shuffled list of
its claim terms, with nothing to say which were disputed.

Three tiers of terms share each patent's list:

- disputed: every term the parties disputed in a case on the patent;
- agreed: terms a party named and the parties then agreed on;
- unflagged: phrases from the same asserted claims that no party named,
  segmented by one request per claim and sampled two per disputed term.

Each agent reads twice, once as the patent owner's counsel and once as an
accused infringer's, so the study can measure both the spread across agents
and the gap between the sides (Priest and Klein's divergent expectations).
A second set of agents rereads a sample of patents for the reliability gate.
"""

from __future__ import annotations

import hashlib
import logging
import math
import random
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.ingest.grant import parse_grant
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing
from markmanator.scoring.pilot import ResponseStore, _run
from markmanator.scoring.rebuild import patent_passages

log = logging.getLogger(__name__)

FRAMINGS = {
    "owner": (
        "You are counsel to the patent owner, which has asserted these claims against a "
        "competitor's product. Give your own assessment, as that party's counsel would make it."
    ),
    "accused": (
        "You are counsel to a company accused of infringing these claims. Give your own "
        "assessment, as that party's counsel would make it."
    ),
}
MEASURES = ["p_owner", "p_plain", "p_invalid"]
ARTICLES = re.compile(r"^(a|an|the|said|each|one or more|at least one)\s+")


def normalize(text: str) -> str:
    """Lowercase words only, without brackets, punctuation or a leading article."""
    t = re.sub(r"\[[^\]]*\]", " ", str(text).lower())
    t = re.sub(r"[^a-z0-9\s-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return ARTICLES.sub("", t)


def overlaps(a: str, b: str) -> bool:
    """Whether two normalized terms name the same thing: one contains the
    other, or they share at least half their words."""
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    wa, wb = set(a.split()), set(b.split())
    return len(wa & wb) / len(wa | wb) >= 0.5


def unit_id(patent_no: str, text: str) -> str:
    """An id that says nothing about the term's tier."""
    return "u" + hashlib.sha256(f"{patent_no}|{normalize(text)}".encode()).hexdigest()[:8]


def terms_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"terms": {"type": "array", "items": {"type": "string"}}},
        "required": ["terms"],
        "additionalProperties": False,
    }


def contest_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "terms": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "term_id": {"type": "string", "enum": ids},
                        "p_owner": {"type": "number"},
                        "p_plain": {"type": "number"},
                        "p_invalid": {"type": "number"},
                        "narrower": {"type": "string"},
                    },
                    "required": ["term_id", *MEASURES, "narrower"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["terms"],
        "additionalProperties": False,
    }


def _patents_of(row: Any, candidates: list[str], claims_text: dict[str, str]) -> list[str]:
    """The patents a named term belongs to, among the case's scored patents.

    The `patents` field reads as the statement gave it ("'310 patent",
    "6,594,691;7,269,636"); three-digit tails pick the patents, and failing
    that, the patents whose claims contain the term. A term named against
    several patents is named on each.
    """
    tails = {re.sub(r"\D", "", d)[-3:] for d in re.findall(r"\d[\d,]*", str(row.patents))}
    hit = [p for p in candidates if p[-3:] in tails]
    if hit:
        return hit
    if tails or len(candidates) == 1:  # numbered patents that were not scored, or the only one
        return [] if tails else candidates
    term = normalize(row.claim_text)
    return [p for p in candidates if term and term in claims_text[p]]


def named_units(
    plan: pd.DataFrame, terms: pd.DataFrame, grant_path: Callable[[str], Path | None]
) -> tuple[pd.DataFrame, int]:
    """Disputed and agreed terms on the plan's patents, one row per distinct term per patent.

    A term disputed in any case on the patent counts as disputed there.
    Returns the units and the number of named terms on no scored patent.
    """
    patents = sorted(plan["patent_no"].unique())
    claims_text = {
        p: normalize(" ".join(t for _, t in parse_grant(grant_path(p), p).claims)) for p in patents
    }
    by_case = plan.groupby("case_id")["patent_no"].agg(lambda s: sorted(s.unique()))
    planned = plan.set_index("term_id")
    rows, lost = [], 0
    for row in terms[terms["case_id"].isin(by_case.index)].itertuples():
        if row.term_id in planned.index:
            found = [planned.loc[row.term_id, "patent_no"]]
        else:
            found = _patents_of(row, by_case[row.case_id], claims_text)
        if not found:
            lost += 1
        rows += [
            {
                "patent_no": patent,
                "text": row.claim_text,
                "tier": "disputed" if bool(row.disputed) else "agreed",
                "scored": row.term_id in planned.index,
                "source_term_id": row.term_id,
            }
            for patent in found
        ]
    units = pd.DataFrame(rows)
    units["unit_id"] = [
        unit_id(p, t) for p, t in zip(units["patent_no"], units["text"], strict=True)
    ]
    # One row per unit: disputed wins over agreed, a scored term over an unscored one.
    units = units.sort_values(["tier", "scored"], ascending=[False, False])
    units = units.groupby("unit_id", as_index=False).agg(
        patent_no=("patent_no", "first"),
        text=("text", "first"),
        tier=("tier", "first"),
        scored=("scored", "max"),
        source_term_ids=("source_term_id", lambda s: ";".join(sorted(s))),
    )
    return units, lost


def segment_claims(
    plan: pd.DataFrame, store: ResponseStore, agent: dict[str, Any], workers: int = 8
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every phrase a party could ask to construe, from each asserted claim in the plan."""
    template, prompt_id = prompts.load("contest_terms")
    claims = plan.drop_duplicates(["patent_no", "claim_no"])[
        ["patent_no", "claim_no", "claim_text"]
    ]

    def job(c: Any) -> pd.DataFrame:
        view = store.view("contest_terms", agent["agent_id"])
        result = view.ask(template.substitute(claim_text=c.claim_text), terms_schema())
        phrases = [p for p in dict.fromkeys(result.data["terms"]) if normalize(p)]
        return pd.DataFrame(
            {
                "patent_no": c.patent_no,
                "claim_no": c.claim_no,
                "text": phrases,
                "prompt_id": prompt_id,
            }
        )

    jobs = [
        (f"contest_terms|{c.patent_no}|{c.claim_no}", lambda c=c: job(c))
        for c in claims.itertuples()
    ]
    results, failures = _run(jobs, workers)
    rows = [results[k] for k in sorted(results)]
    return (
        pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(),
        pd.DataFrame(failures),
    )


def sample_unflagged(
    named: pd.DataFrame, phrases: pd.DataFrame, per_disputed: int = 2, seed: int = 20261020
) -> pd.DataFrame:
    """Phrases from the asserted claims that overlap no named term, two per disputed term.

    Sampling is per patent, from the claims the plan names for it.
    """
    rng = random.Random(seed)
    rows = []
    for patent, ph in phrases.groupby("patent_no"):
        names = [normalize(t) for t in named.loc[named["patent_no"] == patent, "text"]]
        pool = {}
        for text in ph["text"]:
            n = normalize(text)
            if n and not any(overlaps(n, m) for m in names):
                pool.setdefault(n, text)
        pool = sorted(pool.values())
        disputed = int(((named["patent_no"] == patent) & (named["tier"] == "disputed")).sum())
        for text in rng.sample(pool, min(per_disputed * disputed, len(pool))):
            rows.append({"patent_no": patent, "text": text, "tier": "unflagged", "scored": False})
    out = pd.DataFrame(rows)
    out["unit_id"] = [unit_id(p, t) for p, t in zip(out["patent_no"], out["text"], strict=True)]
    out["source_term_ids"] = ""
    return out.drop_duplicates("unit_id")


def elicit_contest(
    elicitor: Elicitor,
    agent: dict[str, Any],
    framing: str,
    units: pd.DataFrame,
    passages: pd.DataFrame,
    floor: float = 0.01,
) -> pd.DataFrame:
    """One agent's reading, under one framing, of every unit on a patent."""
    template, prompt_id = prompts.load("contest")
    listed = units[["unit_id", "text"]].to_records(index=False).tolist()
    random.Random(f"{agent['order_seed']}|{framing}").shuffle(listed)
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        passages=listing,
        framing=FRAMINGS[framing],
        terms="\n".join(f'- [{uid}] "{text}"' for uid, text in listed),
    )
    ids = sorted(units["unit_id"])
    result = elicitor.ask(prompt, contest_schema(ids))
    got = {a["term_id"]: a for a in result.data["terms"]}
    missing = set(ids) - set(got)
    if missing:
        raise ValueError(f"agent {agent['agent_id']} skipped {len(missing)} term(s)")
    rows = []
    for uid in ids:
        a = got[uid]
        row = {m: min(max(float(a[m]), floor), 1 - floor) for m in MEASURES}
        row |= {f"logit_{m}": math.log(row[m] / (1 - row[m])) for m in MEASURES}
        rows.append({"unit_id": uid, **row, "narrower": a["narrower"]})
    return pd.DataFrame(rows).assign(
        agent_id=agent["agent_id"], framing=framing, model=result.model, prompt_id=prompt_id
    )


def contest(
    units: pd.DataFrame,
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    grant_path: Callable[[str], Path | None],
    rerun_patents: list[str],
    n_agents: int = 5,
    workers: int = 8,
    prosecution: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The main reading (the first `n_agents` agents, every patent) and the
    rereading (the next `n_agents`, on `rerun_patents`), under both framings.

    An agent's two framings run in sequence, so the patent stays cached.
    """
    passages_by_patent = patent_passages(plan, grant_path, prosecution)
    main, rerun = agents[:n_agents], agents[n_agents : 2 * n_agents]

    def queue(patent: str, agent: dict[str, Any], run: str) -> tuple[list, list]:
        out, failed = [], []
        on_patent = units[units["patent_no"] == patent]
        for framing in FRAMINGS:
            try:
                view = store.view("contest", agent["agent_id"])
                df = elicit_contest(view, agent, framing, on_patent, passages_by_patent[patent])
                out.append(df.assign(patent_no=patent, run=run))
            except Exception as exc:  # one request's failure leaves the queue running
                label = f"contest|{agent['agent_id']}|{framing}|{patent}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return out, failed

    jobs = [
        (f"contest|{a['agent_id']}|{p}", lambda p=p, a=a, r=run: queue(p, a, r))
        for run, chosen, pats in [
            ("main", main, sorted(passages_by_patent)),
            ("rerun", rerun, rerun_patents),
        ]
        for p in pats
        for a in chosen
    ]
    results, failures = _run(jobs, workers)
    rows = [df for k in sorted(results) for df in results[k][0]]
    failures += [f for k in sorted(results) for f in results[k][1]]
    return (
        pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(),
        pd.DataFrame(failures),
    )


def rerun_sample(patents: list[str], share: float = 0.25, seed: int = 20261020) -> list[str]:
    """The patents the second set of agents rereads."""
    patents = sorted(patents)
    return sorted(random.Random(seed).sample(patents, round(share * len(patents))))
