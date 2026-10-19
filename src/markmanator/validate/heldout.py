"""D2's held-out test: rival forecasts against the courts' rulings.

Deviation D2 (docs/preregistration.md) compares three forecasts of which
proposal a court adopts: the stated prior from the claim alone, the holistic
forecast after reading the whole patent, and the rule "pick the plain-meaning
proposal". Coverage judges label each ruling against the two proposals; D1's
recall screen and assignment rule decide which cases enter which split.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
import pandas as pd

from markmanator.scoring.features import is_plain
from markmanator.scoring.pilot import ResponseStore, _run
from markmanator.validate.coverage import judge_coverage, ruling_text

SIDES = ["plaintiff", "defendant"]
COVERAGE_RULINGS = ["construed", "plain_meaning", "means_plus_function"]
SCREEN_GAP = 0.3  # nats per term, named minus anonymous (D1)


def split_of(case_id: str) -> str:
    """D1's assignment of a pre-cutoff case that passes the recall screen."""
    digest = hashlib.sha256(f"markmanator-split:{case_id}".encode()).hexdigest()
    return "calibration" if int(digest, 16) % 3 == 0 else "test"


def side_of(cand_id: pd.Series) -> pd.Series:
    return cand_id.str.rsplit(":", n=1).str[-1]


def rule_picks(plan: pd.DataFrame) -> pd.Series:
    """Forecast (c): the plain-meaning proposal when only one asks for it, else the plaintiff's."""
    a = plan["text_a"].map(is_plain)
    b = plan["text_b"].map(is_plain)
    side_a, side_b = side_of(plan["cand_a"]), side_of(plan["cand_b"])
    pick = np.where(a & ~b, side_a, np.where(b & ~a, side_b, "plaintiff"))
    return pd.Series(pick, index=plan["term_id"].to_numpy(), name="rule")


def term_probabilities(df: pd.DataFrame, value: str) -> pd.DataFrame:
    """Each term's forecast: the mean log probability per side, renormalized."""
    lp = df.assign(side=side_of(df["cand_id"])).groupby(["term_id", "side"])[value].mean()
    p = np.exp(lp.unstack())
    return p.div(p.sum(axis=1), axis=0)


def proposal_labels(
    plan: pd.DataFrame,
    outcomes: pd.DataFrame,
    store: ResponseStore,
    n_judges: int = 3,
    majority: float = 0.5,
    workers: int = 8,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """D2's labels: which proposal, if exactly one, the judges find of the ruling's scope.

    Each judge sees the claim, the term, the court's ruling and the two
    proposals. `label` is the side adopted, "neither" when no proposal has a
    majority, and "both" when both do.
    """
    ruled = outcomes[outcomes["ruling"].isin(COVERAGE_RULINGS)].drop_duplicates("term_id")
    ruled = ruled[ruled["term_id"].isin(plan["term_id"])].set_index("term_id")
    by_term = plan.set_index("term_id")
    jobs = []
    for term_id, o in ruled.iterrows():
        t = by_term.loc[term_id]
        props = pd.DataFrame(
            {"term_id": term_id, "cand_id": [t.cand_a, t.cand_b], "text": [t.text_a, t.text_b]}
        )
        ruling = ruling_text(o)
        for j in range(1, n_judges + 1):

            def job(props=props, t=t, j=j, ruling=ruling):
                view = store.view("coverage_proposals", f"judge-{j}")
                return judge_coverage(view, j, t.claim_text, t.term, ruling, props)

            jobs.append((f"label|{term_id}|{j}", job))
    matches, failures = _run(jobs, workers)
    rows = []
    for term_id in ruled.index:
        votes = [matches[k] for k in sorted(matches) if k.startswith(f"label|{term_id}|")]
        if len(votes) < n_judges:
            continue  # a judge's request failed; reported in failures
        t, o = by_term.loc[term_id], ruled.loc[term_id]
        share = {
            cid.rsplit(":", 1)[-1]: sum(cid in v for v in votes) / len(votes)
            for cid in (t.cand_a, t.cand_b)
        }
        won = [s for s, x in share.items() if x > majority]
        label = won[0] if len(won) == 1 else ("both" if won else "neither")
        rows.append(
            {
                "term_id": term_id,
                "label": label,
                "share_plaintiff": share.get("plaintiff"),
                "share_defendant": share.get("defendant"),
                "ruling": o["ruling"],
                "adopted_from": o.get("adopted_from"),
            }
        )
    return pd.DataFrame(rows), failures


def screen(scored: pd.DataFrame) -> pd.DataFrame:
    """D1's recall screen per case, from the probe's scored responses.

    A case fails when any response says it remembers a specific ruling, or when
    the named-minus-anonymous log score of the court's side, averaged over the
    case's terms, exceeds 0.3 nats.
    """
    gap = scored.pivot_table(index=["case_id", "term_id"], columns="condition", values="log_score")
    gap = (gap["named"] - gap["anonymous"]).groupby("case_id").mean().rename("gap")
    specific = scored.groupby("case_id")["recall"].apply(lambda r: (r == "specific").any())
    out = pd.concat([gap, specific.rename("specific")], axis=1).reset_index()
    out["passed"] = ~out["specific"] & (out["gap"] <= SCREEN_GAP)
    return out


def mcnemar_one_sided(forecast_right: pd.Series, rule_right: pd.Series) -> dict[str, Any]:
    """Exact one-sided McNemar test that the forecast is right more often than the rule."""
    only_f = int((forecast_right & ~rule_right).sum())
    only_r = int((~forecast_right & rule_right).sum())
    n = only_f + only_r
    p = sum(math.comb(n, k) for k in range(only_f, n + 1)) / 2**n if n else 1.0
    return {"forecast_only": only_f, "rule_only": only_r, "p": p}


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values."""
    order = sorted(pvalues, key=pvalues.get)
    m, running, out = len(order), 0.0, {}
    for i, name in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[name]))
        out[name] = running
    return out


def main_test(picks: pd.DataFrame, label: pd.Series) -> pd.DataFrame:
    """D2's main test on labelled terms: each forecast's top-1 matches against the rule's.

    `picks` has a column per forecast (side names) and a `rule` column, indexed
    by term_id; `label` is the adopted side. A term some forecast could not
    price (every agent's request failed) leaves the comparison for all of them.
    """
    keep = label[label.isin(SIDES)].index.intersection(picks.dropna().index)
    y = label[keep]
    rule_right = picks.loc[keep, "rule"] == y
    rows, ps = [], {}
    for name in [c for c in picks.columns if c != "rule"]:
        right = picks.loc[keep, name] == y
        res = mcnemar_one_sided(right, rule_right)
        ps[name] = res["p"]
        rows.append(
            {
                "forecast": name,
                "terms": len(keep),
                "right": int(right.sum()),
                "rule_right": int(rule_right.sum()),
            }
            | res
        )
    adjusted = holm(ps)
    out = pd.DataFrame(rows)
    out["p_holm"] = out["forecast"].map(adjusted)
    out["skill_over_rule"] = out["p_holm"] < 0.05
    return out
