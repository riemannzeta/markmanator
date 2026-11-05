"""Departures study, step 2: three judges code each order's grounds.

Run from the repo root (Max plan through Claude Code):
  uv run python analysis/departures/code_grounds.py [--limit N] [--offline]
Reads sample.parquet from step 1; writes codes.parquet beside it. Responses are
cached under data/departures/responses in the repo (packed to the shared
folder afterwards). The design is fixed in docs/rule_departures_plan.md.
"""
from __future__ import annotations

import argparse
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from markmanator.scoring.backends import make_elicitor
from markmanator.scoring.pilot import ResponseStore

OUT = Path("/mnt/project-files/markmanator/analysis/departures")
RESP = Path("data/departures/responses")
JUDGES = ["judge-a", "judge-b", "judge-c"]
MIN_EXCERPT = 500

GROUNDS = {
    "definition": "express definition or lexicography in the specification",
    "spec_disavowal": "clear disclaimer or disavowal in the specification, including \"present invention\" or \"the invention is\" statements treated as limiting",
    "spec_context": "the specification read as a whole, consistent usage, or the embodiments, short of a disavowal",
    "prosecution_disclaimer": "prosecution or IPR disclaimer, or an amendment made to overcome prior art",
    "prosecution_other": "other prosecution or IPR statements, short of a disclaimer",
    "claim_language": "the claim's own words, other claims, claim differentiation, antecedent basis or grammar",
    "prior_construction": "an earlier construction of the same or a related patent by a court or the Patent Trial and Appeal Board",
    "extrinsic": "dictionaries, treatises, expert testimony or technical usage",
    "validity": "an indefiniteness or 35 U.S.C. § 112(f) (means-plus-function) finding drove the ruling",
    "concession": "a party's concession, agreement or position taken at the hearing",
    "jury_clarity": "the court construed the term to resolve a dispute over scope or to help the jury, with no further intrinsic ground",
    "other": "any other ground",
}

PROMPT = """You are coding a district court's claim construction order for a research study. Read the court's discussion of one disputed claim term and record what the court decided and why. Report only what the order says; do not judge whether the court was right.

Court: {court}. Judge: {judge}.

Disputed term: "{term}"

Claim language (may be partial): {claim}

Proposal 1: {p1}

Proposal 2: {p2}

The court's construction, as extracted from the order: {ruling}

The order's discussion of the term ({span}):
<order>
{excerpt}
</order>

Grounds a court may rely on:
{grounds}

Answer these:
1. side_adopted: which proposal did the court adopt, in substance? "proposal_1", "proposal_2", "neither" (the court wrote its own construction that matches neither proposal's scope), or "unclear" (the excerpt does not show it).
2. narrowed: did the court adopt a construction narrower than the term's plain and ordinary meaning? "yes", "no" or "unclear".
3. grounds_relied: every ground the court relied on for its construction.
4. primary_ground: the one ground that carried the decision.
5. rejected: grounds that the losing side urged and the court considered and rejected (empty if none).
6. quote: up to 40 words quoted from the order that best show the primary ground.
7. note: one sentence on how the court reasoned."""


def schema() -> dict:
    g = list(GROUNDS)
    return {
        "type": "object",
        "properties": {
            "side_adopted": {"type": "string", "enum": ["proposal_1", "proposal_2", "neither", "unclear"]},
            "narrowed": {"type": "string", "enum": ["yes", "no", "unclear"]},
            "grounds_relied": {"type": "array", "items": {"type": "string", "enum": g}},
            "primary_ground": {"type": "string", "enum": g},
            "rejected": {"type": "array", "items": {"type": "string", "enum": g}},
            "quote": {"type": "string"},
            "note": {"type": "string"},
        },
        "required": ["side_adopted", "narrowed", "grounds_relied", "primary_ground", "rejected", "quote", "note"],
        "additionalProperties": False,
    }


def prompt_for(r: pd.Series, judge: str) -> tuple[str, bool]:
    """The judge's prompt. Each judge sees the grounds in its own order, and
    the two proposals in an order fixed per judge and term (flipped = plaintiff second)."""
    rng = random.Random(f"{judge}|{r.term_id}")
    items = list(GROUNDS.items())
    rng.shuffle(items)
    flipped = rng.random() < 0.5
    p1, p2 = (r.defendant, r.plaintiff) if flipped else (r.plaintiff, r.defendant)
    text = PROMPT.format(
        court={"cand": "N.D. Cal.", "txed": "E.D. Tex.", "txwd": "W.D. Tex.", "ded": "D. Del."}.get(r.court, r.court),
        judge=r.judge or "unknown", term=r.term, claim=(r.claim_text or "not available")[:1500],
        p1=p1, p2=p2, ruling=r.ruling, span=r.excerpt_span, excerpt=r.excerpt,
        grounds="\n".join(f"- {k}: {v}" for k, v in items),
    )
    return text, flipped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--full", action="store_true", help="code sample_full.parquet (whole orders) into codes_full.parquet")
    args = ap.parse_args()

    df = pd.read_parquet(OUT / ("sample_full.parquet" if args.full else "sample.parquet"))
    skipped = df[df.excerpt_chars < MIN_EXCERPT]
    df = df[df.excerpt_chars >= MIN_EXCERPT].reset_index(drop=True)
    if args.limit:
        df = df.head(args.limit)
    cfg = {"backend": "claude_code", "model": "claude-opus-5-5", "effort": "medium", "max_tokens": 16000,
           "plan_ceiling": 0.9, "overage_budget_usd": 0.0}
    el = None if args.offline else make_elicitor(cfg)
    store = ResponseStore(el, RESP, model=cfg["model"], effort=cfg["effort"], offline=args.offline)
    sch = schema()

    def job(r, judge):
        text, flipped = prompt_for(r, judge)
        res = store.view("departures_full" if args.full else "departures", judge).ask(text, sch)
        d = dict(res.data)
        side = d["side_adopted"]
        if side in ("proposal_1", "proposal_2"):
            first = "defendant" if flipped else "plaintiff"
            second = "plaintiff" if flipped else "defendant"
            side = first if side == "proposal_1" else second
        d.update(term_id=r.term_id, judge_id=judge, side=side, model=res.model)
        return d

    rows, fails = [], []
    with ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(job, r, j): (r.term_id, j) for r in df.itertuples() for j in JUDGES}
        for f in as_completed(futs):
            try:
                rows.append(f.result())
            except Exception as e:  # noqa: BLE001
                fails.append((*futs[f], repr(e)[:200]))
    codes = pd.DataFrame(rows)
    codes.to_parquet(OUT / ("codes_full.parquet" if args.full else "codes.parquet"), index=False)
    print(f"coded {len(codes)} judgments on {codes.term_id.nunique()} terms; asked {store.asked}, served {store.served}")
    print(f"skipped (no text layer): {list(skipped.term_id)}")
    for f in fails[:10]:
        print("FAIL", f)
    print(f"failures: {len(fails)}")


if __name__ == "__main__":
    main()
