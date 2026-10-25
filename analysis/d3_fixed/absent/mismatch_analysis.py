"""Task B follow-up 3: are flagged terminology mismatches disputed more often?

Usage: python mismatch_analysis.py MISMATCH_DIR ABSENT_DIR SCRIPT
Reads `markmanator mismatch-spans`' mismatch.parquet and reports.parquet
(five agents' parallel spec terms for every claim span, blind to its tier),
the spans' measures (absent_terms.parquet, followups.parquet), and the main
script's conditional logit. 10,000 bootstrap resamples of patents.

`detect` flags a span when it is a short noun term (at most five words, not
"means for" or "step for") and the parallel term most agents named occurs in
the description at least five times as often as the span (an absent span
counts as once). A stricter flag asks that at least three of the five agents
name that parallel term. Development evidence.
"""

import multiprocessing  # noqa: F401  (used by the exec'd boot)
import os
import sys
from concurrent.futures import ProcessPoolExecutor  # noqa: F401
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize  # noqa: F401

M, A, SCRIPT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
B, WORKERS = int(os.environ.get("BOOT", 10_000)), os.cpu_count() or 1
src = SCRIPT.read_text()
exec(src[src.index("class Block:") : src.index("rng = np.random.default_rng(SEED)")], globals())

flags = pd.read_parquet(M / "mismatch.parquet").rename(columns={"term_id": "unit_id"})
reports = pd.read_parquet(M / "reports.parquet")
u = pd.read_parquet(A / "followups.parquet").rename(columns={"term_id": "unit_id"})
u = u.merge(flags, on="unit_id", how="inner")
u["flag"] = u["mismatch_flag"].astype(float)
u["flag3"] = (u["mismatch_flag"] & (u["parallel_votes"] >= 3)).astype(float)
u["parallel_named"] = (u["parallel_spec_term"] != "").astype(float)
u["linked"] = (u["explicit_link_votes"] >= 3).astype(float)
u["log_words"] = np.log(u["span_words"])
n_agents = reports.groupby("unit_id")["agent_id"].nunique()
print("Spans:", len(u), "| agents per span:", n_agents.value_counts().to_dict())

pd.set_option("display.width", 250)
e = u[u["eligible"]]
print("\nEligible spans (short noun terms) by tier:", e["tier"].value_counts().to_dict())
print("\nBy tier, eligible spans: share with a parallel term named, flagged, flagged by 3+ agents, absent")
print(e.groupby("tier")[["parallel_named", "flag", "flag3", "linked", "absent_exact"]].mean().round(3)
      .assign(n=e["tier"].value_counts()))
print("\nFlag against absence, eligible spans (count):")
print(pd.crosstab([e["tier"], e["absent_exact"]], e["mismatch_flag"]))
print("\nFlagged spans, a sample with their parallel terms:")
print(e[e["mismatch_flag"]].sample(min(30, int(e["mismatch_flag"].sum())), random_state=1)[
    ["tier", "span", "parallel_spec_term", "claim_term_count", "parallel_count", "parallel_votes"]
].to_string())

m = e[e["tier"].isin(["disputed", "unflagged"])].copy()
m["y"] = (m["tier"] == "disputed").astype(int)
rng = np.random.default_rng(20261024)
print("\n==== Disputed vs unflagged, eligible spans ====")
odds(m, "y", ["flag", "log_words"], "mismatch flag + log length", rng)
odds(m, "y", ["flag3", "log_words"], "flag by 3+ agents + log length", rng)
odds(m, "y", ["flag", "absent_exact", "log_words"], "mismatch flag + absent_exact + log length", rng)
odds(m[m["absent_exact"] == 1], "y", ["flag", "log_words"], "absent spans only: mismatch flag + log length", rng)
odds(m, "y", ["parallel_named", "log_words"], "any parallel term named + log length", rng)
odds(m[m["np_head"] == True], "y", ["flag3", "log_words"], "noun phrases only: flag by 3+ agents + log length", rng)  # noqa: E712
# Three or more agents say a passage equates the claim phrase with a spec term.
odds(m, "y", ["linked", "log_words"], "explicit link (3+ agents) + log length", rng)
odds(m, "y", ["linked", "absent_exact", "log_words"], "explicit link + absent_exact + log length", rng)

u[["unit_id", "patent_no", "tier", "span", "eligible", "mismatch_flag", "flag3", "parallel_spec_term",
   "claim_term_count", "parallel_count", "parallel_votes", "explicit_link_votes"]].to_parquet(A / "mismatch_spans.parquet")
print(f"\nWrote {len(u)} rows to {A / 'mismatch_spans.parquet'}")
