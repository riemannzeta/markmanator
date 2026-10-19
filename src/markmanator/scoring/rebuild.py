"""Rebuild step 3: score the parties' two proposals with the rebuilt core.

For each planned term the rebuild asks:

- features: one request lists the features on which the two proposals
  disagree (`scoring.features`);
- priors: each agent's ordinary-usage and dictionary-anchored prior over the
  two proposals and a standing "some other construction";
- Bayes factors: each agent scores the pair in both orders, marking each
  listed passage on every disputed feature; the orders are averaged;
- channel votes: the channel prompt names statements about the invention as
  a whole, which step 2 found agents filing as embodiments.

Prosecution-history excerpts (`scoring.prosecution`), when given, join each
patent's passages, so the agents read them beside the specification.

Patents longer than `long_patent_tokens` get every configured agent; others
get the first `agents_short`. Example passages with the same marks count
once in aggregation (`examples.parquet`). Responses are stored before any
table is built, as in Phase 2, so a run resumes and rebuilds offline.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.ingest.grant import grant_passages, parse_grant
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing
from markmanator.scoring.features import (
    elicit_features,
    elicit_marked_bayes_factors,
    elicit_plain_meaning,
    example_keys,
    is_plain,
    plain_text,
)
from markmanator.scoring.pilot import PRIOR_SOURCES, ResponseStore, _complete, _run
from markmanator.scoring.prior import elicit_prior, prior_schema
from markmanator.segment.channels import apply_votes, elicit_channels

log = logging.getLogger(__name__)

OTHER_TEXT = "Some other construction than those listed."
ORDERS = (False, True)  # flip: shown as A-B, then B-A
IPR_SECTION = "INTER PARTES REVIEW"


def other_id(term_id: str) -> str:
    return f"{term_id}:other"


def patent_tokens(passages: pd.DataFrame) -> int:
    """A rough token count of a patent's passages, three characters a token.

    The ratio is the one the plan's 40,000-token threshold was set with
    (30 of the pilot's 141 terms, from 12 of 50 patents).
    """
    return int(passages["text"].str.len().sum() / 3)


def agents_for(
    passages: pd.DataFrame, agents: list[dict[str, Any]], settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """Every agent for a long patent, the first `agents_short` otherwise."""
    if patent_tokens(passages) > settings["long_patent_tokens"]:
        return agents
    return agents[: settings["agents_short"]]


def patent_passages(
    plan: pd.DataFrame,
    grant_path: Callable[[str], Path | None],
    prosecution: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    """Each planned patent's grant passages, followed by its prosecution passages."""
    passages_by_patent = {
        p: grant_passages(parse_grant(grant_path(p), p)) for p in sorted(plan["patent_no"].unique())
    }
    if prosecution is not None and not prosecution.empty:
        for p, ps in passages_by_patent.items():
            extra = prosecution.loc[prosecution["patent_no"] == p, list(ps.columns)]
            passages_by_patent[p] = pd.concat([ps, extra], ignore_index=True)
    return passages_by_patent


def rosters(
    passages_by_patent: dict[str, pd.DataFrame],
    agents: list[dict[str, Any]],
    settings: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Each patent's agents (`agents_for`).

    A patent's length counts its file wrapper but not its IPR papers, so adding
    IPR passages leaves each patent's agents as they were.
    """
    return {
        p: agents_for(ps[~ps["section"].str.startswith(IPR_SECTION)], agents, settings)
        for p, ps in passages_by_patent.items()
    }


def request_count(
    plan: pd.DataFrame,
    agent_counts: dict[str, int],
) -> dict[str, int]:
    """Requests a full run makes (channel requests depend on the answers)."""
    per_term = plan["patent_no"].map(agent_counts)
    return {
        "features": len(plan),
        "bayes_factor": int(per_term.sum()) * len(ORDERS),
        "prior": int(per_term.sum()) * len(PRIOR_SOURCES),
        "channel (at most)": sum(agent_counts.values()),
    }


def plain_meanings(
    plan: pd.DataFrame,
    features: pd.DataFrame,
    store: ResponseStore,
    agent_id: str,
    config: dict[str, Any],
    workers: int,
) -> tuple[pd.DataFrame, dict[str, tuple[str, str]], list[dict[str, str]]]:
    """With `rebuild.plain_content`, give each plain-meaning proposal its content.

    Applies where exactly one proposal asks for plain meaning. "features"
    states the content as a court that adopts plain meaning in a dispute
    does (O2 Micro, Fed. Cir. 2008; Summit 6 v. Samsung, 2015): what the
    proposal says on each disputed feature, from the feature list, with no
    request. "claim" asks one agent what the claim alone means. Returns the
    plain-meaning table, each changed term's (text_a, text_b) for the Bayes
    factor requests, and the failures. Priors keep the parties' own words.
    """
    empty = pd.DataFrame(columns=["term_id", "meaning", "feature_marks", "model", "prompt_id"])
    mode = config["rebuild"].get("plain_content")
    if not mode:
        return empty, {}, []
    if mode == "features":
        return _plain_from_features(plan, features)
    jobs = []
    for t in plan.itertuples():
        a, b = is_plain(t.text_a), is_plain(t.text_b)
        if a == b or t.term_id not in set(features["term_id"]):
            continue
        other = t.text_b if a else t.text_a
        fs = features[features["term_id"] == t.term_id]

        def job(t=t, other=other, fs=fs):
            return elicit_plain_meaning(
                store.view("plain_meaning", agent_id), t.term_id, t.claim_text, t.term, other, fs
            )

        jobs.append((f"plain|{t.term_id}", job))
    results, failures = _run(jobs, workers)
    if not results:
        return empty, {}, failures
    plain = pd.concat(dict(sorted(results.items())).values(), ignore_index=True)
    meaning = plain.set_index("term_id")["meaning"]
    texts = {}
    for t in plan[plan["term_id"].isin(meaning.index)].itertuples():
        m = meaning[t.term_id]
        if is_plain(t.text_a):
            texts[t.term_id] = (plain_text(t.text_a, m), t.text_b)
        else:
            texts[t.term_id] = (t.text_a, plain_text(t.text_b, m))
    return plain, texts, failures


def _plain_from_features(
    plan: pd.DataFrame, features: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, tuple[str, str]], list[dict[str, str]]]:
    rows, texts = [], {}
    for t in plan.itertuples():
        a, b = is_plain(t.text_a), is_plain(t.text_b)
        fs = features[features["term_id"] == t.term_id]
        if a == b or fs.empty:
            continue
        says = fs["a_says"] if a else fs["b_says"]
        meaning = "on the disputed features, " + "; ".join(
            f"{f}: {s}" for f, s in zip(fs["feature"], says, strict=True)
        )
        rows.append(
            {
                "term_id": t.term_id,
                "meaning": meaning,
                "feature_marks": "",
                "model": "",
                "prompt_id": "features",
            }
        )
        if a:
            texts[t.term_id] = (plain_text(t.text_a, meaning), t.text_b)
        else:
            texts[t.term_id] = (t.text_a, plain_text(t.text_b, meaning))
    plain = pd.DataFrame(
        rows, columns=["term_id", "meaning", "feature_marks", "model", "prompt_id"]
    )
    return plain, texts, []


def prior_jobs(
    plan: pd.DataFrame,
    roster: dict[str, list[dict[str, Any]]],
    store: ResponseStore,
    floor: float,
    reverse: bool = False,
) -> list[tuple[str, Callable[[], pd.DataFrame]]]:
    """Each rostered agent's two priors over the proposals and "some other construction"."""
    jobs = []
    for t in plan.itertuples():
        cands = pd.DataFrame(
            {
                "cand_id": [t.cand_a, t.cand_b, other_id(t.term_id)],
                "text": [t.text_a, t.text_b, OTHER_TEXT],
            }
        )
        for agent in roster[t.patent_no]:
            for source in PRIOR_SOURCES:

                def job(t=t, cands=cands, agent=agent, source=source):
                    return elicit_prior(
                        store.view(f"prior_{source}", agent["agent_id"]),
                        agent,
                        t.term_id,
                        t.claim_text,
                        t.term,
                        cands,
                        source=source,
                        floor=floor,
                        reverse=reverse,
                    )

                jobs.append((f"prior|{source}|{agent['agent_id']}|{t.term_id}", job))
    return jobs


def reversed_priors(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    config: dict[str, Any],
    grant_path: Callable[[str], Path | None],
    workers: int = 8,
    prior_floor: float = 1e-4,
    prosecution: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Step 4: the rebuild's priors asked again with each agent's candidates reversed.

    The same agents as the rebuild ask (pass the same `prosecution`), so each
    reversed prior pairs with one the rebuild stored. Returns the priors and
    the failures.
    """
    roster = rosters(patent_passages(plan, grant_path, prosecution), agents, config["rebuild"])
    results, failures = _run(prior_jobs(plan, roster, store, prior_floor, reverse=True), workers)
    priors = dict(sorted(results.items())).values()
    return (
        pd.concat(priors, ignore_index=True) if results else pd.DataFrame(),
        pd.DataFrame(failures),
    )


def stated_priors(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    config: dict[str, Any],
    workers: int = 8,
    prior_floor: float = 1e-4,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """D2's forecast (a): the first `agents_short` agents' two priors on every term.

    Unlike the rebuild, a long patent gets no extra agents: the prior reads the
    claim alone. Returns the priors and the failures.
    """
    chosen = agents[: config["rebuild"]["agents_short"]]
    roster = {p: chosen for p in plan["patent_no"].unique()}
    results, failures = _run(prior_jobs(plan, roster, store, prior_floor), workers)
    priors = dict(sorted(results.items())).values()
    return (
        pd.concat(priors, ignore_index=True) if results else pd.DataFrame(),
        pd.DataFrame(failures),
    )


def elicit_holistic(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term: Any,
    passages: pd.DataFrame,
    floor: float = 1e-4,
) -> pd.DataFrame:
    """One agent's forecast of which option the court adopts, after reading every passage.

    The options are the two proposals and "some other construction", listed in
    the agent's seeded order; the passages are the ones every Bayes factor
    request shows. Probabilities below `floor` are raised to it, as for priors.
    """
    template, prompt_id = prompts.load("holistic")
    cands = [
        (term.cand_a, term.text_a),
        (term.cand_b, term.text_b),
        (other_id(term.term_id), OTHER_TEXT),
    ]
    random.Random(agent["order_seed"]).shuffle(cands)
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        passages=listing,
        term_text=term.term,
        claim_text=term.claim_text,
        candidates="\n".join(f"- [{cid}] {text}" for cid, text in cands),
    )
    ids = sorted(cid for cid, _ in cands)
    result = elicitor.ask(prompt, prior_schema(ids))
    probs = {a["cand_id"]: float(a["probability"]) for a in result.data["assessments"]}
    missing = set(ids) - set(probs)
    if missing:
        raise ValueError(f"agent {agent['agent_id']} gave no probability for {sorted(missing)}")
    raised = {cid: max(probs[cid], floor) for cid in ids}
    total = sum(raised.values())
    return pd.DataFrame(
        {
            "term_id": term.term_id,
            "cand_id": ids,
            "agent_id": agent["agent_id"],
            "log_p": [math.log(raised[cid] / total) for cid in ids],
            "model": result.model,
            "prompt_id": prompt_id,
        }
    )


def holistic(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    config: dict[str, Any],
    grant_path: Callable[[str], Path | None],
    workers: int = 8,
    prior_floor: float = 1e-4,
    prosecution: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The holistic forecast: the first `agents_short` agents read the whole patent.

    It tests whether reading the patent as a whole predicts the court where
    the sum of passage Bayes factors did not. Each agent's terms on a patent
    are asked in order, so the passages stay cached. Returns the forecasts
    and the failures.
    """
    passages_by_patent = patent_passages(plan, grant_path, prosecution)
    chosen = agents[: config["rebuild"]["agents_short"]]

    def queue(patent: str, agent: dict[str, Any]) -> tuple[list, list]:
        out, failed = [], []
        for t in plan[plan["patent_no"] == patent].itertuples():
            try:
                view = store.view("holistic", agent["agent_id"])
                out.append(elicit_holistic(view, agent, t, passages_by_patent[patent], prior_floor))
            except Exception as exc:  # one request's failure leaves the queue running
                label = f"holistic|{agent['agent_id']}|{t.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return out, failed

    jobs = [
        (f"holistic|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: queue(p, a))
        for patent in passages_by_patent
        for agent in chosen
    ]
    results, failures = _run(jobs, workers)
    results = dict(sorted(results.items()))
    rows = [df for v in results.values() for df in v[0]]
    failures += [f for v in results.values() for f in v[1]]
    return (
        pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(),
        pd.DataFrame(failures),
    )


@dataclass
class RebuildResult:
    candidates: pd.DataFrame
    passages: pd.DataFrame
    measurements: pd.DataFrame
    priors: pd.DataFrame
    channel_votes: pd.DataFrame
    features: pd.DataFrame
    marks: pd.DataFrame
    examples: pd.DataFrame
    failures: pd.DataFrame
    plain: pd.DataFrame | None = None


def score(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    config: dict[str, Any],
    grant_path: Callable[[str], Path | None],
    workers: int = 8,
    prior_floor: float = 1e-4,
    prosecution: pd.DataFrame | None = None,
) -> RebuildResult:
    """Score the plan. `prosecution` holds file-wrapper passages to add to each patent's."""
    channels = config["channels"]
    passages_by_patent = patent_passages(plan, grant_path, prosecution)
    roster = rosters(passages_by_patent, agents, config["rebuild"])
    feature_agent = agents[0]["agent_id"]

    # Features first: every Bayes factor request for a term shows them.
    feature_jobs = [
        (
            f"features|{t.term_id}",
            lambda t=t: elicit_features(
                store.view("features", feature_agent),
                t.term_id,
                t.claim_text,
                t.term,
                (t.cand_a, t.text_a),
                (t.cand_b, t.text_b),
            ),
        )
        for t in plan.itertuples()
    ]
    feature_results, failures = _run(feature_jobs, workers)
    features = (
        pd.concat(dict(sorted(feature_results.items())).values(), ignore_index=True)
        if feature_results
        else pd.DataFrame(columns=["term_id", "feature_id"])
    )

    plain, texts, plain_failures = plain_meanings(
        plan, features, store, feature_agent, config, workers
    )
    failures += plain_failures
    bf_template = config["rebuild"].get("bayes_factor_template", "bayes_factor_marks")

    jobs = prior_jobs(plan, roster, store, prior_floor)

    # Bayes factors: one queue per (patent, agent), in order, so every request
    # after the first reads the patent's passages from the cache.
    def bf_queue(patent: str, agent: dict[str, Any]) -> tuple[list, list, list]:
        out, marks, failed = [], [], []
        for t in plan[plan["patent_no"] == patent].itertuples():
            if t.term_id not in set(features["term_id"]):
                continue  # its feature request failed and is reported
            fs = features[features["term_id"] == t.term_id]
            text_a, text_b = texts.get(t.term_id, (t.text_a, t.text_b))
            for flip in ORDERS:
                try:
                    m, k = elicit_marked_bayes_factors(
                        store.view("bayes_factor", agent["agent_id"]),
                        agent,
                        t.term_id,
                        t.claim_text,
                        t.term,
                        (t.cand_a, text_a),
                        (t.cand_b, text_b),
                        passages_by_patent[patent],
                        fs,
                        flip,
                        template_name=bf_template,
                    )
                    out.append(m)
                    marks.append(k)
                except Exception as exc:  # one request's failure leaves the queue running
                    label = f"bf|{agent['agent_id']}|{t.term_id}|{'ba' if flip else 'ab'}"
                    failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                    log.warning("%s failed: %s", label, exc)
        return out, marks, failed

    bf_jobs = [
        (f"bf|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: bf_queue(p, a))
        for patent in passages_by_patent
        for agent in roster[patent]
    ]
    results, run_failures = _run([*bf_jobs, *jobs], workers)
    failures += run_failures
    results = dict(sorted(results.items()))

    bf = [v for k, v in results.items() if k.startswith("bf|")]
    raw = [df for v in bf for df in v[0]]
    marks = pd.concat([df for v in bf for df in v[1]], ignore_index=True) if bf else pd.DataFrame()
    failures += [f for v in bf for f in v[2]]
    measurements = _complete(pd.concat(raw, ignore_index=True)) if raw else pd.DataFrame()
    priors = [v for k, v in results.items() if k.startswith("prior|")]

    used = set(measurements["passage_id"]) if not measurements.empty else set()
    vote_jobs = []
    for patent, passages in passages_by_patent.items():
        subset = passages[passages["passage_id"].isin(used)]
        if subset.empty:
            continue
        for agent in roster[patent]:

            def job(subset=subset, agent=agent):
                return elicit_channels(
                    store.view("channel", agent["agent_id"]),
                    agent,
                    subset,
                    channels,
                    template="channel_v2",
                )

            vote_jobs.append((f"channel|{agent['agent_id']}|{patent}", job))
    vote_results, vote_failures = _run(vote_jobs, workers)
    votes = (
        pd.concat(dict(sorted(vote_results.items())).values(), ignore_index=True)
        if vote_results
        else pd.DataFrame(columns=["passage_id", "agent_id", "channel"])
    )

    passages = pd.concat(passages_by_patent.values(), ignore_index=True)
    tagged = passages[passages["passage_id"].isin(votes["passage_id"])]
    if not tagged.empty:
        tagged = apply_votes(tagged, votes, config)
    if not measurements.empty:
        measurements = measurements[measurements["passage_id"].isin(tagged["passage_id"])]
        marks = marks.merge(measurements[["term_id", "passage_id"]].drop_duplicates())

    sides = [
        (plan["cand_a"], plan["text_a"], "party_a"),
        (plan["cand_b"], plan["text_b"], "party_b"),
        (plan["term_id"].map(other_id), OTHER_TEXT, "other"),
    ]
    candidates = pd.concat(
        [
            pd.DataFrame({"cand_id": c, "term_id": plan["term_id"], "text": x, "source": s})
            for c, x, s in sides
        ],
        ignore_index=True,
    ).assign(axis=None, cluster_id=lambda d: d["cand_id"])
    return RebuildResult(
        candidates=candidates,
        passages=tagged,
        measurements=measurements,
        priors=pd.concat(priors, ignore_index=True) if priors else pd.DataFrame(),
        channel_votes=votes,
        features=features,
        marks=marks,
        examples=example_keys(marks, features),
        failures=pd.DataFrame(failures + vote_failures),
        plain=plain,
    )
