"""Phase 2: score the pilot's party proposals.

For every disputed term in a case's final joint statement that has two
distinct party proposals, the pilot scores:

- priors: each agent's ordinary-usage and dictionary-anchored prior over the
  two proposals, from the claim alone;
- measurements: each agent's log Bayes factor, plaintiff's proposal against
  defendant's, for every passage of the patent the term comes from;
- channel votes: each agent's channel for every passage some agent found
  discriminating.

A Bayes factor request lists only the passages an agent finds discriminating.
For each term, the measurements table holds every agent's value (zero where
the agent listed nothing) for each passage that at least one agent listed;
passages no agent listed contribute log B = 0 under every λ and are left out.

Every model response is stored on disk under a hash of its request before any
table is built, so an interrupted run resumes without paying twice, and every
table rebuilds from the stored responses without a model.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from markmanator.ingest.grant import Grant, grant_passages, parse_grant
from markmanator.scoring.backends import Elicited, Elicitor
from markmanator.scoring.bayes_factor import elicit_bayes_factors
from markmanator.scoring.prior import elicit_prior
from markmanator.segment.channels import apply_votes, elicit_channels

log = logging.getLogger(__name__)

PRIOR_SOURCES = ["ordinary", "dictionary"]
_INDEFINITE_ONLY = re.compile(r"^\W*(this term is |the term is )?indefinite\b[^.;]{0,80}\W*$", re.I)


# ---------------------------------------------------------------------------
# Response store


@dataclass
class ResponseStore:
    """Serve repeated requests from disk; record every new response with its usage.

    The key hashes the agent, model, effort, prompt, and schema, so changing
    any of them asks again. The agent is part of the key because two agents
    can send the same prompt (a two-candidate prior has only two orders), and
    each must keep its own sample. `offline` refuses any request not stored.
    """

    elicitor: Elicitor | None
    root: Path
    model: str = ""  # requested model and effort; default to the elicitor's
    effort: str = ""
    offline: bool = False
    asked: int = 0
    served: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self.model = self.model or getattr(self.elicitor, "model", "")
        self.effort = self.effort or getattr(self.elicitor, "effort", "")

    def key(self, agent_id: str, prompt: str, schema: dict[str, Any]) -> str:
        ident = [agent_id, self.model, self.effort, prompt, schema]
        return hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:24]

    def view(self, task: str, agent_id: str) -> TaskView:
        return TaskView(self, task, agent_id)

    def ask(self, task: str, agent_id: str, prompt: str, schema: dict[str, Any]) -> Elicited:
        path = self.root / task / f"{self.key(agent_id, prompt, schema)}.json"
        if path.exists():
            record = json.loads(path.read_text())
            with self._lock:
                self.served += 1
            return Elicited(
                data=record["data"],
                model=record["model"],
                usage=record.get("usage"),
                backend=record.get("backend", "api"),
            )
        if self.offline or self.elicitor is None:
            raise MissingResponse(f"{task}: no stored response for request {path.stem}")
        result = self.elicitor.ask(prompt, schema)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
        record = {"data": result.data, "model": result.model, "usage": result.usage}
        if result.backend != "api":  # records written before backends had names are API ones
            record["backend"] = result.backend
        tmp.write_text(json.dumps(record))
        tmp.replace(path)
        with self._lock:
            self.asked += 1
        return result


class MissingResponse(RuntimeError):
    """An offline run met a request with no stored response."""


@dataclass
class TaskView:
    store: ResponseStore
    task: str
    agent_id: str

    @property
    def model(self) -> str:
        return self.store.model

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited:
        return self.store.ask(self.task, self.agent_id, prompt, schema)


def usage_summary(root: Path) -> pd.DataFrame:
    """Token counts of every stored response, per task."""
    rows = []
    for path in root.glob("*/*.json"):
        usage = json.loads(path.read_text()).get("usage") or {}
        rows.append({"task": path.parent.name} | usage)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).groupby("task").agg(["count", "sum"]).iloc[:, 1::2].fillna(0)


# ---------------------------------------------------------------------------
# Choosing what to score


def _digits(text: str) -> list[str]:
    return [re.sub(r"\D", "", m) for m in re.findall(r"\d[\d,]*\d|\d", text or "")]


def resolve_patent(patents_field: str, known: list[str]) -> str | None:
    """The asserted patent a term comes from, as a full number.

    Full numbers ("7,519,814") match directly; short forms ("'814 patent")
    match the last three digits of the case's known patents, if exactly one.
    """
    for token in _digits(patents_field):
        if len(token) >= 7 and token in known:
            return token
        if len(token) >= 7:
            return token
        hits = [n for n in known if n.endswith(token)] if len(token) == 3 else []
        if len(hits) == 1:
            return hits[0]
    return None


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"\[[^\]]*\]", " ", (text or "").lower()))


def choose_claim(grant: Grant, claims_field: str, term: str) -> int:
    """The claim to show with the term: the first listed claim that uses its words."""
    listed = [int(d) for d in _digits(claims_field) if d and int(d) <= len(grant.claims)]
    words = [w for w in _words(term) if len(w) > 2][:6]

    def uses(n: int) -> bool:
        text = grant.claim(n).lower()
        return bool(text) and all(w in text for w in words)

    for n in [*listed, *(n for n, _ in grant.claims)]:
        if uses(n):
            return n
    return listed[0] if listed else (grant.claims[0][0] if grant.claims else 1)


def known_patents(case: pd.Series, terms: pd.DataFrame, extra: Iterable[str] = ()) -> list[str]:
    """Full patent numbers a case's short forms can refer to.

    The finder's asserted and other patents come first, then any full number
    the statement or order spells out (an order often gives "6,049,706" where
    the chart says "'706 patent").
    """
    nums = [n for n in f"{case['patent_no']};{case.get('other_patents') or ''}".split(";") if n]
    for field_ in [*terms["patents"].fillna(""), *extra]:
        nums += [d for d in _digits(field_) if len(d) >= 7]
    return list(dict.fromkeys(nums))


def _claims_use(grant: Grant, term: str) -> bool:
    words = [w for w in _words(term) if len(w) > 2][:6]
    return bool(words) and any(all(w in text.lower() for w in words) for _, text in grant.claims)


def plan_terms(
    terms: pd.DataFrame,
    candidates: pd.DataFrame,
    cases: pd.DataFrame,
    grant_path: Callable[[str], Path | None],
    case_patents: dict[str, list[str]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Terms to score, and the terms passed over with the reason.

    A term is scored when it is disputed in its case's final statement and
    both sides propose a construction that differs from the other's. A
    proposal of indefiniteness alone states no meaning to score, so the term
    waits for Phase 4's generated candidates. When the statement names no
    patent the pipeline can identify, the term goes to the one patent among the
    case's whose claims use its words, if exactly one does.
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
    cands = candidates[candidates["proposal_source"] == "statement"]
    plan, skipped = [], []
    for case_id, group in final.groupby("case_id", sort=True):
        case = cases.set_index("case_id").loc[case_id]
        known = known_patents(
            case, terms[terms["case_id"] == case_id], (case_patents or {}).get(case_id, [])
        )
        for t in group.itertuples():
            mine = cands[cands["term_id"] == t.term_id].set_index("source")
            row = {"term_id": t.term_id, "case_id": case_id, "term": t.claim_text}
            if not {"party_a", "party_b"} <= set(mine.index):
                skipped.append(row | {"reason": "a side has no proposal in the statement"})
                continue
            a, b = mine.loc["party_a"], mine.loc["party_b"]
            if any(_INDEFINITE_ONLY.match(x.text or "") for x in (a, b)):
                skipped.append(row | {"reason": "a side proposes only indefiniteness"})
                continue
            if _norm(a.text) == _norm(b.text):
                skipped.append(row | {"reason": "the proposals are the same"})
                continue
            patent = resolve_patent(t.patents, known) or (known[0] if len(known) == 1 else None)
            if patent is None:
                users = [n for n in known if grant(n) and _claims_use(grant(n), t.claim_text)]
                patent = users[0] if len(users) == 1 else None
            if patent is None:
                skipped.append(row | {"reason": f"patent not identified ({t.patents!r})"})
                continue
            g = grant(patent)
            if g is None:
                skipped.append(row | {"reason": f"no grant text for {patent}"})
                continue
            claim_no = choose_claim(g, t.claims or "", t.claim_text)
            plan.append(
                row
                | {
                    "patent_no": patent,
                    "claim_no": claim_no,
                    "claim_text": g.claim(claim_no),
                    "cand_a": a.cand_id,
                    "text_a": a.text,
                    "cand_b": b.cand_id,
                    "text_b": b.text,
                }
            )
    return pd.DataFrame(plan), pd.DataFrame(skipped)


# ---------------------------------------------------------------------------
# Running the requests


@dataclass
class ScoreResult:
    candidates: pd.DataFrame
    passages: pd.DataFrame
    measurements: pd.DataFrame
    priors: pd.DataFrame
    channel_votes: pd.DataFrame
    failures: pd.DataFrame


def _run(jobs: Iterable[tuple[str, Callable[[], Any]]], workers: int) -> tuple[dict, list]:
    """Run labelled jobs on a thread pool; return results and failures by label."""
    results, failures = {}, []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fn): label for label, fn in jobs}
        for done, future in enumerate(as_completed(futures), start=1):
            label = futures[future]
            try:
                results[label] = future.result()
            except Exception as exc:  # recorded and reported; other jobs carry on
                failures.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
            if done % 25 == 0:
                log.info("%d of %d jobs done", done, len(futures))
    return results, failures


def score(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    config: dict[str, Any],
    grant_path: Callable[[str], Path | None],
    workers: int = 8,
    prior_floor: float = 1e-4,
) -> ScoreResult:
    channels = config["channels"]
    passages_by_patent = {
        p: grant_passages(parse_grant(grant_path(p), p)) for p in sorted(plan["patent_no"].unique())
    }

    # Priors: small, independent requests.
    prior_jobs = []
    for t in plan.itertuples():
        cands = pd.DataFrame({"cand_id": [t.cand_a, t.cand_b], "text": [t.text_a, t.text_b]})
        for agent in agents:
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
                        floor=prior_floor,
                    )

                prior_jobs.append((f"prior|{source}|{agent['agent_id']}|{t.term_id}", job))

    # Bayes factors: one queue per (patent, agent), run in order so each
    # request after the first reads that patent's passages from the cache.
    def bf_queue(patent: str, agent: dict[str, Any]) -> tuple[list[pd.DataFrame], list[dict]]:
        out, failed = [], []
        for t in plan[plan["patent_no"] == patent].itertuples():
            try:
                out.append(
                    elicit_bayes_factors(
                        store.view("bayes_factor", agent["agent_id"]),
                        agent,
                        t.term_id,
                        t.claim_text,
                        t.term,
                        (t.cand_a, t.text_a),
                        (t.cand_b, t.text_b),
                        passages_by_patent[patent],
                    )
                )
            except Exception as exc:  # one term's failure leaves the queue running
                label = f"bf|{agent['agent_id']}|{t.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return out, failed

    bf_jobs = [
        (f"bf|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: bf_queue(p, a))
        for patent in passages_by_patent
        for agent in agents
    ]
    results, failures = _run([*bf_jobs, *prior_jobs], workers)
    # Jobs finish in any order; sort by label so a rerun, or an offline rebuild,
    # writes identical tables and the posteriors reproduce to the last bit.
    results = dict(sorted(results.items()))

    raw = [df for k, v in results.items() if k.startswith("bf|") for df in v[0]]
    failures += [f for k, v in results.items() if k.startswith("bf|") for f in v[1]]
    measurements = _complete(pd.concat(raw, ignore_index=True)) if raw else pd.DataFrame()
    priors = [v for k, v in results.items() if k.startswith("prior|")]

    # Channels: only for passages that some agent found discriminating.
    used = set(measurements["passage_id"]) if not measurements.empty else set()
    vote_jobs = []
    for patent, passages in passages_by_patent.items():
        subset = passages[passages["passage_id"].isin(used)]
        if subset.empty:
            continue
        for agent in agents:

            def job(subset=subset, agent=agent):
                return elicit_channels(
                    store.view("channel", agent["agent_id"]), agent, subset, channels
                )

            vote_jobs.append((f"channel|{agent['agent_id']}|{patent}", job))
    vote_results, vote_failures = _run(vote_jobs, workers)
    vote_results = dict(sorted(vote_results.items()))
    votes = (
        pd.concat(vote_results.values(), ignore_index=True)
        if vote_results
        else pd.DataFrame(columns=["passage_id", "agent_id", "channel"])
    )

    passages = pd.concat(passages_by_patent.values(), ignore_index=True)
    tagged = passages[passages["passage_id"].isin(votes["passage_id"])]
    if not tagged.empty:
        tagged = apply_votes(tagged, votes, config)
    if not measurements.empty:
        # A passage whose every channel vote failed cannot be weighted.
        measurements = measurements[measurements["passage_id"].isin(tagged["passage_id"])]

    candidates = pd.concat(
        [
            pd.DataFrame(
                {
                    "cand_id": plan["cand_a"],
                    "term_id": plan["term_id"],
                    "text": plan["text_a"],
                    "source": "party_a",
                }
            ),
            pd.DataFrame(
                {
                    "cand_id": plan["cand_b"],
                    "term_id": plan["term_id"],
                    "text": plan["text_b"],
                    "source": "party_b",
                }
            ),
        ],
        ignore_index=True,
    ).assign(axis=None, cluster_id=lambda d: d["cand_id"])
    return ScoreResult(
        candidates=candidates,
        passages=tagged,
        measurements=measurements,
        priors=pd.concat(priors, ignore_index=True) if priors else pd.DataFrame(),
        channel_votes=votes,
        failures=pd.DataFrame(failures + vote_failures),
    )


def _complete(raw: pd.DataFrame) -> pd.DataFrame:
    """Keep each term's passages that some agent scored nonzero, for every agent.

    `elicit_bayes_factors` returns a row for every passage, zero where the
    agent listed nothing; this drops the passages every agent left at zero.
    """
    nonzero = raw.loc[raw["log_bf"] != 0, ["term_id", "passage_id"]].drop_duplicates()
    return raw.merge(nonzero, on=["term_id", "passage_id"]).reset_index(drop=True)


def request_count(plan: pd.DataFrame, n_agents: int) -> dict[str, int]:
    """Requests a full run makes (channel requests depend on the answers)."""
    return {
        "bayes_factor": len(plan) * n_agents,
        "prior": len(plan) * n_agents * len(PRIOR_SOURCES),
        "channel (at most)": plan["patent_no"].nunique() * n_agents,
    }
