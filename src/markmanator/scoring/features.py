"""The disputed features of a term, and each passage's marks on them (rebuild step 3).

A term's two proposals disagree on a few features of the thing the term
names. One request lists them. Each Bayes factor request then marks every
passage it lists as showing each feature, showing its absence, or saying
nothing about it. Example passages with the same marks describe the same
example as far as the dispute goes, so they count once (`example_keys`):
restating an embodiment in nineteen paragraphs adds no evidence a twentieth
reader lacks, while an example that differs on a disputed feature adds new
evidence.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor
from markmanator.scoring.bayes_factor import (
    VARIANTS,
    _resolve_id,
    measurement_id,
    model_family,
    passage_listing,
)
from markmanator.tables import BASE_PARAPHRASE, NO_BRANCH

log = logging.getLogger(__name__)

MARKS = ["shown", "absent", "silent"]
MAX_FEATURES = 6
# Where agents split evenly on a mark, the passage is taken to say nothing:
# merging two passages wrongly costs less than splitting one example in two.
TIE_MARK = "silent"


# A proposal that asks for the term's plain and ordinary meaning, which often
# states no content a passage could match.
PLAIN = re.compile(
    r"plain(?: and|,)? ordinary meaning|ordinary meaning|no construction (?:is )?"
    r"(?:necessary|needed|required)",
    re.I,
)
PLAIN_MARKS = ["requires", "excludes", "leaves open"]


def is_plain(text: str) -> bool:
    return bool(PLAIN.search(text or ""))


def features_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "features": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "feature": {"type": "string"},
                        "a_says": {"type": "string"},
                        "b_says": {"type": "string"},
                    },
                    "required": ["feature", "a_says", "b_says"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["features"],
        "additionalProperties": False,
    }


def elicit_features(
    elicitor: Elicitor,
    term_id: str,
    claim_text: str,
    term_text: str,
    cand_a: tuple[str, str],
    cand_b: tuple[str, str],
) -> pd.DataFrame:
    """The features on which the two proposals disagree, as rows of the features table."""
    template, prompt_id = prompts.load("features")
    prompt = template.substitute(
        claim_text=claim_text, term_text=term_text, text_a=cand_a[1], text_b=cand_b[1]
    )
    result = elicitor.ask(prompt, features_schema())
    rows = result.data["features"][:MAX_FEATURES]
    return pd.DataFrame(
        {
            "term_id": term_id,
            "cand_a": cand_a[0],
            "cand_b": cand_b[0],
            "feature_id": [f"F{i}" for i in range(1, len(rows) + 1)],
            "feature": [r["feature"] for r in rows],
            "a_says": [r["a_says"] for r in rows],
            "b_says": [r["b_says"] for r in rows],
            "model": result.model,
            "prompt_id": prompt_id,
        }
    )


def plain_schema(feature_ids: list[str]) -> dict[str, Any]:
    mark = {
        "type": "object",
        "properties": {
            "feature_id": {"type": "string", "enum": feature_ids},
            "plain_meaning": {"type": "string", "enum": PLAIN_MARKS},
        },
        "required": ["feature_id", "plain_meaning"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "meaning": {"type": "string"},
            "features": {"type": "array", "items": mark},
        },
        "required": ["meaning", "features"],
        "additionalProperties": False,
    }


def elicit_plain_meaning(
    elicitor: Elicitor,
    term_id: str,
    claim_text: str,
    term_text: str,
    other_text: str,
    features: pd.DataFrame,
) -> pd.DataFrame:
    """What the term covers under its plain meaning, from the claim alone: one row.

    The text replaces nothing; `plain_text` appends it to the plain-meaning
    proposal, so the Bayes factor request has content to compare passages with.
    """
    template, prompt_id = prompts.load("plain_meaning")
    listing = "\n".join(f"- {f.feature_id}: {f.feature}" for f in features.itertuples())
    prompt = template.substitute(
        claim_text=claim_text,
        term_text=term_text,
        other_text=other_text,
        features=listing or "- (none listed)",
    )
    result = elicitor.ask(prompt, plain_schema(list(features["feature_id"])))
    marks = {m["feature_id"]: m["plain_meaning"] for m in result.data["features"]}
    return pd.DataFrame(
        [
            {
                "term_id": term_id,
                "meaning": " ".join(result.data["meaning"].split()),
                "feature_marks": "|".join(f"{k}={v}" for k, v in sorted(marks.items())),
                "model": result.model,
                "prompt_id": prompt_id,
            }
        ]
    )


def plain_text(proposal: str, meaning: str) -> str:
    """A plain-meaning proposal with the content a skilled reader gives it."""
    return (
        f"{proposal.rstrip()} Read from the claim alone, a person of ordinary skill "
        f"takes the term to mean: {meaning}"
    )


def feature_listing(features: pd.DataFrame, flip: bool) -> str:
    """The features as prompt lines, with A and B as the agent sees them."""
    lines = []
    for f in features.itertuples():
        first, second = (f.b_says, f.a_says) if flip else (f.a_says, f.b_says)
        lines.append(f"- {f.feature_id}: {f.feature} (A: {first}; B: {second})")
    return "\n".join(lines) if lines else "- (none listed)"


def marked_schema(feature_ids: list[str]) -> dict[str, Any]:
    mark = {
        "type": "object",
        "properties": {
            "feature_id": {"type": "string", "enum": feature_ids},
            "mark": {"type": "string", "enum": MARKS},
        },
        "required": ["feature_id", "mark"],
        "additionalProperties": False,
    }
    item = {
        "passage_id": {"type": "string"},
        "log_bf": {"type": "number"},
        "reason": {"type": "string"},
    }
    required = ["passage_id", "log_bf", "reason"]
    if feature_ids:
        item["marks"] = {"type": "array", "items": mark}
        required.append("marks")
    return {
        "type": "object",
        "properties": {
            "passages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": item,
                    "required": required,
                    "additionalProperties": False,
                },
            }
        },
        "required": ["passages"],
        "additionalProperties": False,
    }


def elicit_marked_bayes_factors(
    elicitor: Elicitor,
    agent: dict[str, Any],
    term_id: str,
    claim_text: str,
    term_text: str,
    cand_a: tuple[str, str],
    cand_b: tuple[str, str],
    passages: pd.DataFrame,
    features: pd.DataFrame,
    flip: bool,
    template_name: str = "bayes_factor_marks",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One agent's log B for every passage in one pair order, and its marks.

    Each pair is asked in both orders and the orders are averaged, because
    which construction comes first moved answers as far as rewording did
    (step 2). The order joins the prompt id ("/ab" or "/ba"), so the two
    orders' measurements are separate rows.
    """
    template, prompt_id = prompts.load(template_name)
    variant = agent.get("prompt_variant", "plain")
    first, second = (cand_b, cand_a) if flip else (cand_a, cand_b)
    listing, ids = passage_listing(passages, agent["order_seed"])
    prompt = template.substitute(
        term_text=term_text,
        claim_text=claim_text,
        text_a=first[1],
        text_b=second[1],
        features=feature_listing(features, flip),
        variant_instruction=VARIANTS[variant],
        passages=listing,
    )
    feature_ids = list(features["feature_id"])
    result = elicitor.ask(prompt, marked_schema(feature_ids))

    scored, marks = {}, []
    for p in result.data["passages"]:
        pid = _resolve_id(p["passage_id"], ids)
        if pid not in ids:
            log.warning("%s on %s: ignored unknown passage id %s", agent["agent_id"], term_id, pid)
            continue
        scored[pid] = float(p["log_bf"])
        for m in p.get("marks", []):
            marks.append({"passage_id": pid, "feature_id": m["feature_id"], "mark": m["mark"]})
    order = "ba" if flip else "ab"
    full_prompt_id = f"{prompt_id}/{variant}/{order}"
    sign = -1.0 if flip else 1.0
    measurements = pd.DataFrame(
        [
            {
                "meas_id": measurement_id(
                    term_id, cand_a[0], cand_b[0], pid, agent["agent_id"], full_prompt_id
                ),
                "term_id": term_id,
                "cand_a": cand_a[0],
                "cand_b": cand_b[0],
                "passage_id": pid,
                "agent_id": agent["agent_id"],
                "model_family": model_family(result.model),
                "model": result.model,
                "prompt_id": full_prompt_id,
                "paraphrase_id": BASE_PARAPHRASE,
                "synonym_branch": NO_BRANCH,
                "p_same": float("nan"),
                "log_bf": sign * scored.get(pid, 0.0),
            }
            for pid in ids
        ]
    )
    marks_df = pd.DataFrame(marks, columns=["passage_id", "feature_id", "mark"]).assign(
        term_id=term_id, agent_id=agent["agent_id"], order=order
    )
    return measurements, marks_df


