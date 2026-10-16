"""Stage 4b: score a mismatched term under both synonym branches.

When the claims use one term and the spec another, the spec bears on the
claim term only if the two name the same element. Each agent states its
probability p that they do, then measures every pair's Bayes factors twice:
once assuming the terms are the same, once assuming they differ.

The tool reports three posteriors for such a term: conditional on "same",
conditional on "diff", and mixed. The mixed posterior weights the branch
posteriors by the agents' mean p,

    P(m | spec) = p̄ P(m | spec, same) + (1 − p̄) P(m | spec, diff),

which treats p as the branch's probability after reading the patent, since
each agent states it with the patent in front of it. The plan's mixture of
likelihoods would need each branch's absolute likelihood of the spec, which
pairwise Bayes factors do not supply.

A term is bifurcated when at least a quarter of the agents fall on each side
of p = 0.5 and the branches' log Bayes factors for the parties' pair differ by
more than one natural-log unit (plan, "Bifurcation flag").
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from markmanator import prompts
from markmanator.aggregate.posterior import build_evidence
from markmanator.aggregate.regimes import Regime
from markmanator.config import Config
from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import passage_listing
from markmanator.tables import NO_BRANCH

BRANCH_NAMES = ["same", "diff"]


def synonymy_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "p_same": {"type": "number"},
            "explicit_link": {"type": "boolean"},
            "link_passage": {"type": "string"},
            "claim_broader": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        "required": ["p_same", "explicit_link", "link_passage", "claim_broader", "reason"],
        "additionalProperties": False,
    }


def elicit_synonymy(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    claim_term: str,
    spec_term: str,
    passages: pd.DataFrame,
) -> dict[str, Any]:
    """One agent's p that the claim term and the spec term name the same element."""
    template, prompt_id = prompts.load("synonymy")
    listing, _ = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        passages=listing,
        claim_term=claim_term,
        spec_term=spec_term,
        claim_text=claim_text,
    )
    result = elicitor.ask(prompt, synonymy_schema())
    d = result.data
    return {
        "term_id": term_id,
        "agent_id": agent["agent_id"],
        "spec_term": spec_term,
        "p_same": min(max(float(d["p_same"]), 0.0), 1.0),
        "explicit_link": bool(d["explicit_link"]),
        "link_passage": d["link_passage"],
        "claim_broader": bool(d["claim_broader"]),
        "reason": d["reason"],
        "model": result.model,
        "prompt_id": prompt_id,
    }


def branch_posteriors(
    term_id: str,
    candidates: list[str],
    priors: pd.DataFrame,
    measurements: pd.DataFrame,
    passages: pd.DataFrame,
    synonymy: pd.DataFrame,
    config: Config,
    regime: Regime,
) -> pd.DataFrame:
    """Posteriors under each branch, mixed by mean p, and the base run's for comparison."""
    p_bar = float(synonymy.loc[synonymy["term_id"] == term_id, "p_same"].mean())
    out = {}
    for branch in [NO_BRANCH, *BRANCH_NAMES]:
        m = measurements[
            (measurements["term_id"] == term_id) & (measurements["synonym_branch"] == branch)
        ].assign(synonym_branch=NO_BRANCH)
        m = sp._complete(m) if not m.empty else m
        m = m[m["passage_id"].isin(passages["passage_id"])]
        evidence = build_evidence(
            term_id,
            sorted(candidates),
            priors,
            m,
            passages,
            config.channels,
            prior_source=regime.prior_source,
            prior_fallback=regime.prior_fallback,
        )
        out["base" if branch == NO_BRANCH else branch] = np.exp(
            evidence.log_posterior(regime.default)
        )
    df = pd.DataFrame(out)
    df["mixed"] = p_bar * df["same"] + (1 - p_bar) * df["diff"]
    df = df.reset_index().rename(columns={"index": "cand_id"})
    return df.assign(term_id=term_id, p_same=p_bar, regime=regime.name)


def bifurcation(
    term_id: str,
    synonymy: pd.DataFrame,
    measurements: pd.DataFrame,
    pair: tuple[str, str],
    min_share: float,
    min_gap: float,
) -> dict[str, Any]:
    """The plan's bifurcation flag for one term, on the parties' pair."""
    s = synonymy[synonymy["term_id"] == term_id]
    above = float((s["p_same"] > 0.5).mean()) if len(s) else 0.0
    below = float((s["p_same"] < 0.5).mean()) if len(s) else 0.0
    m = measurements[
        (measurements["term_id"] == term_id)
        & (measurements["cand_a"] == pair[0])
        & (measurements["cand_b"] == pair[1])
    ]
    totals = {}
    for branch in BRANCH_NAMES:
        b = m[m["synonym_branch"] == branch]
        # Sum over passages of the agents' mean log B, as in the gate checks.
        totals[branch] = float(b.groupby("passage_id")["log_bf"].mean().sum()) if len(b) else 0.0
    gap = abs(totals["same"] - totals["diff"])
    return {
        "term_id": term_id,
        "agents": len(s),
        "p_same_mean": float(s["p_same"].mean()) if len(s) else float("nan"),
        "share_above": above,
        "share_below": below,
        "explicit_link_votes": int(s["explicit_link"].sum()) if len(s) else 0,
        "claim_broader_votes": int(s["claim_broader"].sum()) if len(s) else 0,
        "log_bf_same": totals["same"],
        "log_bf_diff": totals["diff"],
        "bifurcated": min(above, below) >= min_share and gap > min_gap,
    }


