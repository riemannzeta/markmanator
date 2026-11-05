"""Departures study, step 1: the sample and the order excerpts. No model calls.

Run from the repo root: uv run python analysis/departures/build_sample.py
Writes /mnt/project-files/markmanator/analysis/departures/sample.parquet
(docs/rule_departures_plan.md fixes the design).
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pypdfium2 as pdfium

ROOT = Path("/mnt/project-files/markmanator")
OUT = ROOT / "analysis/departures"
PLAIN = r"plain(?: and|,)? ordinary meaning|ordinary meaning|no construction (?:is )?(?:necessary|needed|required)"
SEED = 20261105
MAX_PAGES, MAX_CHARS = 8, 40_000


def side(c: pd.Series) -> pd.Series:
    return c.str.rsplit(":", n=1).str[-1]


def heldout() -> pd.DataFrame:
    D = ROOT / "data/heldout"
    p = pd.read_parquet(D / "report/picks.parquet")
    p = p[(p.split != "excluded") & p.label.isin(["plaintiff", "defendant"])].copy()
    p["set"] = "heldout"
    return p[["set", "rule", "label"]].rename_axis("term_id").reset_index() if "term_id" not in p else p[["term_id", "set", "rule", "label"]]


def pilot() -> pd.DataFrame:
    D = ROOT / "data/pilot"
    out = pd.read_parquet(D / "outcomes.parquet").set_index("term_id")
    cov = pd.read_parquet(D / "candidates/coverage.parquet").set_index("term_id").matched_sources

    def judged(s):
        s = set(str(s).split(";"))
        a, b = "party_a" in s, "party_b" in s
        return "plaintiff" if a and not b else "defendant" if b and not a else None

    plan = pd.read_parquet(D / "rebuild_plain/plan.parquet").set_index("term_id")
    lab = pd.DataFrame({"extractor": out.adopted_from.reindex(plan.index), "judges": cov.map(judged).reindex(plan.index)})
    lab["label"] = lab.judges.where(lab.judges.isin(["plaintiff", "defendant"]), lab.extractor)
    pa = plan.text_a.str.contains(PLAIN, case=False)
    pb = plan.text_b.str.contains(PLAIN, case=False)
    plain_side = pd.Series(np.select([pa & ~pb, pb & ~pa], ["plaintiff", "defendant"], "none"), plan.index)
    lab["rule"] = plain_side.where(plain_side != "none", "plaintiff")
    lab = lab[lab.label.isin(["plaintiff", "defendant"])]
    lab["set"] = "pilot"
    return lab.rename_axis("term_id").reset_index()[["term_id", "set", "rule", "label"]]


def pdf_path(rel: str) -> Path | None:
    p = ROOT / rel
    if p.exists():
        return p
    flat = ROOT / "data/raw/courtlistener/pdf/recap" / Path(rel).name
    return flat if flat.exists() else None


_pages: dict[Path, list[str]] = {}


def pages(path: Path) -> list[str]:
    if path not in _pages:
        doc = pdfium.PdfDocument(str(path))
        _pages[path] = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    return _pages[path]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\[\]“”\"'’.,;:()]", " ", str(s))).strip().lower()


def excerpt(texts: list[str], term: str, page_hint) -> tuple[str, str]:
    """The longest run of consecutive pages that mention the term, capped."""
    key = norm(term)[:40]
    words = [w for w in key.split() if len(w) > 3][:3]
    hits = []
    for i, t in enumerate(texts):
        n = norm(t)
        if key and key in n:
            hits.append(i)
        elif words and all(w in n for w in words):
            hits.append(i)
    if not hits:
        m = re.search(r"(\d+)\s*$", str(page_hint)) if page_hint is not None else None
        if m:
            k = int(m.group(1)) - 1
            hits = list(range(max(0, k - 3), min(len(texts), k + 1)))
        if not hits:
            return "", "none"
    runs, cur = [], [hits[0]]
    for h in hits[1:]:
        if h - cur[-1] <= 2:
            cur.append(h)
        else:
            runs.append(cur)
            cur = [h]
    runs.append(cur)
    # Prefer the longest run that is not just the summary table at the end.
    run = max(runs, key=lambda r: (r[-1] - r[0], -r[0]))
    lo, hi = run[0], min(run[-1], run[0] + MAX_PAGES - 1)
    body = "\n".join(f"[page {i + 1}]\n{texts[i]}" for i in range(lo, hi + 1))
    return body[:MAX_CHARS], f"{lo + 1}-{hi + 1}"


def main() -> None:
    terms = pd.concat([heldout(), pilot()], ignore_index=True)
    terms["miss"] = terms.rule != terms.label
    rng = np.random.default_rng(SEED)
    keep = []
    for s, g in terms.groupby("set"):
        misses = g[g.miss]
        hits = g[~g.miss]
        pick = rng.choice(len(hits), size=min(len(misses), len(hits)), replace=False)
        keep += [misses, hits.iloc[np.sort(pick)]]
    sample = pd.concat(keep, ignore_index=True)

    rows = []
    for s, g in sample.groupby("set"):
        D = ROOT / f"data/{s}"
        cand = pd.read_parquet(D / "candidates.parquet")
        cand = cand[cand.source.isin(["party_a", "party_b"])]
        props = cand.pivot_table(index="term_id", columns="source", values="text", aggfunc="first")
        out = pd.read_parquet(D / "outcomes.parquet").set_index("term_id")
        tt = pd.read_parquet(D / "terms.parquet").set_index("term_id")
        docs = pd.read_parquet(D / "pilot_documents.parquet")
        orders = docs[docs.role == "order"]
        for r in g.itertuples():
            case = r.term_id.split("#")[0]
            o = out.loc[r.term_id] if r.term_id in out.index else None
            term = o.order_term if o is not None and isinstance(o.order_term, str) and o.order_term else str(r.term_id)
            best, span, judge, court = "", "none", "", case.split("-")[0]
            for d in orders[orders.case_id == case].itertuples():
                judge = d.judge or judge
                p = pdf_path(d.path)
                if p is None:
                    continue
                body, sp = excerpt(pages(p), term, o.page if o is not None else None)
                if len(body) > len(best):
                    best, span = body, f"entry {d.entry_number}, pages {sp}"
            rows.append(dict(
                term_id=r.term_id, set=s, rule=r.rule, label=r.label, miss=r.miss,
                court=court, judge=judge, term=term,
                claim_text=tt.claim_text.get(r.term_id, "") if r.term_id in tt.index else "",
                plaintiff=props.get("party_a", pd.Series(dtype=str)).get(r.term_id, ""),
                defendant=props.get("party_b", pd.Series(dtype=str)).get(r.term_id, ""),
                ruling=o.district_construction if o is not None else "",
                ruling_type=o.ruling if o is not None else "",
                excerpt=best, excerpt_span=span, excerpt_chars=len(best),
            ))
    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "sample.parquet", index=False)
    print(df.groupby(["set", "miss"]).size())
    print("no excerpt:", (df.excerpt_chars < 500).sum())
    print(df[df.excerpt_chars < 500][["term_id", "term", "excerpt_span"]].to_string())
    print(df.excerpt_chars.describe())


if __name__ == "__main__":
    main()
