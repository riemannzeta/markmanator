"""Phase 4: build, deduplicate, and check the pilot's candidate sets.

For every disputed term in a case's final joint statement, the runner seeds
the candidate set with the parties' proposals and plain meaning, asks the
generating agents for constructions along the plan's axes and as a neutral
judge, merges equivalent candidates, flags terminology mismatch, and asks
judges whether the court's adopted construction is in the set.

Generation never sees the court's order. Only the coverage check reads the
rulings, and nothing it finds feeds back into generation.

Every response is stored before any table is built, as in Phases 2 and 3.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator.candidates import dedupe as dd
from markmanator.candidates import generate as gen
from markmanator.ingest.grant import Grant, grant_passages, parse_grant
from markmanator.mismatch.detect import detect
from markmanator.scoring import pilot as sp
from markmanator.validate import coverage as cov

log = logging.getLogger(__name__)

# Rulings that adopt a meaning the candidate set can contain.
COVERAGE_RULINGS = ["construed", "plain_meaning", "means_plus_function"]


def plan_terms(
    terms: pd.DataFrame,
    proposals: pd.DataFrame,
    cases: pd.DataFrame,
    grant_path: Callable[[str], Path | None],
    case_patents: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    """Every disputed term in a final statement, with its patent and claim where known.

    A term whose patent or grant text cannot be found keeps only its seeds:
    the generator needs the spec.
    """
    grants: dict[str, Grant | None] = {}

    def grant(n: str) -> Grant | None:
        if n not in grants:
            path = grant_path(n)
            grants[n] = parse_grant(path, n) if path else None
        return grants[n]

    final = terms[
        terms["in_final_statement"] & terms["disputed"] & (terms["term_source"] == "statement")
    ]
    rows = []
    for case_id, group in final.groupby("case_id", sort=True):
        case = cases.set_index("case_id").loc[case_id]
        known = sp.known_patents(
            case, terms[terms["case_id"] == case_id], (case_patents or {}).get(case_id, [])
        )
        for t in group.itertuples():
            patent = sp.resolve_patent(t.patents, known) or (known[0] if len(known) == 1 else None)
            if patent is None:
                users = [n for n in known if grant(n) and sp._claims_use(grant(n), t.claim_text)]
                patent = users[0] if len(users) == 1 else None
            g = grant(patent) if patent else None
            claim_no = sp.choose_claim(g, t.claims or "", t.claim_text) if g else None
            rows.append(
                {
                    "term_id": t.term_id,
                    "case_id": case_id,
                    "term": t.claim_text,
                    "patent_no": patent if g else None,
                    "claim_no": claim_no,
                    "claim_text": g.claim(claim_no) if g else t.claim_text,
                    "n_proposals": int((proposals["term_id"] == t.term_id).sum()),
                }
            )
    return pd.DataFrame(rows)


@dataclass
class CandidateResult:
    candidates: pd.DataFrame
    pair_votes: pd.DataFrame
    spec_reports: pd.DataFrame
    mismatch: pd.DataFrame
    coverage: pd.DataFrame
    failures: pd.DataFrame


def run(
    plan: pd.DataFrame,
    proposals: pd.DataFrame,
    outcomes: pd.DataFrame,
    store: sp.ResponseStore,
    judge_store: sp.ResponseStore,
    agents: list[dict[str, Any]],
    grant_path: Callable[[str], Path | None],
    config: dict[str, Any],
    n_judges: int = 3,
    majority: float = 0.5,
    workers: int = 8,
) -> CandidateResult:
    """Generate, merge, and check every planned term's candidates.

    `n_judges` judges partition each term's candidates and compare the
    court's ruling with them; a merge or a match needs a share of judges
    above `majority`.
    """
    passages_by_patent = {
        p: grant_passages(parse_grant(grant_path(p), p))
        for p in sorted(plan["patent_no"].dropna().unique())
    }
    props = {tid: g for tid, g in proposals.groupby("term_id")}
    empty_props = proposals.iloc[0:0]

    # Generation: one queue per (patent, agent), so later terms on a patent
    # read its passages from the cache.
    def queue(patent: str, agent: dict[str, Any]) -> tuple[list, list, list]:
        frames, reports, failed = [], [], []
        for t in plan[plan["patent_no"] == patent].itertuples():
            view = store.view("generate", agent["agent_id"])
            try:
                axes, report = gen.generate_axes(
                    view,
                    agent,
                    t.term_id,
                    t.claim_text,
                    t.term,
                    props.get(t.term_id, empty_props),
                    passages_by_patent[patent],
                )
                neutral = gen.generate_neutral(
                    view, agent, t.term_id, t.claim_text, t.term, passages_by_patent[patent]
                )
                frames += [axes, neutral]
                reports.append(report)
            except Exception as exc:  # one term's failure leaves the queue running
                label = f"generate|{agent['agent_id']}|{t.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return frames, reports, failed

    jobs = [
        (f"gen|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: queue(p, a))
        for patent in passages_by_patent
        for agent in agents
    ]
    results, failures = sp._run(jobs, workers)
    results = dict(sorted(results.items()))
    generated = [df for v in results.values() for df in v[0] if not df.empty]
    reports = [r for v in results.values() for r in v[1]]
    failures += [f for v in results.values() for f in v[2]]

    seeds = [gen.seeds(t.term_id, props.get(t.term_id, empty_props)) for t in plan.itertuples()]
    candidates = gen.drop_verbatim(pd.concat([*seeds, *generated], ignore_index=True))
    # The plain-meaning seed absorbs a generator's own plain-meaning answer,
    # so record which terms some agent judged plain meaning on its own.
    neutral_plain = {
        tid for df in generated for tid in df.loc[df["source"] == "plain_meaning", "term_id"]
    }

    # Deduplication: each judge partitions each term's candidates.
    by_term = {tid: g for tid, g in candidates.groupby("term_id", sort=True)}
    plan_by_term = plan.set_index("term_id")
    dedupe_jobs = []
    for term_id, group in by_term.items():
        if len(group) < 2:
            continue
        t = plan_by_term.loc[term_id]
        for j in range(1, n_judges + 1):

            def job(group=group, t=t, j=j):
                return dd.judge_groups(
                    judge_store.view("dedupe", f"judge-{j}"), j, t.claim_text, t.term, group
                )

            dedupe_jobs.append((f"dedupe|{term_id}|{j}", job))
    partitions, dedupe_failures = sp._run(dedupe_jobs, workers)
    failures += dedupe_failures
    votes, clustered = [], []
    for term_id, group in by_term.items():
        parts = [partitions[k] for k in sorted(partitions) if k.startswith(f"dedupe|{term_id}|")]
        v = dd.pair_votes(term_id, list(group["cand_id"]), parts)
        votes.append(v)
        clustered.append(dd.cluster(group, v, majority) if parts else _singletons(group))
    candidates = pd.concat(clustered, ignore_index=True)
    pair_votes = pd.concat(votes, ignore_index=True) if votes else pd.DataFrame()

    # Mismatch: spec counts against the parallel terms the agents named.
    reports_df = pd.DataFrame(reports)
    mismatch_rows = []
    ratio = config["mismatch"]["parallel_term_ratio"]
    for t in plan.dropna(subset=["patent_no"]).itertuples():
        passages = passages_by_patent[t.patent_no]
        spec = " ".join(passages.loc[passages["passage_id"].str.contains(":p"), "text"])
        mine = [r for r in reports if r["term_id"] == t.term_id]
        mismatch_rows.append(detect(t.term_id, t.term, spec, mine, ratio))
    mismatch = pd.DataFrame(mismatch_rows)

    # Coverage: judges compare each ruling with the cluster representatives.
    reps = candidates[candidates["representative"]]
    ruled = outcomes[outcomes["term_id"].isin(plan["term_id"])]
    ruled = ruled[ruled["ruling"].isin(COVERAGE_RULINGS)].drop_duplicates("term_id")
    cov_jobs = []
    for o in ruled.itertuples():
        t = plan_by_term.loc[o.term_id]
        group = reps[reps["term_id"] == o.term_id]
        ruling = cov.ruling_text(pd.Series(o._asdict()))
        for j in range(1, n_judges + 1):

            def job(group=group, t=t, j=j, ruling=ruling):
                return cov.judge_coverage(
                    judge_store.view("coverage", f"judge-{j}"),
                    j,
                    t.claim_text,
                    t.term,
                    ruling,
                    group,
                )

            cov_jobs.append((f"coverage|{o.term_id}|{j}", job))
    matches, cov_failures = sp._run(cov_jobs, workers)
    failures += cov_failures
    rows = []
    members = candidates.groupby("cluster_id")
    for o in ruled.itertuples():
        votes_o = [matches[k] for k in sorted(matches) if k.startswith(f"coverage|{o.term_id}|")]
        if not votes_o:
            continue
        row = cov.covered(o.term_id, votes_o, majority)
        sources, plain_seed_only = set(), bool(row["matched"])
        for cid in row["matched"]:
            group = members.get_group(cid)
            sources |= set(group["source"])
            sources |= {f"axis:{a}" for a in group["axis"].dropna()}
            if (group["cand_id"] != f"{o.term_id}:plain").any():
                plain_seed_only = False
        by_generator = "generated" in sources or (
            "plain_meaning" in sources and o.term_id in neutral_plain
        )
        rows.append(
            row
            | {
                "ruling": o.ruling,
                "adopted_from": o.adopted_from,
                "matched": ";".join(row["matched"]),
                "matched_sources": ";".join(sorted(sources)),
                "by_party": bool(sources & {"party_a", "party_b"}),
                "by_generator": by_generator,
                # Covered only by the plain-meaning seed, which no agent proposed.
                "plain_seed_only": plain_seed_only and o.term_id not in neutral_plain,
            }
        )
    return CandidateResult(
        candidates=candidates,
        pair_votes=pair_votes,
        spec_reports=reports_df,
        mismatch=mismatch,
        coverage=pd.DataFrame(rows),
        failures=pd.DataFrame(failures),
    )


def _singletons(group: pd.DataFrame) -> pd.DataFrame:
    return group.assign(
        cluster_id=group["cand_id"], cluster_min_share=float("nan"), representative=True
    )