def run(
    flagged: pd.DataFrame,
    plan: pd.DataFrame,
    scored: pd.DataFrame,
    measurements: pd.DataFrame,
    priors: pd.DataFrame,
    passages: pd.DataFrame,
    passages_by_patent: dict[str, pd.DataFrame],
    store: sp.ResponseStore,
    agents: list[dict[str, Any]],
    config: Config,
    regimes: list[str],
    workers: int = 8,
) -> dict[str, pd.DataFrame]:
    """Synonymy judgments, branch measurements, and branch posteriors for flagged terms.

    `flagged` holds the mismatch rows to score (term_id, parallel_spec_term).
    Every pair the base run measured among the term's scored candidates is
    measured again under each branch.
    """
    from markmanator.scoring.bayes_factor import elicit_bayes_factors

    plan_by_term = plan.set_index("term_id")
    texts = scored.set_index("cand_id")["text"]
    flagged = flagged[flagged["term_id"].isin(scored["term_id"])]

    def queue(patent: str, agent: dict[str, Any]) -> tuple[list, list, list]:
        syn, rows, failed = [], [], []
        terms = flagged[flagged["term_id"].map(plan_by_term["patent_no"]) == patent]
        for f in terms.itertuples():
            t = plan_by_term.loc[f.term_id]
            try:
                judgment = elicit_synonymy(
                    store.view("synonymy", agent["agent_id"]),
                    agent,
                    f.term_id,
                    t.claim_text,
                    t.term,
                    f.parallel_spec_term,
                    passages_by_patent[patent],
                )
                syn.append(judgment)
                m = measurements[measurements["term_id"] == f.term_id]
                pairs = m[["cand_a", "cand_b"]].drop_duplicates().itertuples(index=False)
                for a, b in pairs:
                    for branch in BRANCH_NAMES:
                        rows.append(
                            elicit_bayes_factors(
                                store.view("bayes_factor", agent["agent_id"]),
                                agent,
                                f.term_id,
                                t.claim_text,
                                t.term,
                                (a, texts[a]),
                                (b, texts[b]),
                                passages_by_patent[patent],
                                branch=(branch, t.term, f.parallel_spec_term, judgment["p_same"]),
                            )
                        )
            except Exception as exc:  # recorded; the queue carries on
                label = f"branch|{agent['agent_id']}|{f.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
        return syn, rows, failed

    patents = sorted(flagged["term_id"].map(plan_by_term["patent_no"]).dropna().unique())
    jobs = [
        (f"branch|{a['agent_id']}|{p}", lambda p=p, a=a: queue(p, a))
        for p in patents
        for a in agents
    ]
    results, failures = sp._run(jobs, workers)
    results = dict(sorted(results.items()))
    synonymy = pd.DataFrame([s for v in results.values() for s in v[0]])
    raw = [df for v in results.values() for df in v[1]]
    failures += [f for v in results.values() for f in v[2]]
    branch_m = pd.concat(raw, ignore_index=True) if raw else pd.DataFrame()
    branch_m = branch_m[branch_m["passage_id"].isin(passages["passage_id"])] if raw else branch_m

    posts, flags = [], []
    mcfg = config["mismatch"]
    for f in flagged.itertuples():
        if synonymy.empty or f.term_id not in set(synonymy["term_id"]):
            continue
        cands = sorted(scored.loc[scored["term_id"] == f.term_id, "cand_id"])
        both = pd.concat(
            [measurements[measurements["term_id"] == f.term_id], branch_m], ignore_index=True
        )
        both = both[both["term_id"] == f.term_id]
        try:
            for name in regimes:
                posts.append(
                    branch_posteriors(
                        f.term_id,
                        cands,
                        priors,
                        both,
                        passages,
                        synonymy,
                        config,
                        Regime.from_config(config, name),
                    )
                )
        except Exception as exc:  # incomplete branch measurements
            failures.append({"job": f"branch_posterior|{f.term_id}", "error": str(exc)})
            continue
        seeds = scored[(scored["term_id"] == f.term_id) & (scored["round"] == 0)]
        parties = seeds[seeds["source"].isin(["party_a", "party_b"])].sort_values("source")
        pair = tuple(parties["cand_id"])[:2]
        if len(pair) == 2:
            flags.append(
                bifurcation(
                    f.term_id,
                    synonymy,
                    both,
                    pair,
                    mcfg["bifurcation_min_camp_share"],
                    mcfg["bifurcation_min_log_bf_gap"],
                )
            )
    return {
        "synonymy": synonymy,
        "branch_measurements": branch_m,
        "branch_posteriors": pd.concat(posts, ignore_index=True) if posts else pd.DataFrame(),
        "bifurcation": pd.DataFrame(flags),
        "branch_failures": pd.DataFrame(failures),
    }
