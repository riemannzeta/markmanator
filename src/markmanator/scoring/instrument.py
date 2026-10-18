"""Test the instrument against answers known without rulings. Step 2 of the rebuild plan.

Each test edits a real pilot specification, or the request around it, so the
right answer is known in advance, then asks Phase 2's Bayes factor prompt
again through the configured backend (Follow-up 8):

- planted definitions: a new paragraph says 'As used herein, the term "X"
  means C', with C one party's proposal. Log B on that paragraph should
  approach the scale's +-9 toward C. Two edited specifications plant every
  term's definition, alternating sides, so each term is defined both ways;
  terms with the same two proposals share a side.
- repeated examples: the patent's most discriminating embodiment paragraphs
  appear 3 and 10 times. Agents score each copy, so the copies' total shows
  how repetition adds up: about 1 times the single copy's log B if agents
  discount restatement, about k times if they score each copy afresh.
- framing swaps: discriminating embodiment paragraphs are recast as
  statements about the present invention. Log B should move further toward
  the side the example favored, and the channel vote should follow.
- invariance: the same prompts with a new passage order, and with each pair
  shown reversed. Each should land no farther from Phase 2 than Phase 3's
  identical-prompt replicate, and lean toward neither side, by the test
  `backend-check` uses.
- prior anchors: for terms both parties agreed on, the prior over the agreed
  construction and a standing "some other construction" should favor the
  agreed one.

Rewording (Phase 3), the menu and the reference design were measured on
stored data already and are not asked again.

Baselines come from Phase 3's replicate, not from Phase 2: the tests pick
passages by their Phase 2 log B, so measuring the baseline on the same answers
would inflate it by selection.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from markmanator.ingest.grant import Grant, grant_passages, parse_grant
from markmanator.scoring.backend_check import compare
from markmanator.scoring.bayes_factor import elicit_bayes_factors, pair_flipped
from markmanator.scoring.pilot import (
    ResponseStore,
    _complete,
    _run,
    choose_claim,
    known_patents,
    resolve_patent,
)
from markmanator.scoring.prior import elicit_prior
from markmanator.segment.channels import elicit_channels

log = logging.getLogger(__name__)

DEFAULT_PATENTS = ["7975241"]
CONDITIONS = ["plant-1", "plant-2", "repeat-3", "repeat-10", "swap", "order", "flip"]
PREFIX = "inst-"  # paraphrase_id of a condition's measurement rows: inst-<condition>
REPEATED = 4  # embodiment paragraphs repeated in the repeat conditions
SWAPPED = 6  # embodiment paragraphs recast in the swap condition
MIN_LEAN = 0.3  # |mean log B| an example needs in Phase 2 to be chosen
ORDER_SHIFT = 7919  # added to each agent's seed for the new passage order
DEFINITION = 4.6  # log B of "about 100 times as likely" on the prompt's scale
# The standing option every rebuilt menu carries (rebuild plan, answer 1).
OTHER_TEXT = "Some other construction than those listed."

_PLAIN = re.compile(r"^\W*(its\s+|the\s+)?plain\s+and\s+ordinary\s+meaning\W*$", re.I)
_EMBODIMENT = re.compile(
    r"^(in|according to)\s+(one|another|some|certain|an|a|other|various|alternative|"
    r"further|the|this|yet another)\b[^,.]{0,60}?\b(embodiments?|implementations?|"
    r"examples?)\b(\s+of\s+the\s+(present\s+)?invention)?,?\s*",
    re.I,
)
INVENTION_LEAD = "The present invention includes the following. "


# ---------------------------------------------------------------------------
# Editing a specification


@dataclass
class Edited:
    """One condition's passages for one patent, and the passages it added or changed."""

    condition: str
    passages: pd.DataFrame
    probes: list[dict[str, Any]] = field(default_factory=list)


def _new_ids(passages: pd.DataFrame, patent: str, n: int) -> list[str]:
    """Paragraph ids after the patent's last, in its own format."""
    nums = passages["passage_id"].str.extract(r":p(\d+)[a-z]?$")[0].dropna()
    width = max((len(x) for x in nums), default=4)
    last = max((int(x) for x in nums), default=0)
    return [f"{patent}:p{last + i:0{width}d}" for i in range(1, n + 1)]


