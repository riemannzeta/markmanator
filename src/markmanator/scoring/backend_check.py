"""Does a second backend answer as the API did? Step 1 of the rebuild plan.

The check asks Phase 2's Bayes factor prompts again, word for word, for the
terms of one or more pilot patents, through the backend under test. It then
compares the answers with two API runs of the same prompts: Phase 2's
canonical run and Phase 3's identical-prompt replicate. The replicate differs
from the canonical run only by sampling, so it shows how far a run on an
equivalent backend should land from Phase 2.

The unit is one agent's response to one term, summarized by its total log B
over passages; a passage the agent left out counts 0, as the prompt says. For
each response, d_rep = replicate - canonical and d_new = new - canonical. The
new backend fails if either holds:

- spread: the ratio sum(d_new^2) / sum(d_rep^2) has a 95% bootstrap interval,
  resampling responses, that lies wholly above 1, so the new backend lands
  farther from Phase 2 than API sampling explains;
- bias: the mean of new - replicate has a 95% bootstrap interval that
  excludes 0, so the new backend leans toward one construction.

The check fails only on evidence, because a false failure would put the
rebuild and Phase 5 on the monthly API credit alone; at the intervals'
nominal levels, an equivalent backend fails about 7% of the time. One patent
with 13 terms gives 65 responses, enough to catch a backend that shifts
answers or spreads them well beyond the API's noise. A difference as small as
rewording a proposal can pass unseen: on the 65 responses of patent
7,975,241, Phase 3's two rewordings give ratios of 1.82 and 1.47, and only
the first has an interval wholly above 1.

If the backend fails, the raw requests show what it sent. A difference that
a setting can remove is fixed once and checked once more on a second patent,
whose result decides.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from markmanator.ingest.grant import grant_passages, parse_grant
from markmanator.scoring.backends import Elicited
from markmanator.scoring.bayes_factor import elicit_bayes_factors
from markmanator.scoring.pilot import ResponseStore, _complete, _run

log = logging.getLogger(__name__)

PARAPHRASE = "backend"  # paraphrase_id of the new backend's measurement rows
# A pilot patent of typical length (22k tokens) with 13 scored terms, whose
# replicate shifts sit near the pilot's median.
DEFAULT_PATENTS = ["7975241"]
KEYS = ["term_id", "agent_id"]


class PromptDrift(RuntimeError):
    """A prompt differs from every prompt the reference run answered."""


@dataclass
class Checked:
    """A store view that asks only prompts the reference run answered word for word."""

    store: ResponseStore
    reference: ResponseStore
    task: str
    agent_id: str

    @property
    def model(self) -> str:
        return self.store.model

    def ask(self, prompt: str, schema: dict[str, Any]) -> Elicited:
        key = self.reference.key(self.agent_id, prompt, schema)
        if not (self.reference.root / self.task / f"{key}.json").exists():
            raise PromptDrift(f"the reference run holds no {self.task} response to prompt {key}")
        return self.store.ask(self.task, self.agent_id, prompt, schema)


@dataclass
class CheckRun:
    measurements: pd.DataFrame
    answered: list[tuple[str, str]]  # (term_id, agent_id) of every response that came back
    failures: pd.DataFrame


def score(
    plan: pd.DataFrame,
    store: ResponseStore,
    reference: ResponseStore,
    agents: list[dict[str, Any]],
    grant_path: Callable[[str], Path | None],
    workers: int = 5,
) -> CheckRun:
    """Each planned term's Bayes factors, from `store`, for prompts `reference` answered.

    One queue per (patent, agent), as in Phase 2, so each request after the
    first reads that patent's passages from the cache.
    """
    passages_by_patent = {
        p: grant_passages(parse_grant(grant_path(p), p)) for p in sorted(plan["patent_no"].unique())
    }

    def queue(patent: str, agent: dict[str, Any]) -> tuple[list, list, list]:
        rows, answered, failed = [], [], []
        view = Checked(store, reference, "bayes_factor", agent["agent_id"])
        for t in plan[plan["patent_no"] == patent].itertuples():
            try:
                rows.append(
                    elicit_bayes_factors(
                        view,
                        agent,
                        t.term_id,
                        t.claim_text,
                        t.term,
                        (t.cand_a, t.text_a),
                        (t.cand_b, t.text_b),
                        passages_by_patent[patent],
                        paraphrase_id=PARAPHRASE,
                    )
                )
                answered.append((t.term_id, agent["agent_id"]))
            except Exception as exc:  # one failure leaves the queue running
                label = f"bf|{agent['agent_id']}|{t.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return rows, answered, failed

    jobs = [
        (f"bf|{agent['agent_id']}|{patent}", lambda p=patent, a=agent: queue(p, a))
        for patent in passages_by_patent
        for agent in agents
    ]
    results, failures = _run(jobs, workers)
    results = dict(sorted(results.items()))
    frames = [df for rows, _, _ in results.values() for df in rows]
    answered = sorted(pair for _, pairs, _ in results.values() for pair in pairs)
    failures += [f for _, _, failed in results.values() for f in failed]
    measurements = _complete(pd.concat(frames, ignore_index=True)) if frames else pd.DataFrame()
    return CheckRun(measurements, answered, pd.DataFrame(failures))


def response_totals(measurements: pd.DataFrame, responses: pd.MultiIndex) -> pd.Series:
    """Each response's total log B; NaN where the run holds no such response.

    `_complete` keeps, for every agent that answered, each passage some agent
    scored nonzero. A term with rows but none for this agent therefore lost
    this agent's response, while a term with no rows at all drew all-zero
    answers.
    """
    totals = (
        measurements.groupby(KEYS)["log_bf"].sum() if len(measurements) else pd.Series(dtype=float)
    )
    out = totals.reindex(responses)
    terms_with_rows = set(measurements["term_id"]) if len(measurements) else set()
    no_rows = ~responses.get_level_values("term_id").isin(terms_with_rows)
    return out.where(~(out.isna() & no_rows), 0.0)


def compare(
    canonical: pd.DataFrame,
    replicate: pd.DataFrame,
    new: pd.DataFrame,
    answered: list[tuple[str, str]],
    benchmarks: dict[str, pd.DataFrame] | None = None,
    n_boot: int = 4000,
    seed: int = 0,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """The verdict on the new backend, and a table of every compared response.

    `benchmarks` holds other runs to rate on the same scale, such as Phase 3's
    rewordings, which show what a known change in the prompt does.
    """
    index = pd.MultiIndex.from_tuples(answered, names=KEYS)
    runs = {"canonical": canonical, "replicate": replicate, "new": new} | (benchmarks or {})
    table = pd.DataFrame({name: response_totals(df, index) for name, df in runs.items()})
    table = table.dropna()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(table), size=(n_boot, len(table)))
    d_rep2 = ((table["replicate"] - table["canonical"]) ** 2).to_numpy()

    def spread(name: str) -> dict[str, float]:
        d2 = ((table[name] - table["canonical"]) ** 2).to_numpy()
        boot = d2[idx].sum(1) / np.maximum(d_rep2[idx].sum(1), 1e-12)
        lo, hi = np.quantile(boot, [0.025, 0.975])
        return {"ratio": d2.sum() / max(d_rep2.sum(), 1e-12), "low": lo, "high": hi}

    gap = (table["new"] - table["replicate"]).to_numpy()
    boot_bias = gap[idx].mean(1)
    bias = {
        "mean": float(gap.mean()),
        "low": float(np.quantile(boot_bias, 0.025)),
        "high": float(np.quantile(boot_bias, 0.975)),
    }
    new_spread = spread("new")
    terms = table.groupby(level="term_id").mean()
    same_side = {
        name: int((np.sign(terms[name]) == np.sign(terms["canonical"])).sum())
        for name in ["replicate", "new"]
    }
    spread_fails = bool(new_spread["low"] > 1)
    bias_fails = bool(bias["low"] > 0 or bias["high"] < 0)
    verdict = {
        "passed": not (spread_fails or bias_fails),
        "spread_fails": spread_fails,
        "bias_fails": bias_fails,
        "responses": len(table),
        "terms": int(terms.shape[0]),
        "spread": {k: round(float(v), 3) for k, v in new_spread.items()},
        "bias_nats": {k: round(v, 3) for k, v in bias.items()},
        "median_abs_shift": {
            name: round(float((table[name] - table["canonical"]).abs().median()), 3)
            for name in runs
            if name != "canonical"
        },
        "terms_on_canonical_side": same_side,
        "benchmarks": {
            name: {k: round(float(v), 3) for k, v in spread(name).items()}
            for name in benchmarks or {}
        },
    }
    return verdict, table.reset_index()