def example_keys(marks: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    """Each marked passage's example: the majority mark on every disputed feature.

    Returns term_id, passage_id, example_key. Passages with the same key
    under one term describe the same example as far as the dispute goes.
    A feature no agent marked for a passage counts as silent.
    """
    if marks.empty:
        return pd.DataFrame(columns=["term_id", "passage_id", "example_key"])
    keys = ["term_id", "passage_id", "feature_id"]
    counts = marks.groupby([*keys, "mark"]).size().rename("n").reset_index()
    best = counts[counts["n"] == counts.groupby(keys)["n"].transform("max")]
    tied = best.groupby(keys)["mark"].transform("size") > 1
    best = best.assign(mark=best["mark"].where(~tied, TIE_MARK)).drop_duplicates(keys)
    rows = []
    for (term_id, pid), group in best.groupby(["term_id", "passage_id"], sort=True):
        ids = features.loc[features["term_id"] == term_id, "feature_id"].tolist()
        by_feature = dict(zip(group["feature_id"], group["mark"], strict=True))
        key = "|".join(f"{f}={by_feature.get(f, 'silent')}" for f in ids)
        rows.append({"term_id": term_id, "passage_id": pid, "example_key": key})
    return pd.DataFrame(rows, columns=["term_id", "passage_id", "example_key"])
