"""Phase 3: measure how far rewording a construction moves its Bayes factor.

For every term the pilot scored, an agent restates each party's proposal
several ways, and independent judges check that each restatement keeps the
original's scope exactly. The ensemble then scores the pair again under each
accepted restatement, with the same prompts, passage orders, and orientation
as the canonical run, so only the wording differs.

A second measurement separates wording from sampling: each agent scores the
canonical pair a second time, with an identical prompt. Its spread is the
noise a paraphrase run would show even if wording had no effect.

Every response is stored before any table is built, as in Phase 2, so the
tables rebuild offline.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.diagnostics.paraphrase import REPLICATE_PREFIX
from markmanator.ingest.grant import grant_passages, parse_grant
from markmanator.scoring.bayes_factor import elicit_bayes_factors
from markmanator.scoring.pilot import ResponseStore, _complete, _run

log = logging.getLogger(__name__)

GENERATOR = "paraphraser"
PARAPHRASE_PREFIX = "para-"


def paraphrase_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"restatements": {"type": "array", "items": {"type": "string"}}},
        "required": ["restatements"],
        "additionalProperties": False,
    }


def equivalence_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "judgments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "restatement_id": {"type": "string", "enum": ids},
                        "equivalent": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                    "required": ["restatement_id", "equivalent", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["judgments"],
        "additionalProperties": False,
    }


def is_replicate(paraphrase_id: str) -> bool:
    return str(paraphrase_id).startswith(REPLICATE_PREFIX)


# ---------------------------------------------------------------------------
# Restatements


def restate(
    store: ResponseStore,
    term_id: str,
    cand_id: str,
    claim_text: str,
    term_text: str,
    text: str,
    n_generate: int,
    n_judges: int,
) -> pd.DataFrame:
    """Restatements of one proposal, each with its judges' votes.

    Judges see the restatements in an order of their own, so a judge's
    position effects do not line up with the generator's ranking.
    """
    template, prompt_id = prompts.load("paraphrase")
    prompt = template.substitute(
        claim_text=claim_text, term_text=term_text, text=text, n=n_generate
    )
    result = store.ask("paraphrase", GENERATOR, prompt, paraphrase_schema())
    restatements = [r.strip() for r in result.data["restatements"] if r and r.strip()]
    restatements = list(dict.fromkeys(r for r in restatements if r != text.strip()))[:n_generate]
    ids = [f"r{i + 1}" for i in range(len(restatements))]
    votes = {rid: [] for rid in ids}
    if restatements:
        eq_template, eq_prompt_id = prompts.load("equivalence")
        for j in range(n_judges):
            order = ids[j % len(ids) :] + ids[: j % len(ids)]
            listing = "\n".join(f"- [{rid}] {restatements[ids.index(rid)]}" for rid in order)
            eq_prompt = eq_template.substitute(
                claim_text=claim_text, term_text=term_text, text=text, restatements=listing
            )
            judged = store.ask(
                "equivalence", f"judge-{j + 1}", eq_prompt, equivalence_schema(ids)
            ).data["judgments"]
            for item in judged:
                votes[item["restatement_id"]].append(bool(item["equivalent"]))
    return pd.DataFrame(
        {
            "term_id": term_id,
            "cand_id": cand_id,
            "rank": range(1, len(restatements) + 1),
            "text": restatements,
            "votes_equivalent": [sum(votes[rid]) for rid in ids],
            "votes": [len(votes[rid]) for rid in ids],
            "model": result.model,
            "prompt_id": prompt_id,
        }
    )


def accept(restatements: pd.DataFrame, n_keep: int) -> pd.DataFrame:
    """Keep the first `n_keep` restatements of each proposal that every judge accepts."""
    r = restatements.copy()
    r["accepted"] = (r["votes"] > 0) & (r["votes_equivalent"] == r["votes"])
    r["paraphrase_id"] = pd.NA
    for _, g in r[r["accepted"]].groupby(["term_id", "cand_id"]):
        keep = g.sort_values("rank").head(n_keep)
        r.loc[keep.index, "paraphrase_id"] = [
            f"{PARAPHRASE_PREFIX}{k}" for k in range(1, len(keep) + 1)
        ]
    return r


def paraphrase_pairs(plan: pd.DataFrame, accepted: pd.DataFrame, n_keep: int) -> pd.DataFrame:
    """The restated pairs to score: one row per term and paraphrase id.

    Paraphrase k pairs the k-th accepted restatement of each proposal. Where a
    proposal has fewer than k accepted restatements, its original text stands
    in: the pair is still an equivalent restatement of the original pair.
    A paraphrase id with no restatement on either side is not scored.
    """
    kept = accepted.dropna(subset=["paraphrase_id"]).set_index(
        ["term_id", "cand_id", "paraphrase_id"]
    )["text"]
    rows = []
    for t in plan.itertuples():
        for k in range(1, n_keep + 1):
            pid = f"{PARAPHRASE_PREFIX}{k}"
            a = kept.get((t.term_id, t.cand_a, pid))
            b = kept.get((t.term_id, t.cand_b, pid))
            if a is None and b is None:
                continue
            rows.append(
                {
                    "term_id": t.term_id,
                    "patent_no": t.patent_no,
                    "paraphrase_id": pid,
                    "text_a": a if a is not None else t.text_a,
                    "text_b": b if b is not None else t.text_b,
                    "restated_a": a is not None,
                    "restated_b": b is not None,
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Scoring


@dataclass
class StabilityResult:
    restatements: pd.DataFrame
    pairs: pd.DataFrame
    measurements: pd.DataFrame
    failures: pd.DataFrame


def run(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    grant_path: Callable[[str], Path | None],
    n_keep: int = 2,
    n_generate: int = 4,
    n_judges: int = 3,
    replicates: int = 1,
    workers: int = 8,
    restate_store: ResponseStore | None = None,
) -> StabilityResult:
    """Restate, judge, and rescore every planned term.

    `restate_store` serves the restatement and equivalence requests, which
    measure nothing and can run at a lower effort than the Bayes factors.
    """
    restate_store = restate_store or store
    # Restatements: small requests, independent of the patent.
    jobs = []
    for t in plan.itertuples():
        for cand_id, text in ((t.cand_a, t.text_a), (t.cand_b, t.text_b)):

            def job(t=t, cand_id=cand_id, text=text):
                return restate(
                    restate_store,
                    t.term_id,
                    cand_id,
                    t.claim_text,
                    t.term,
                    text,
                    n_generate,
                    n_judges,
                )

            jobs.append((f"restate|{t.term_id}|{cand_id}", job))
    results, failures = _run(jobs, workers)
    results = dict(sorted(results.items()))
    restatements = accept(
        pd.concat(results.values(), ignore_index=True) if results else _empty_restatements(),
        n_keep,
    )
    pairs = paraphrase_pairs(plan, restatements, n_keep)

    # Bayes factors: one queue per (patent, agent), as in Phase 2, so each
    # request after the first reads that patent's passages from the cache.
    by_term = plan.set_index("term_id")
    passages_by_patent = {
        p: grant_passages(parse_grant(grant_path(p), p)) for p in sorted(plan["patent_no"].unique())
    }

    def queue(patent: str, agent: dict[str, Any]) -> tuple[list[pd.DataFrame], list[dict]]:
        out, failed = [], []
        todo = []
        for t in plan[plan["patent_no"] == patent].itertuples():
            for r in range(1, replicates + 1):
                todo.append((t.term_id, f"{REPLICATE_PREFIX}{r}", t.text_a, t.text_b))
            for p in pairs[pairs["term_id"] == t.term_id].itertuples():
                todo.append((t.term_id, p.paraphrase_id, p.text_a, p.text_b))
        for term_id, pid, text_a, text_b in todo:
            t = by_term.loc[term_id]
            # A replicate repeats the canonical prompt exactly; only the store
            # key differs, so the response is a fresh sample.
            store_agent = f"{agent['agent_id']}#{pid}" if is_replicate(pid) else agent["agent_id"]
            try:
                out.append(
                    elicit_bayes_factors(
                        store.view("bayes_factor", store_agent),
                        agent,
                        term_id,
                        t.claim_text,
                        t.term,
                        (t.cand_a, text_a),
                        (t.cand_b, text_b),
                        passages_by_patent[patent],
                        paraphrase_id=pid,
                    )
                )
            except Exception as exc:  # one failure leaves the queue running
                label = f"bf|{agent['agent_id']}|{term_id}|{pid}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return out, failed

    bf_jobs = [
        (f"bf|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: queue(p, a))
        for patent in passages_by_patent
        for agent in agents
    ]
    bf_results, bf_failures = _run(bf_jobs, workers)
    bf_results = dict(sorted(bf_results.items()))
    raw = [df for v in bf_results.values() for df in v[0]]
    failures += bf_failures + [f for v in bf_results.values() for f in v[1]]
    measurements = pd.DataFrame()
    if raw:
        frames = pd.concat(raw, ignore_index=True)
        # Complete each paraphrase separately, so a passage one run listed
        # carries every agent's value in that run, as Phase 2's tables do.
        measurements = pd.concat(
            [_complete(g) for _, g in frames.groupby("paraphrase_id", sort=True)],
            ignore_index=True,
        )
    return StabilityResult(
        restatements=restatements,
        pairs=pairs,
        measurements=measurements,
        failures=pd.DataFrame(failures),
    )


def _empty_restatements() -> pd.DataFrame:
    cols = ["term_id", "cand_id", "rank", "text", "votes_equivalent", "votes", "model", "prompt_id"]
    return pd.DataFrame({c: [] for c in cols})


def request_count(
    plan: pd.DataFrame, n_agents: int, n_keep: int, n_judges: int, replicates: int
) -> dict[str, int]:
    """Requests a full run makes, at most (unaccepted restatements score nothing)."""
    proposals = 2 * len(plan)
    return {
        "paraphrase": proposals,
        "equivalence": proposals * n_judges,
        "bayes_factor (at most)": len(plan) * n_agents * (n_keep + replicates),
    }
