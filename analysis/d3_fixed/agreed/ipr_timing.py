"""Task C follow-up: the stakes proxy for named against unflagged terms, petitions
filed before the patent's first joint filing only.

Usage: python ipr_timing.py AGREED_DIR IPR_DIR ABSENT_DIR SCRIPT
Only the 91 patents with an agreed term carry joint filing dates
(agreed-terms' items), so the test runs on those. A petition filed before the
parties named any term cannot have copied the litigation's list. 10,000 patent
resamples (BOOT overrides). Development evidence.
"""

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from markmanator.scoring.agreed import fold, term_forms

A, I, T, SCRIPT = (Path(a) for a in sys.argv[1:5])
B, WORKERS = int(os.environ.get("BOOT", 10_000)), os.cpu_count() or 1
src = SCRIPT.read_text()
exec(
    "import multiprocessing\nfrom concurrent.futures import ProcessPoolExecutor\nfrom scipy.optimize import minimize\n"
    + src[src.index("class Block:") : src.index("rng = np.random.default_rng(SEED)")],
    globals(),
)
items = pd.read_parquet(A / "items.parquet")
first = items.groupby("patent_no")["filing_date"].min()
pet = pd.read_parquet(I / "petitions.parquet")
pet = pet[pet["cc_found"] & pet["patent_no"].isin(first.index)]
pet = pet[pet["filing_date"] < pet["patent_no"].map(first)]
from markmanator.scoring.contest import normalize  # noqa: E402

norm = {p: [f" {fold(normalize(t))} " for t in g["cc_text"]] for p, g in pet.groupby("patent_no")}
u = pd.read_parquet(T / "absent_terms.parquet")
u = u[u["patent_no"].isin(norm) & u["tier"].isin(["disputed", "agreed", "unflagged"])].copy()
u["in_cc"] = [
    float(any(f" {f} " in t for f in term_forms(x, s) for t in norm[p]))
    for p, x, s in zip(u["patent_no"], u["text"], u["span"], strict=True)
]
u["y"] = (u["tier"] != "unflagged").astype(int)
u["log_words"] = np.log(u["span_words"].fillna(1).clip(lower=1))
print(f"{len(pet)} petitions with a claim construction section, filed before the patent's first joint filing,"
      f" on {pet['patent_no'].nunique()} patents")
print(u.groupby("tier").agg(n=("in_cc", "size"), patents=("patent_no", "nunique"), in_cc=("in_cc", "mean")).round(3))
rng = np.random.default_rng(20261025)
odds(u, "y", ["in_cc", "log_words"], "named against unflagged, earlier petitions only + log length", rng)
