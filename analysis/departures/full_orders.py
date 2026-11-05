"""Departures study, step 2b: re-code with the whole order where the excerpt missed.

Terms whose majority primary ground is "other" or split are re-read by the same
three judges with the whole order text (capped at 160,000 characters) in place
of the excerpt, because the judges' notes show most of those excerpts missed the
court's discussion. Run from the repo root:
  uv run python analysis/departures/full_orders.py
Writes sample_full.parquet; then code_grounds.py --full codes them.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import build_sample as bs  # noqa: E402

CAP = 160_000


def main() -> None:
    tc = pd.read_parquet(bs.OUT / "term_codes.parquet")
    # First pass: terms coded "other" or split. Second pass (--all): every
    # other term, after the judges' notes showed that the excerpt missed the
    # court's discussion on about a quarter of the rest too.
    if "--all" in sys.argv:
        done = set(pd.read_parquet(bs.OUT / "sample_full.parquet").term_id)
        prev = pd.read_parquet(bs.OUT / "sample_full.parquet")
        redo = tc[~tc.term_id.isin(done)]
    else:
        prev = None
        redo = tc[tc.primary.isin(["other", "split"])]
    rows = []
    for r in redo.itertuples():
        case = r.term_id.split("#")[0]
        docs = pd.read_parquet(bs.ROOT / f"data/{r.set}/pilot_documents.parquet")
        best, label = "", "none"
        key = bs.norm(r.term)[:40]
        for d in docs[(docs.role == "order") & (docs.case_id == case)].itertuples():
            p = bs.pdf_path(d.path)
            if p is None:
                continue
            texts = bs.pages(p)
            hits = sum(key in bs.norm(t) for t in texts)
            body = "\n".join(f"[page {i + 1}]\n{t}" for i, t in enumerate(texts))
            score = (hits, len(body))
            if not best or score > best_score:
                best, best_score, label = body, score, f"entry {d.entry_number}, whole order ({len(texts)} pages)"
        row = redo.loc[r.Index, ["term_id", "set", "rule", "label", "miss", "court", "judge", "term",
                                  "claim_text", "plaintiff", "defendant", "ruling", "ruling_type"]].to_dict()
        row.update(excerpt=best[:CAP], excerpt_span=label + (" (truncated)" if len(best) > CAP else ""),
                   excerpt_chars=min(len(best), CAP))
        rows.append(row)
    df = pd.DataFrame(rows)
    if prev is not None:
        df = pd.concat([prev, df], ignore_index=True)
    df.to_parquet(bs.OUT / "sample_full.parquet", index=False)
    print(len(df), "terms;", df.groupby("miss").size().to_dict(), "; chars", df.excerpt_chars.describe().round().to_dict())


if __name__ == "__main__":
    main()
