"""Stage 3c: score the expanded candidate sets in rounds until they settle.

Round 0 holds the seeds: the parties' proposals and plain meaning. Round r
adds the r-th generating agent's candidates, merges equivalents, and scores
the set. The stopping rule (plan, "Candidate generation") compares each
round's posterior with the last: when no candidate already listed moves by
more than the tolerance, the term's set has settled. A term still moving
after the last round is flagged incomplete.

Scoring follows Phase 2. Agents measure log Bayes factors for pairs, and
the per-candidate scores come from the least-squares fit
(`aggregate.potentials`). A set of n candidates needs only a connected
comparison graph, so the runner measures every pair among the seeds and each
generated candidate against two hubs, the parties' proposals. Each generated
candidate then closes a triangle with the hubs, which the loop-coherence
diagnostic checks.

Priors are elicited afresh over each round's set: an agent judging ordinary
meaning should see every candidate it is asked to weigh.

The probability a round's new candidates absorb estimates how much
probability unlisted constructions would take (`residual mass`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from markmanator.aggregate.posterior import build_evidence
from markmanator.aggregate.regimes import Regime
from markmanator.candidates import dedupe as dd
from markmanator.candidates import pilot as cp
from markmanator.config import Config
from markmanator.scoring import pilot as sp
from markmanator.scoring.bayes_factor import elicit_bayes_factors
from markmanator.scoring.prior import elicit_prior
from markmanator.segment.channels import apply_votes, elicit_channels

log = logging.getLogger(__name__)


@dataclass
class Scorer:
    """The scoring ensemble and what earlier phases already measured."""

    store: sp.ResponseStore
    agents: list[dict[str, Any]]
    config: Config
    regime: str = "phillips"
    prior_floor: float = 1e-4
    channel_votes: pd.DataFrame = field(
        default_factory=lambda: pd.DataFrame(columns=["passage_id", "agent_id", "channel"])
    )


@dataclass
class RoundsResult:
    candidates: pd.DataFrame  # every candidate, with its final cluster and first round
    scored: pd.DataFrame  # the final representatives, in the candidates table's schema
    pair_votes: pd.DataFrame
    measurements: pd.DataFrame
    priors: pd.DataFrame  # the final round's priors
    round_priors: pd.DataFrame  # every round's priors, with a `round` column
    passages: pd.DataFrame
    channel_votes: pd.DataFrame
    rounds: pd.DataFrame  # per term and round: set size, shift, absorbed mass
    round_posteriors: pd.DataFrame
    spec_reports: pd.DataFrame
    mismatch: pd.DataFrame
    coverage: pd.DataFrame
    failures: pd.DataFrame


def star_pairs(reps: pd.DataFrame) -> list[tuple[str, str]]:
    """Pairs to measure: every pair of seeds, and each other candidate against two hubs.

    `reps` holds one term's representatives with `source` and `round`. The
    hubs are the first two seeds by source rank (the parties' proposals,
    then plain meaning).
    """
    rank = reps["source"].map(lambda s: dd.SOURCE_RANK.get(s, 9))
    ordered = reps.assign(_rank=rank).sort_values(["_rank", "cand_id"], kind="stable")
    seeds = ordered[ordered["round"] == 0]["cand_id"].tolist()
    others = ordered[ordered["round"] > 0]["cand_id"].tolist()
    if not seeds:  # every seed merged into a generated cluster: the first one leads
        seeds, others = others[:1], others[1:]
    hubs = seeds[:2]
    return list(combinations(seeds, 2)) + [(h, x) for x in others for h in hubs]


def round_of(members: pd.DataFrame, agents: list[str]) -> pd.Series:
    """Each cluster's first round: 0 for a seed, else its earliest generator's round."""
    order = {a: i + 1 for i, a in enumerate(agents)}
    r = members["agent_id"].map(order).fillna(0).astype(int)
    return r.groupby(members["cluster_id"]).min()


def posterior(
    term_id: str,
    reps: list[str],
    priors: pd.DataFrame,
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    config: Config,
    regime: Regime,
) -> pd.Series:
    """Probabilities over `reps` at the regime's default λ."""
    m = measurements[
        (measurements["term_id"] == term_id)
        & measurements["cand_a"].isin(reps)
        & measurements["cand_b"].isin(reps)
    ]
    m = sp._complete(m) if not m.empty else m
    m = m[m["passage_id"].isin(passages["passage_id"])]
    evidence = build_evidence(
        term_id,
        sorted(reps),
        priors,
        m,
        passages,
        config.channels,
        prior_source=regime.prior_source,
        prior_fallback=regime.prior_fallback,
    )
    return np.exp(evidence.log_posterior(regime.default))