def _spec_heading(passages: pd.DataFrame) -> str:
    spec = passages[passages["section"].fillna("") != "CLAIMS"]
    return str(spec["section"].iloc[-1]) if len(spec) else ""


def _insert(passages: pd.DataFrame, rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Rows added after the last spec paragraph, ahead of the claims."""
    claims = passages["section"].fillna("") == "CLAIMS"
    added = pd.DataFrame(rows).assign(
        patent_no=passages["patent_no"].iloc[0],
        channel=pd.Series([None] * len(rows), dtype="string"),
        channel_agreement=float("nan"),
    )[passages.columns]
    return pd.concat([passages[~claims], added, passages[claims]], ignore_index=True)


_ARGUED = re.compile(r"\b(contends?|construed|set forth|as above)\b", re.I)
_QUOTES = '"\u201c\u201d'


def definition_sentence(term: str, construction: str) -> str | None:
    """A lexicographer's sentence giving the term this construction.

    A proposal of plain meaning becomes an express statement of plain meaning;
    a proposal that argues instead of stating a meaning gets no sentence.
    """
    text = re.sub(r"[\s.;]+$", "", construction.strip())
    if re.match(r"^\W*(its\s+|the\s+)?plain\s+and\s+ordinary\s+meaning\b", text, re.I):
        return f'As used herein, the term "{term}" has its plain and ordinary meaning.'
    if _ARGUED.search(text):
        return None
    if text[:1] in _QUOTES and text[-1:] in _QUOTES and not any(q in text[1:-1] for q in _QUOTES):
        text = text[1:-1].strip()
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        text = text[0].lower() + text[1:]
    return f'As used herein, the term "{term}" means {text}.'


def plantable(plan: pd.DataFrame) -> pd.DataFrame:
    """Terms whose proposals both give a definition sentence."""
    ok = [
        definition_sentence(t.term, t.text_a) is not None
        and definition_sentence(t.term, t.text_b) is not None
        for t in plan.itertuples()
    ]
    return plan[ok]


def bare_term(term: str) -> str:
    """The term as a definition names it: bracketed claim context and stray quotes dropped."""
    text = re.sub(r"\[[^\]]*\]", " ", term)
    text = text.strip(" " + _QUOTES)
    return re.sub(r"\s+", " ", text)


def plant(passages: pd.DataFrame, plan: pd.DataFrame, condition: str, first: str) -> Edited:
    """Each plantable term's definition, as one party proposed it; sides alternate from `first`.

    Terms whose parties made the same two proposals ("modify", "modifying",
    "transforming") share a side, so no edited specification defines them
    against each other, and identical sentences appear once.
    """
    plan = plantable(plan)
    groups = list(dict.fromkeys(zip(plan["text_a"], plan["text_b"], strict=True)))
    other = "b" if first == "a" else "a"
    sentences: dict[str, list[tuple[str, str]]] = {}
    for t in plan.itertuples():
        side = first if groups.index((t.text_a, t.text_b)) % 2 == 0 else other
        text = definition_sentence(bare_term(t.term), t.text_a if side == "a" else t.text_b)
        sentences.setdefault(text, []).append((t.term_id, side))
    ids = _new_ids(passages, str(passages["patent_no"].iloc[0]), len(sentences))
    heading = _spec_heading(passages)
    rows, probes = [], []
    for pid, (text, terms) in zip(ids, sentences.items(), strict=True):
        rows.append({"passage_id": pid, "text": text, "section": heading})
        probes += [
            {
                "condition": condition,
                "kind": "planted",
                "passage_id": pid,
                "term_id": term_id,
                "side": side,
                "source_id": None,
            }
            for term_id, side in terms
        ]
    return Edited(condition, _insert(passages, rows) if rows else passages, probes)


def repeat(passages: pd.DataFrame, sources: list[str], k: int, condition: str) -> Edited:
    """Each source paragraph k times: the original and k - 1 copies."""
    patent = str(passages["patent_no"].iloc[0])
    ids = iter(_new_ids(passages, patent, len(sources) * (k - 1)))
    by_id = passages.set_index("passage_id")
    rows, probes = [], []
    for src in sources:
        probes.append(
            {
                "condition": condition,
                "kind": "copy",
                "passage_id": src,
                "term_id": None,
                "side": None,
                "source_id": src,
            }
        )
        for _ in range(k - 1):
            pid = next(ids)
            rows.append(
                {
                    "passage_id": pid,
                    "text": by_id.loc[src, "text"],
                    "section": by_id.loc[src, "section"],
                }
            )
            probes.append(
                {
                    "condition": condition,
                    "kind": "copy",
                    "passage_id": pid,
                    "term_id": None,
                    "side": None,
                    "source_id": src,
                }
            )
    return Edited(condition, _insert(passages, rows), probes)


def as_invention(text: str) -> str:
    """An example recast as a statement about the present invention."""
    match = _EMBODIMENT.match(text)
    if match:
        rest = text[match.end() :]
        return "In the present invention, " + rest[:1].lower() + rest[1:]
    return INVENTION_LEAD + text


def swap(passages: pd.DataFrame, sources: list[str], condition: str = "swap") -> Edited:
    out = passages.copy()
    hit = out["passage_id"].isin(sources)
    out.loc[hit, "text"] = out.loc[hit, "text"].map(as_invention)
    probes = [
        {
            "condition": condition,
            "kind": "swapped",
            "passage_id": pid,
            "term_id": None,
            "side": None,
            "source_id": pid,
        }
        for pid in sources
    ]
    return Edited(condition, out, probes)


def leaning_examples(
    canonical: pd.DataFrame,
    passages: pd.DataFrame,
    plan: pd.DataFrame,
    n: int,
    keep: Callable[[str], bool] | None = None,
) -> list[str]:
    """Up to n embodiment paragraphs that lean in Phase 2, spread over the terms.

    Each term in turn contributes its most leaning example not yet chosen;
    the rest go by lean. Lean is the agents' mean log B on the term.
    """
    emb_rows = passages[passages["channel"] == "embodiment"]
    if keep is not None:
        emb_rows = emb_rows[emb_rows["text"].map(keep)]
    emb = set(emb_rows["passage_id"])
    m = canonical[canonical["term_id"].isin(plan["term_id"]) & canonical["passage_id"].isin(emb)]
    lean = m.groupby(["term_id", "passage_id"])["log_bf"].mean().abs()
    lean = lean[lean >= MIN_LEAN].sort_values(ascending=False, kind="stable")
    chosen: list[str] = []
    for term in plan["term_id"]:
        if term not in lean.index.get_level_values(0):
            continue
        for pid in lean.loc[term].index:
            if pid not in chosen:
                chosen.append(pid)
                break
        if len(chosen) == n:
            return chosen
    for _, pid in lean.index:
        if len(chosen) == n:
            break
        if pid not in chosen:
            chosen.append(pid)
    return chosen


def edits(
    passages: pd.DataFrame, plan: pd.DataFrame, canonical: pd.DataFrame, tagged: pd.DataFrame
) -> dict[str, Edited]:
    """Every condition's passages for one patent. `tagged` holds Phase 2's channels."""
    repeated = leaning_examples(canonical, tagged, plan, REPEATED)
    # An example that already speaks of the invention has nothing to swap.
    swapped = leaning_examples(
        canonical, tagged, plan, SWAPPED, keep=lambda text: "invention" not in text.lower()
    )
    return {
        "plant-1": plant(passages, plan, "plant-1", "a"),
        "plant-2": plant(passages, plan, "plant-2", "b"),
        "repeat-3": repeat(passages, repeated, 3, "repeat-3"),
        "repeat-10": repeat(passages, repeated, 10, "repeat-10"),
        "swap": swap(passages, swapped),
        "order": Edited("order", passages),
        "flip": Edited("flip", passages),
    }


# ---------------------------------------------------------------------------
# Asking


class RequestCap(RuntimeError):
    """The run asked as many new requests as it was allowed; a rerun resumes."""


@dataclass
class Capped:
    """An elicitor that asks at most `limit` requests, so a run can be paced."""

    elicitor: Any
    limit: int
    asked: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def model(self) -> str:
        return self.elicitor.model

    @property
    def effort(self) -> str:
        return getattr(self.elicitor, "effort", "")

    def ask(self, prompt: str, schema: dict[str, Any]):
        with self._lock:
            if self.asked >= self.limit:
                raise RequestCap(f"asked {self.limit} request(s), this run's cap")
            self.asked += 1
        return self.elicitor.ask(prompt, schema)


@dataclass
class InstrumentRun:
    raw: pd.DataFrame  # every passage's log B, zeros included
    passages: pd.DataFrame  # what each condition showed, with a condition column
    probes: pd.DataFrame
    channel_votes: pd.DataFrame
    failures: pd.DataFrame

    @property
    def measurements(self) -> pd.DataFrame:
        if self.raw.empty:
            return self.raw
        parts = [_complete(g) for _, g in self.raw.groupby("paraphrase_id", sort=True)]
        return pd.concat(parts, ignore_index=True)


def score(
    plan: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    grant_path: Callable[[str], Path | None],
    canonical: pd.DataFrame,
    tagged: pd.DataFrame,
    channels: dict[str, str],
    conditions: list[str] | None = None,
    workers: int = 5,
) -> InstrumentRun:
    """Every condition's Bayes factors for the planned terms, plus channel votes.

    One queue per (patent, condition, agent), so each request after the first
    reads that condition's passages from the cache.
    """
    conditions = conditions or CONDITIONS
    edited = {
        p: edits(
            grant_passages(parse_grant(grant_path(p), p)),
            plan[plan["patent_no"] == p],
            canonical,
            tagged,
        )
        for p in sorted(plan["patent_no"].unique())
    }

    def queue(patent: str, condition: str, agent: dict[str, Any]) -> tuple[list, list]:
        ed = edited[patent][condition]
        rows, failed = [], []
        for t in plan[plan["patent_no"] == patent].itertuples():
            kw: dict[str, Any] = {}
            if condition == "order":
                kw["passage_seed"] = agent["order_seed"] + ORDER_SHIFT
            if condition == "flip":
                kw["flip"] = not pair_flipped(agent, t.term_id, t.cand_a, t.cand_b)
            try:
                rows.append(
                    elicit_bayes_factors(
                        store.view("bayes_factor", agent["agent_id"]),
                        agent,
                        t.term_id,
                        t.claim_text,
                        t.term,
                        (t.cand_a, t.text_a),
                        (t.cand_b, t.text_b),
                        ed.passages,
                        paraphrase_id=PREFIX + condition,
                        **kw,
                    )
                )
            except Exception as exc:  # one failure leaves the queue running
                label = f"bf|{condition}|{agent['agent_id']}|{t.term_id}"
                failed.append({"job": label, "error": f"{type(exc).__name__}: {exc}"})
                log.warning("%s failed: %s", label, exc)
        return rows, failed

    def votes(patent: str, condition: str, agent: dict[str, Any]) -> pd.DataFrame:
        ed = edited[patent][condition]
        ids = [p["passage_id"] for p in ed.probes]
        subset = ed.passages[ed.passages["passage_id"].isin(ids)]
        out = elicit_channels(store.view("channel", agent["agent_id"]), agent, subset, channels)
        return out.assign(condition=condition)

    jobs = [
        (f"bf|{patent}|{c}|{a['agent_id']}", lambda p=patent, c=c, a=a: queue(p, c, a))
        for patent in edited
        for c in conditions
        for a in agents
    ]
    jobs += [
        (f"channel|{patent}|{c}|{a['agent_id']}", lambda p=patent, c=c, a=a: votes(p, c, a))
        for patent in edited
        for c in conditions
        if c in ("plant-1", "plant-2", "swap") and edited[patent][c].probes
        for a in agents
    ]
    results, failures = _run(jobs, workers)
    results = dict(sorted(results.items()))
    frames = [df for k, v in results.items() if k.startswith("bf|") for df in v[0]]
    failures += [f for k, v in results.items() if k.startswith("bf|") for f in v[1]]
    vote_frames = [v for k, v in results.items() if k.startswith("channel|")]
    shown = pd.concat(
        [
            ed.passages.assign(condition=c)
            for p in edited
            for c, ed in edited[p].items()
            if c in conditions
        ],
        ignore_index=True,
    )
    probes = pd.DataFrame(
        [
            pr | {"patent_no": p}
            for p in edited
            for c, ed in edited[p].items()
            if c in conditions
            for pr in ed.probes
        ]
    )
    return InstrumentRun(
        raw=pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(),
        passages=shown,
        probes=probes,
        channel_votes=pd.concat(vote_frames, ignore_index=True) if vote_frames else pd.DataFrame(),
        failures=pd.DataFrame(failures),
    )


def request_count(plan: pd.DataFrame, n_agents: int, conditions: list[str] | None = None) -> int:
    conditions = conditions or CONDITIONS
    votes = sum(c in ("plant-1", "plant-2", "swap") for c in conditions)
    return n_agents * (len(plan) * len(conditions) + plan["patent_no"].nunique() * votes)


# ---------------------------------------------------------------------------
# Prior anchors


def anchor_terms(
    terms: pd.DataFrame,
    cases: pd.DataFrame,
    grant_path: Callable[[str], Path | None],
    case_patents: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    """Terms both parties agreed on in the final statement, with the claim to show."""
    grants: dict[str, Grant | None] = {}

    def grant(n: str) -> Grant | None:
        if n not in grants:
            path = grant_path(n)
            grants[n] = parse_grant(path, n) if path else None
        return grants[n]

    agreed = terms[
        terms["in_final_statement"]
        & ~terms["disputed"]
        & (terms["term_source"] == "statement")
        & terms["agreed_construction"].fillna("").str.strip().ne("")
    ]
    rows = []
    for case_id, group in agreed.groupby("case_id", sort=True):
        case = cases.set_index("case_id").loc[case_id]
        known = known_patents(
            case, terms[terms["case_id"] == case_id], (case_patents or {}).get(case_id, [])
        )
        for t in group.itertuples():
            patent = resolve_patent(t.patents, known) or (known[0] if len(known) == 1 else None)
            g = grant(patent) if patent else None
            if g is None:
                continue
            claim_no = choose_claim(g, t.claims or "", t.claim_text)
            rows.append(
                {
                    "term_id": t.term_id,
                    "case_id": case_id,
                    "term": t.claim_text,
                    "patent_no": patent,
                    "claim_no": claim_no,
                    "claim_text": g.claim(claim_no),
                    "agreed": t.agreed_construction.strip(),
                    "plain": bool(_PLAIN.match(t.agreed_construction)),
                }
            )
    return pd.DataFrame(rows)


def anchor_candidates(term_id: str, agreed: str) -> pd.DataFrame:
    """The agreed construction and the standing option, under neutral ids."""
    return pd.DataFrame(
        {"cand_id": [f"{term_id}:agreed", f"{term_id}:other"], "text": [agreed, OTHER_TEXT]}
    )


def score_anchors(
    anchors: pd.DataFrame,
    store: ResponseStore,
    agents: list[dict[str, Any]],
    workers: int = 8,
    floor: float = 1e-4,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Each agent's ordinary-usage prior over the agreed construction and the standing option."""
    jobs = []
    for t in anchors.itertuples():
        cands = anchor_candidates(t.term_id, t.agreed)
        for agent in agents:

            def job(t=t, cands=cands, agent=agent):
                return elicit_prior(
                    store.view("prior_ordinary", agent["agent_id"]),
                    agent,
                    t.term_id,
                    t.claim_text,
                    t.term,
                    cands,
                    source="ordinary",
                    floor=floor,
                )

            jobs.append((f"anchor|{agent['agent_id']}|{t.term_id}", job))
    results, failures = _run(jobs, workers)
    results = dict(sorted(results.items()))
    priors = pd.concat(results.values(), ignore_index=True) if results else pd.DataFrame()
    return priors, pd.DataFrame(failures)


# ---------------------------------------------------------------------------
# Reading the results


def _boot_mean(x: np.ndarray, n_boot: int = 4000, seed: int = 0) -> dict[str, float]:
    if len(x) == 0:
        return {"mean": float("nan"), "low": float("nan"), "high": float("nan"), "n": 0}
    rng = np.random.default_rng(seed)
    boot = x[rng.integers(0, len(x), size=(n_boot, len(x)))].mean(1)
    lo, hi = np.quantile(boot, [0.025, 0.975])
    return {"mean": float(x.mean()), "low": float(lo), "high": float(hi), "n": int(len(x))}


def _value(frame: pd.DataFrame, keys: list[str]) -> pd.Series:
    return frame.groupby(keys)["log_bf"].sum()


def planted_table(raw: pd.DataFrame, probes: pd.DataFrame) -> pd.DataFrame:
    """Log B on each planted definition, signed so that + favors the defined side."""
    pl = probes[probes["kind"] == "planted"]
    rows = raw.assign(condition=raw["paraphrase_id"].str.removeprefix(PREFIX)).merge(
        pl[["condition", "passage_id", "term_id", "side"]],
        on=["condition", "passage_id", "term_id"],
    )
    rows["toward"] = np.where(rows["side"] == "a", rows["log_bf"], -rows["log_bf"])
    return rows[["term_id", "agent_id", "condition", "passage_id", "side", "log_bf", "toward"]]


def repeat_table(
    raw: pd.DataFrame, probes: pd.DataFrame, replicate: pd.DataFrame, condition: str
) -> pd.DataFrame:
    """Each (term, example): the copies' total log B against the replicate's single copy.

    Agents' values are averaged first; only examples that lean on the term in
    the replicate by at least MIN_LEAN are kept, so the ratio has a stable base.
    """
    pr = probes[(probes["kind"] == "copy") & (probes["condition"] == condition)]
    run = raw[raw["paraphrase_id"] == PREFIX + condition].merge(
        pr[["passage_id", "source_id"]], on="passage_id"
    )
    total = run.groupby(["term_id", "source_id", "agent_id"])["log_bf"].sum()
    terms = run["term_id"].unique()
    rep = replicate[
        replicate["term_id"].isin(terms) & replicate["passage_id"].isin(pr["source_id"])
    ]
    single = _value(
        rep.rename(columns={"passage_id": "source_id"}), ["term_id", "source_id", "agent_id"]
    )
    both = pd.DataFrame({"total": total, "single": single}).fillna({"single": 0.0}).dropna()
    per = both.groupby(level=["term_id", "source_id"]).mean()
    per = per[per["single"].abs() >= MIN_LEAN]
    per["ratio"] = per["total"] / per["single"]
    per["copies"] = int(condition.split("-")[1])
    return per.reset_index()


def swap_table(
    raw: pd.DataFrame, probes: pd.DataFrame, canonical: pd.DataFrame, replicate: pd.DataFrame
) -> pd.DataFrame:
    """Each (term, example, agent): log B after the swap against the replicate's, signed by
    the example's Phase 2 lean, so a positive shift moves toward the side it favored."""
    ids = probes.loc[probes["kind"] == "swapped", "passage_id"]
    run = raw[(raw["paraphrase_id"] == PREFIX + "swap") & raw["passage_id"].isin(ids)]
    keys = ["term_id", "passage_id", "agent_id"]
    swapped = run.set_index(keys)["log_bf"]
    rep = _value(replicate[replicate["passage_id"].isin(ids)], keys).reindex(swapped.index)
    lean = (
        canonical[canonical["passage_id"].isin(ids)]
        .groupby(["term_id", "passage_id"])["log_bf"]
        .mean()
    )
    out = pd.DataFrame({"swapped": swapped, "replicate": rep.fillna(0.0)}).reset_index()
    out = out.merge(lean.rename("lean").reset_index(), on=["term_id", "passage_id"])
    out = out[out["lean"].abs() >= MIN_LEAN]
    out["shift"] = np.sign(out["lean"]) * (out["swapped"] - out["replicate"])
    return out


def anchor_table(priors: pd.DataFrame, anchors: pd.DataFrame) -> pd.DataFrame:
    agreed = priors[priors["cand_id"].str.endswith(":agreed")]
    p = agreed.assign(p=np.exp(agreed["log_prior"])).groupby("term_id")["p"].mean()
    return anchors.merge(p.rename("p_agreed").reset_index(), on="term_id")


def summarize(
    run: InstrumentRun,
    canonical: pd.DataFrame,
    replicate: pd.DataFrame,
    plan: pd.DataFrame,
    anchors: pd.DataFrame | None = None,
    anchor_priors: pd.DataFrame | None = None,
    phase2_votes: pd.DataFrame | None = None,
) -> tuple[dict[str, Any], dict[str, pd.DataFrame]]:
    """Each test's result, with what a sound instrument would show, and its tables.

    `phase2_votes` holds Phase 2's channel votes, for the swapped examples'
    votes before the swap.
    """
    out: dict[str, Any] = {}
    tables: dict[str, pd.DataFrame] = {}
    raw, probes = run.raw, run.probes
    if raw.empty:
        return out, tables
    done = set(raw["paraphrase_id"].str.removeprefix(PREFIX))

    if done & {"plant-1", "plant-2"}:
        t = planted_table(raw, probes)
        strongest = (
            canonical[canonical["term_id"].isin(t["term_id"])]
            .groupby("term_id")["log_bf"]
            .apply(lambda s: s.abs().max())
        )
        votes = _probe_votes(run, "planted")
        out["planted"] = {
            "expect": f"median log B toward the defined side near 9, at least {DEFINITION}",
            "responses": len(t),
            "median_toward": round(float(t["toward"].median()), 2),
            "share_at_least_4.6": round(float((t["toward"] >= DEFINITION).mean()), 3),
            "share_right_side": round(float((t["toward"] > 0).mean()), 3),
            "median_strongest_phase2_passage": round(float(strongest.median()), 2),
            "share_voted_definition": votes.get("definition", float("nan")),
        }
        tables["planted"] = t

    reps = [c for c in ("repeat-3", "repeat-10") if c in done]
    if reps:
        t = pd.concat([repeat_table(raw, probes, replicate, c) for c in reps], ignore_index=True)
        out["repeated"] = {
            "expect": "copies' total about 1 times one copy's log B; k times means each copy adds",
            **{
                f"{k}_copies": {
                    "examples": int(len(g)),
                    "median_ratio": round(float(g["ratio"].median()), 2),
                    "quartiles": [round(float(q), 2) for q in g["ratio"].quantile([0.25, 0.75])],
                }
                for k, g in t.groupby("copies")
            },
        }
        tables["repeated"] = t

    if "swap" in done:
        t = swap_table(raw, probes, canonical, replicate)
        votes = _probe_votes(run, "swapped")
        ids = probes.loc[probes["kind"] == "swapped", "passage_id"]
        before = (
            _share(phase2_votes, ids, "present_invention")
            if phase2_votes is not None
            else float("nan")
        )
        out["swapped"] = {
            "expect": "positive shift toward the side the example favored; votes move to "
            "present_invention",
            "shift_nats": {k: round(v, 3) for k, v in _boot_mean(t["shift"].to_numpy()).items()},
            "share_voted_present_invention": votes.get("present_invention", float("nan")),
            "phase2_share_present_invention": before,
        }
        tables["swapped"] = t

    for cond in ("order", "flip"):
        if cond not in done:
            continue
        new = raw[raw["paraphrase_id"] == PREFIX + cond]
        answered = sorted(set(zip(new["term_id"], new["agent_id"], strict=True)))
        verdict, table = compare(canonical, replicate, new, answered)
        out[cond] = {
            "expect": "spread and bias pass, as an equivalent rerun would",
            "passed": verdict["passed"],
            "spread": verdict["spread"],
            "bias_nats": verdict["bias_nats"],
            "responses": verdict["responses"],
        }
        tables[cond] = table

    if anchors is not None and anchor_priors is not None and not anchor_priors.empty:
        t = anchor_table(anchor_priors, anchors)
        out["anchors"] = {
            "expect": "median prior on the agreed construction at least 0.8",
            "terms": len(t),
            "median_p_agreed": round(float(t["p_agreed"].median()), 3),
            "share_below_half": round(float((t["p_agreed"] < 0.5).mean()), 3),
            "median_p_agreed_plain": round(float(t.loc[t["plain"], "p_agreed"].median()), 3)
            if t["plain"].any()
            else None,
            "median_p_agreed_specific": round(float(t.loc[~t["plain"], "p_agreed"].median()), 3)
            if (~t["plain"]).any()
            else None,
        }
        tables["anchors"] = t
    return out, tables


def _probe_votes(run: InstrumentRun, kind: str) -> dict[str, float]:
    v = run.channel_votes
    if v.empty:
        return {}
    pr = run.probes[run.probes["kind"] == kind][["condition", "passage_id"]]
    v = v.merge(pr, on=["condition", "passage_id"])
    return {k: round(float(x), 3) for k, x in v["channel"].value_counts(normalize=True).items()}


def _share(votes: pd.DataFrame, ids: pd.Series, channel: str) -> float:
    v = votes[votes["passage_id"].isin(ids)]
    return round(float((v["channel"] == channel).mean()), 3) if len(v) else float("nan")
