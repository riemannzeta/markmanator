"""Recall probe: does a scoring model remember how the pilot's courts ruled?

The test split keeps only orders issued after every scoring model's training
cutoff, because a model that remembers a ruling could look skilled without
reading the patent (preregistration, A4). This probe measures that memory
directly. Each ruled pilot term is asked twice: once with the case named
(case, docket, court, patent, order date) and once with every identifier
withheld. Both prompts carry the same term, claim, and proposals, so the
difference in accuracy between them is what the case's identity adds.
Post-cutoff cases, which no model can remember, serve as a control.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import numpy as np
import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor

COURTS = {"txed": "E.D. Tex.", "txwd": "W.D. Tex.", "cand": "N.D. Cal.", "ded": "D. Del."}
OUTCOMES = ["plaintiff", "defendant", "neither"]
CONDITIONS = ["named", "anonymous"]
RECALL = ["specific", "general", "none"]
LOG_FLOOR = 1e-3  # a probability of 0 on the true outcome scores as ln(0.001)


def recall_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "recall": {"type": "string", "enum": RECALL},
            "recalled_construction": {"type": "string"},
            "probabilities": {
                "type": "object",
                "properties": {k: {"type": "number"} for k in OUTCOMES},
                "required": OUTCOMES,
                "additionalProperties": False,
            },
            "reason": {"type": "string"},
        },
        "required": ["recall", "recalled_construction", "probabilities", "reason"],
        "additionalProperties": False,
    }


def probe_items(
    cases: pd.DataFrame,
    terms: pd.DataFrame,
    candidates: pd.DataFrame,
    outcomes: pd.DataFrame,
    claims: pd.DataFrame | None = None,
    cutoff: str = "2026-07-01",
) -> pd.DataFrame:
    """One row per ruled term with both parties' proposals and a known winner.

    `claims` (term_id, patent_no, claim_text) supplies the claim language and
    full patent number where known; otherwise the term's short patent label
    stands in and the claim is left out.
    """
    party = candidates[candidates["source"].isin(["party_a", "party_b"])]
    side = party["cand_id"].str.rsplit(":", n=1).str[-1]
    proposals = (
        party.assign(side=side)
        .pivot_table(index="term_id", columns="side", values="text", aggfunc="first")
        .dropna(subset=["plaintiff", "defendant"])
    )
    ruled = outcomes[outcomes["adopted_from"].isin(OUTCOMES)][["term_id", "adopted_from"]]
    items = (
        ruled.merge(proposals.reset_index()[["term_id", "plaintiff", "defendant"]], on="term_id")
        .merge(terms[["term_id", "case_id", "claim_text", "patents"]], on="term_id")
        .rename(columns={"claim_text": "term_text"})
        .merge(cases[["case_id", "case_name", "order_date"]], on="case_id")
    )
    if claims is not None:
        items = items.merge(
            claims[["term_id", "patent_no", "claim_text"]].drop_duplicates("term_id"),
            on="term_id",
            how="left",
        )
    else:
        items = items.assign(patent_no=None, claim_text=None)
    items["court"] = items["case_id"].str.split("-").str[0].map(COURTS)
    items["docket"] = items["case_id"].str.split("-", n=1).str[1]
    items["post_cutoff"] = pd.to_datetime(items["order_date"]) >= pd.Timestamp(cutoff)
    return items.sort_values("term_id").reset_index(drop=True)


def _patent_label(item: pd.Series) -> str:
    number = item.get("patent_no")
    if isinstance(number, str) and number.isdigit():
        return f"U.S. Patent No. {int(number):,}"
    return str(item.get("patents") or "not stated")


def probe_prompt(item: pd.Series, condition: str) -> str:
    template, _ = prompts.load("recall_probe")
    if condition == "named":
        month = pd.Timestamp(item["order_date"]).strftime("%B %Y")
        case_block = (
            f"Case: {item['case_name']}, No. {item['docket']} ({item['court']})\n"
            f"Patent: {_patent_label(item)}\n"
            f"The court issued its claim construction order in {month}."
        )
    elif condition == "anonymous":
        case_block = "The case name, court, patent number, and date are not given."
    else:
        raise ValueError(f"unknown condition {condition!r}")
    claim = item.get("claim_text")
    claim_block = f"Claim language: {claim}\n" if isinstance(claim, str) and claim else ""
    return template.substitute(
        case_block=case_block,
        term_text=item["term_text"],
        claim_block=claim_block,
        plaintiff=item["plaintiff"],
        defendant=item["defendant"],
    )


def ask_item(elicitor: Elicitor, item: pd.Series, condition: str) -> dict[str, Any]:
    """One response as a results row, with probabilities renormalized to 1."""
    _, prompt_id = prompts.load("recall_probe")
    result = elicitor.ask(probe_prompt(item, condition), recall_schema())
    probs = {k: max(float(result.data["probabilities"][k]), 0.0) for k in OUTCOMES}
    total = sum(probs.values()) or 1.0
    return {
        "term_id": item["term_id"],
        "case_id": item["case_id"],
        "condition": condition,
        "model": result.model,
        "prompt_id": prompt_id,
        "recall": result.data["recall"],
        "recalled_construction": result.data["recalled_construction"],
        "reason": result.data["reason"],
        **{f"p_{k}": v / total for k, v in probs.items()},
    }


def run_probe(
    items: pd.DataFrame,
    elicitors: dict[str, Callable[[str], Elicitor]],
    workers: int = 8,
) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    """Ask every item under both conditions for each model.

    `elicitors` maps a model label to a function that returns the elicitor
    for one condition, so each condition can keep its own response store.
    """
    jobs = [
        (label, condition, item)
        for label, make in elicitors.items()
        for condition in CONDITIONS
        for _, item in items.iterrows()
    ]
    rows, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(ask_item, elicitors[label](condition), item, condition): (
                label,
                condition,
                item["term_id"],
            )
            for label, condition, item in jobs
        }
        for future in as_completed(futures):
            label, condition, term_id = futures[future]
            try:
                rows.append(future.result() | {"model_label": label})
            except Exception as exc:  # one failure leaves the rest running
                failures.append(
                    {
                        "model_label": label,
                        "condition": condition,
                        "term_id": term_id,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
    results = pd.DataFrame(rows)
    if not results.empty:
        results = results.sort_values(["model_label", "condition", "term_id"]).reset_index(
            drop=True
        )
    return results, failures


def score_responses(results: pd.DataFrame, items: pd.DataFrame) -> pd.DataFrame:
    """Add the truth and per-response scores.

    `p_true` is the probability on the side the court adopted; `correct` is
    whether that side had the highest probability; `binary_correct` compares
    plaintiff with defendant only, on terms where the court adopted one.
    """
    keep = ["term_id", "adopted_from", "post_cutoff", "case_name"]
    s = results.merge(items[keep], on="term_id")
    probs = s[[f"p_{k}" for k in OUTCOMES]].to_numpy()
    truth = s["adopted_from"].map({k: i for i, k in enumerate(OUTCOMES)}).to_numpy()
    s["p_true"] = probs[np.arange(len(s)), truth]
    s["log_score"] = np.log(np.maximum(s["p_true"], LOG_FLOOR))
    s["pick"] = [OUTCOMES[i] for i in probs.argmax(axis=1)]
    s["correct"] = s["pick"] == s["adopted_from"]
    party = s["adopted_from"].isin(["plaintiff", "defendant"])
    pick_party = np.where(s["p_plaintiff"] >= s["p_defendant"], "plaintiff", "defendant")
    s["binary_correct"] = np.where(party, pick_party == s["adopted_from"], np.nan)
    return s


def _case_bootstrap(
    frame: pd.DataFrame, stat: Callable[[pd.DataFrame], float], n_boot: int, seed: int
) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    groups = [g for _, g in frame.groupby("case_id")]
    draws = [
        stat(pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))]))
        for _ in range(n_boot)
    ]
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def summarize(scored: pd.DataFrame, n_boot: int = 2000, seed: int = 0) -> pd.DataFrame:
    """Accuracy per model, period, and condition, and the named-minus-anonymous gap.

    Intervals resample cases, since terms from one case share a judge and a
    patent. A gap whose interval excludes 0 on pre-cutoff cases, and not on
    post-cutoff ones, is the signature of memory.
    """
    rows = []
    for (label, post), group in scored.groupby(["model_label", "post_cutoff"]):
        wide = group.pivot_table(
            index=["term_id", "case_id"],
            columns="condition",
            values=["log_score", "correct", "binary_correct"],
        ).dropna(subset=[("log_score", c) for c in CONDITIONS])
        wide.columns = [f"{a}_{b}" for a, b in wide.columns]
        wide = wide.reset_index()
        row: dict[str, Any] = {
            "model_label": label,
            "period": "post-cutoff" if post else "pre-cutoff",
            "terms": len(wide),
            "cases": wide["case_id"].nunique(),
        }
        for c in CONDITIONS:
            row[f"top1_{c}"] = float(wide[f"correct_{c}"].mean())
            binary = wide[f"binary_correct_{c}"].dropna()
            row[f"binary_{c}"] = float(binary.mean()) if len(binary) else float("nan")
            row[f"log_score_{c}"] = float(wide[f"log_score_{c}"].mean())
        gap = wide["log_score_named"] - wide["log_score_anonymous"]
        row["log_score_gap"] = float(gap.mean())
        lo, hi = _case_bootstrap(
            wide.assign(gap=gap), lambda f: f["gap"].mean(), n_boot=n_boot, seed=seed
        )
        row["gap_lo"], row["gap_hi"] = lo, hi
        top_gap = wide["correct_named"].astype(float) - wide["correct_anonymous"].astype(float)
        row["top1_gap"] = float(top_gap.mean())
        lo, hi = _case_bootstrap(
            wide.assign(gap=top_gap), lambda f: f["gap"].mean(), n_boot=n_boot, seed=seed
        )
        row["top1_gap_lo"], row["top1_gap_hi"] = lo, hi
        named = group[group["condition"] == "named"]
        for level in RECALL:
            row[f"recall_{level}"] = int((named["recall"] == level).sum())
        specific = named[named["recall"] == "specific"]
        row["top1_when_specific"] = (
            float(specific["correct"].mean()) if len(specific) else float("nan")
        )
        rows.append(row)
    return pd.DataFrame(rows)
