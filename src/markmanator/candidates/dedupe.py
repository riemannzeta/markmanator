"""Stage 3b: merge candidates that mean the same thing.

Judges sort a term's candidates into groups of equal scope. Two candidates
merge when a clear majority of judges put them in one group; merged pairs
link into clusters. "Same meaning" is itself contestable, so every pair keeps
its vote share, and a cluster records the weakest link that holds it
together.
"""

from __future__ import annotations

import random
from itertools import combinations
from typing import Any

import pandas as pd

from markmanator import prompts
from markmanator.scoring.backends import Elicitor

# Earlier sources represent a cluster: a party's own words, then plain
# meaning, then a neutral judge's, then the axes.
SOURCE_RANK = {"party_a": 0, "party_b": 1, "plain_meaning": 2, "generated": 3}


def group_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "groups": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "members": {"type": "array", "items": {"type": "string", "enum": ids}},
                        "reason": {"type": "string"},
                    },
                    "required": ["members", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["groups"],
        "additionalProperties": False,
    }


def short_ids(candidates: pd.DataFrame) -> dict[str, str]:
    """Prompt labels c01, c02, ... for a term's candidates, in table order."""
    return {cid: f"c{i:02d}" for i, cid in enumerate(candidates["cand_id"], start=1)}


def judge_groups(
    elicitor: Elicitor,
    judge: int,
    claim_text: str,
    term_text: str,
    candidates: pd.DataFrame,
) -> list[list[str]]:
    """One judge's partition of the candidates, as lists of cand_ids.

    Each judge sees the candidates in its own order. A candidate the judge
    leaves out stands alone.
    """
    template, _ = prompts.load("dedupe")
    labels = short_ids(candidates)
    back = {v: k for k, v in labels.items()}
    rows = list(candidates[["cand_id", "text"]].itertuples(index=False))
    random.Random(f"{judge}|{candidates['term_id'].iloc[0]}").shuffle(rows)
    listing = "\n".join(f"- [{labels[cid]}] {text}" for cid, text in rows)
    prompt = template.substitute(claim_text=claim_text, term_text=term_text, candidates=listing)
    data = elicitor.ask(prompt, group_schema(sorted(back))).data
    groups, placed = [], set()
    for g in data["groups"]:
        members = [back[m] for m in dict.fromkeys(g["members"]) if m in back and m not in placed]
        placed.update(back[m] for m in g["members"] if m in back)
        if members:
            groups.append(members)
    groups += [[cid] for cid in candidates["cand_id"] if cid not in placed]
    return groups


def pair_votes(
    term_id: str, cand_ids: list[str], partitions: list[list[list[str]]]
) -> pd.DataFrame:
    """For every pair, how many judges grouped the two together."""
    together = {pair: 0 for pair in combinations(sorted(cand_ids), 2)}
    for partition in partitions:
        for group in partition:
            for pair in combinations(sorted(group), 2):
                if pair in together:
                    together[pair] += 1
    return pd.DataFrame(
        [
            {"term_id": term_id, "cand_1": a, "cand_2": b, "votes": n, "judges": len(partitions)}
            for (a, b), n in together.items()
        ],
        columns=["term_id", "cand_1", "cand_2", "votes", "judges"],
    )


def cluster(candidates: pd.DataFrame, votes: pd.DataFrame, majority: float) -> pd.DataFrame:
    """Assign `cluster_id`: linked pairs are those a share of judges above `majority` merged.

    The cluster's id is its representative's cand_id: the member with the
    earliest source (`SOURCE_RANK`), then the earliest in table order.
    `cluster_min_share` is the lowest vote share among the links that hold a
    multi-member cluster together.
    """
    ids = list(candidates["cand_id"])
    parent = {c: c for c in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    links = votes[(votes["votes"] / votes["judges"]) > majority]
    for a, b in zip(links["cand_1"], links["cand_2"], strict=True):
        parent[find(a)] = find(b)
    out = candidates.copy()
    out["_root"] = [find(c) for c in ids]
    out["_rank"] = [(SOURCE_RANK.get(s, 9), i) for i, s in enumerate(out["source"])]
    rep = out.sort_values("_rank").groupby("_root")["cand_id"].first()
    out["cluster_id"] = out["_root"].map(rep)
    share = links.assign(share=links["votes"] / links["judges"])
    share["cluster_id"] = share["cand_1"].map(
        dict(zip(out["cand_id"], out["cluster_id"], strict=True))
    )
    weakest = share.groupby("cluster_id")["share"].min()
    out["cluster_min_share"] = out["cluster_id"].map(weakest)
    out["representative"] = out["cand_id"] == out["cluster_id"]
    return out.drop(columns=["_root", "_rank"])