def run(
    plan: pd.DataFrame,
    proposals: pd.DataFrame,
    outcomes: pd.DataFrame,
    gen_store: sp.ResponseStore,
    judge_store: sp.ResponseStore,
    generators: list[dict[str, Any]],
    scorer: Scorer,
    grant_path: Callable[[str], Path | None],
    n_judges: int = 3,
    majority: float = 0.5,
    tolerance: float = 0.02,
    workers: int = 8,
) -> RoundsResult:
    """Grow, merge, and score each term's candidate set until it settles.

    Only terms with grant text are scored. Round r uses `generators[r - 1]`,
    so the number of generators caps the rounds.
    """
    config = scorer.config
    regime = Regime.from_config(config, scorer.regime)
    plan = plan.dropna(subset=["patent_no"]).reset_index(drop=True)
    passages_by_patent = cp.passages_for(plan, grant_path)
    all_passages = pd.concat(passages_by_patent.values(), ignore_index=True)
    plan_by_term = plan.set_index("term_id")
    gen_ids = [a["agent_id"] for a in generators]

    failures: list[dict] = []
    frames: dict[str, list[pd.DataFrame]] = {}
    reports: list[dict] = []
    measured: dict[tuple[str, str, str], pd.DataFrame] = {}  # (term, a, b) -> rows
    votes = scorer.channel_votes.copy()
    round_rows, post_rows, prior_frames = [], [], []
    state: dict[str, dict[str, Any]] = {}  # per term: clustered set, votes, last posterior
    active = list(plan["term_id"])

    for r in range(len(generators) + 1):
        if not active:
            break
        sub = plan[plan["term_id"].isin(active)]
        if r > 0:
            new, new_reports, gen_failures = cp.generate(
                sub, [generators[r - 1]], gen_store, passages_by_patent, proposals, workers
            )
            frames[gen_ids[r - 1]] = frames.get(gen_ids[r - 1], []) + new[gen_ids[r - 1]]
            reports += new_reports
            failures += gen_failures
        generated = [
            df[df["term_id"].isin(active)] for a in gen_ids[:r] for df in frames.get(a, [])
        ]
        cands = cp.candidate_set(sub, proposals, [g for g in generated if not g.empty])
        merged, pair_votes, merge_failures = cp.merge(
            sub, cands, judge_store, n_judges, majority, workers
        )
        failures += merge_failures
        first = round_of(merged, gen_ids)
        merged["round"] = merged["cluster_id"].map(first)

        # Bayes factors for pairs not yet measured, one queue per (patent, agent).
        needed: dict[str, list[tuple[str, str]]] = {}
        reps_by_term = {}
        for term_id, group in merged[merged["representative"]].groupby("term_id"):
            reps_by_term[term_id] = group
            needed[term_id] = [
                (a, b) for a, b in star_pairs(group) if (term_id, a, b) not in measured
            ]
        texts = merged.set_index("cand_id")["text"]

        def queue(
            patent: str, agent: dict[str, Any], sub=sub, needed=needed, texts=texts
        ) -> tuple[list, list]:
            out, failed = [], []
            for t in sub[sub["patent_no"] == patent].itertuples():
                for a, b in needed.get(t.term_id, []):
                    try:
                        df = elicit_bayes_factors(
                            scorer.store.view("bayes_factor", agent["agent_id"]),
                            agent,
                            t.term_id,
                            t.claim_text,
                            t.term,
                            (a, texts[a]),
                            (b, texts[b]),
                            passages_by_patent[patent],
                        )
                        out.append(((t.term_id, a, b), df))
                    except Exception as exc:  # recorded; the queue carries on
                        label = f"bf|{agent['agent_id']}|{t.term_id}|{a}|{b}"
                        failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                        log.warning("%s failed: %s", label, exc)
            return out, failed

        jobs = [
            (f"bf|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: queue(p, a))
            for patent in sorted(sub["patent_no"].unique())
            for agent in scorer.agents
        ]
        results, bf_failures = sp._run(jobs, workers)
        failures += bf_failures
        fresh: dict[tuple[str, str, str], list[pd.DataFrame]] = {}
        for label in sorted(results):
            out, failed = results[label]
            failures += failed
            for key, df in out:
                fresh.setdefault(key, []).append(df)
        for key, dfs in fresh.items():
            # A pair counts as measured once every agent has scored it.
            if len(dfs) == len(scorer.agents):
                measured[key] = pd.concat(dfs, ignore_index=True)

        # Channels for passages some agent found discriminating, not yet tagged.
        all_m = pd.concat(measured.values(), ignore_index=True) if measured else pd.DataFrame()
        used = set(all_m.loc[all_m["log_bf"] != 0, "passage_id"]) if not all_m.empty else set()
        untagged = used - set(votes["passage_id"])
        vote_jobs = []
        for patent, passages in passages_by_patent.items():
            subset = passages[passages["passage_id"].isin(untagged)]
            if subset.empty:
                continue
            for agent in scorer.agents:

                def vjob(subset=subset, agent=agent):
                    return elicit_channels(
                        scorer.store.view("channel", agent["agent_id"]),
                        agent,
                        subset,
                        config["channels"],
                    )

                vote_jobs.append((f"channel|{agent['agent_id']}|{patent}", vjob))
        vote_results, vote_failures = sp._run(vote_jobs, workers)
        failures += vote_failures
        if vote_results:
            votes = pd.concat(
                [votes, *dict(sorted(vote_results.items())).values()], ignore_index=True
            )
        tagged = all_passages[all_passages["passage_id"].isin(votes["passage_id"])]
        tagged = apply_votes(tagged, votes, config) if not tagged.empty else tagged

        # Priors over this round's set.
        prior_jobs = []
        for term_id, group in reps_by_term.items():
            t = plan_by_term.loc[term_id]
            listing = group[["cand_id", "text"]].sort_values("cand_id")
            for agent in scorer.agents:
                for source in sp.PRIOR_SOURCES:

                    def pjob(t=t, listing=listing, agent=agent, source=source, tid=term_id):
                        return elicit_prior(
                            scorer.store.view(f"prior_{source}", agent["agent_id"]),
                            agent,
                            tid,
                            t.claim_text,
                            t.term,
                            listing,
                            source=source,
                            floor=scorer.prior_floor,
                        )

                    prior_jobs.append((f"prior|{source}|{agent['agent_id']}|{term_id}", pjob))
        prior_results, prior_failures = sp._run(prior_jobs, workers)
        failures += prior_failures
        priors_r = (
            pd.concat(dict(sorted(prior_results.items())).values(), ignore_index=True)
            if prior_results
            else pd.DataFrame()
        )
        if not priors_r.empty:
            prior_frames.append(priors_r.assign(round=r))

        # Posteriors, and the stopping rule.
        still = []
        for term_id, group in reps_by_term.items():
            reps = list(group["cand_id"])
            prev = state.get(term_id, {}).get("posterior")
            row = {"term_id": term_id, "round": r, "candidates": len(reps)}
            try:
                p = posterior(term_id, reps, priors_r, all_m, tagged, config, regime)
            except Exception as exc:  # incomplete measurements or priors
                failures.append(
                    {"job": f"posterior|{term_id}|{r}", "error": f"{type(exc).__name__}: {exc}"}
                )
                log.warning("posterior %s round %d failed: %s", term_id, r, exc)
                continue
            post_rows += [
                {"term_id": term_id, "round": r, "cand_id": c, "probability": float(v)}
                for c, v in p.items()
            ]
            new = [c for c in reps if prev is None or c not in prev.index]
            row["new"] = len(new) if prev is not None else len(reps)
            row["absorbed"] = float(p[new].sum()) if prev is not None else float("nan")
            if prev is not None:
                common = [c for c in reps if c in prev.index]
                row["max_shift"] = float((p[common] - prev[common]).abs().max()) if common else 0.0
                row["settled"] = row["max_shift"] <= tolerance
            else:
                row["max_shift"], row["settled"] = float("nan"), False
            if r > 0 and not row["settled"]:
                still.append(term_id)
            elif r == 0:
                still.append(term_id)
            state[term_id] = {"posterior": p, "merged": merged[merged["term_id"] == term_id]}
            state[term_id]["pair_votes"] = (
                pair_votes[pair_votes["term_id"] == term_id] if not pair_votes.empty else None
            )
            round_rows.append(row)
        active = still

    rounds = pd.DataFrame(round_rows)
    if not rounds.empty:
        last = rounds.groupby("term_id")["round"].transform("max")
        rounds["final"] = rounds["round"] == last
        rounds["incomplete"] = rounds["final"] & ~rounds["settled"].astype(bool)

    candidates = pd.concat([s["merged"] for s in state.values()], ignore_index=True)
    pv = [s["pair_votes"] for s in state.values() if s.get("pair_votes") is not None]
    reps = candidates[candidates["representative"]]
    keep = set(zip(reps["term_id"], reps["cand_id"], strict=True))
    measurements = (
        pd.concat(
            [df for (tid, a, b), df in measured.items() if (tid, a) in keep and (tid, b) in keep],
            ignore_index=True,
        )
        if measured
        else pd.DataFrame()
    )
    measurements = sp._complete(measurements) if not measurements.empty else measurements
    round_priors = pd.concat(prior_frames, ignore_index=True) if prior_frames else pd.DataFrame()
    final_round = rounds[rounds["final"]].set_index("term_id")["round"] if not rounds.empty else {}
    priors = (
        round_priors[round_priors["round"] == round_priors["term_id"].map(final_round)].drop(
            columns="round"
        )
        if not round_priors.empty
        else round_priors
    )
    tagged = all_passages[all_passages["passage_id"].isin(votes["passage_id"])]
    tagged = apply_votes(tagged, votes, config) if not tagged.empty else tagged
    if not measurements.empty:
        measurements = measurements[measurements["passage_id"].isin(tagged["passage_id"])]
    scored = reps.assign(cluster_id=reps["cand_id"])[
        ["cand_id", "term_id", "text", "source", "axis", "cluster_id", "round"]
    ]

    generated = [df for a in gen_ids for df in frames.get(a, [])]
    mismatch = cp.mismatch_table(
        plan, passages_by_patent, reports, config["mismatch"]["parallel_term_ratio"]
    )
    coverage, cov_failures = cp.check_coverage(
        plan,
        candidates,
        outcomes,
        judge_store,
        n_judges,
        majority,
        cp.neutral_plain_terms(generated),
        workers,
    )
    return RoundsResult(
        candidates=candidates,
        scored=scored,
        pair_votes=pd.concat(pv, ignore_index=True) if pv else pd.DataFrame(),
        measurements=measurements,
        priors=priors,
        round_priors=round_priors,
        passages=tagged,
        channel_votes=votes,
        rounds=rounds,
        round_posteriors=pd.DataFrame(post_rows),
        spec_reports=pd.DataFrame(reports),
        mismatch=mismatch,
        coverage=coverage,
        failures=pd.DataFrame(failures + cov_failures),
    )
