"""D3, arm 3a: the per-term table for an arm with no readings, and its filing dates.

Usage: python export_unread.py ARM DATA_ROOT OUT_DIR
Builds OUT_DIR/pilot_per_term_v2.csv in combined_analysis.py's form for the
units segment_arm.py wrote (DATA_ROOT/ARM/contest/units.parquet), with the
case, district and cutoff columns built as combined_analysis.py builds them
and every reading column empty. Also writes OUT_DIR/mismatch_spans.parquet
with no link votes (arm 3a has no readings, and no 3a test uses links) and
OUT_DIR/items.parquet (each unit's patent and the patent's first joint
statement in the arm), for petition_cc.py. No model time.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from markmanator.scoring.contest import normalize

ARM, ROOT, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
D = ROOT / ARM
units = pd.read_parquet(D / "contest" / "units.parquet").set_index("unit_id")
plan = pd.read_parquet(D / "plan" / "plan.parquet")
cases = pd.read_parquet(D / "cases.parquet").set_index("case_id")
post = cases["test_split"].astype(bool).to_dict()
by_patent = plan.groupby("patent_no")["case_id"].agg(lambda s: sorted(set(s)))


def case_ids(row):
    if row.source_term_ids:
        return sorted({t.split("#")[0] for t in row.source_term_ids.split(";")})
    return by_patent[row.patent_no]


m = units.copy()
m["case_id"] = [";".join(case_ids(row)) for row in m.itertuples()]
m["district"] = m["case_id"].map(lambda s: ";".join(sorted({cases.loc[c, "court"] for c in s.split(";")})))
m["post_cutoff"] = m["case_id"].map(lambda s: any(post.get(c, False) for c in s.split(";")))
m["n_words"] = m["text"].map(normalize).str.split().str.len()
blank = ["p_owner_ownerframe", "p_owner_accusedframe", "p_owner_mean", "p_indefinite_mean", "p_plain_mean",
         "recalled_by_memory_probe", "logit_p_owner_mean", "logit_p_indefinite_mean", "logit_p_plain_mean"]
out = pd.DataFrame(
    {
        "term_id": m.index,
        "patent": m["patent_no"],
        "case_id": m["case_id"],
        "district": m["district"],
        "category": m["tier"],
        **{c: np.nan for c in blank[:5]},
        "n_words": m["n_words"],
        "post_cutoff": m["post_cutoff"],
        **{c: np.nan for c in blank[5:]},
        "set": ARM,
        "text": m["text"],
        "source_term_ids": m["source_term_ids"],
    }
)
OUT.mkdir(parents=True, exist_ok=True)
out.to_csv(OUT / "pilot_per_term_v2.csv", index=False)
pd.DataFrame({"unit_id": m.index, "patent_no": m["patent_no"], "tier": m["tier"], "span": m["text"],
              "eligible": False, "mismatch_flag": False, "flag3": False, "parallel_spec_term": "",
              "claim_term_count": np.nan, "parallel_count": np.nan, "parallel_votes": np.nan,
              "explicit_link_votes": np.nan}).to_parquet(OUT / "mismatch_spans.parquet")
docs = pd.read_parquet(D / "pilot_documents.parquet")
first_case = docs[docs["role"] == "statement"].groupby("case_id")["entry_date"].min()
first = {}
for c, row in cases.iterrows():
    for p in str(row["patent_no"]).split(";"):
        d = first_case.get(c)
        if d is not None and (p not in first or d < first[p]):
            first[p] = d
pd.DataFrame({"unit_id": m.index, "patent_no": m["patent_no"], "filing_date": m["patent_no"].map(first)}).to_parquet(
    OUT / "items.parquet")
print(f"Wrote {len(out)} rows to {OUT / 'pilot_per_term_v2.csv'}, with mismatch_spans.parquet and items.parquet")
