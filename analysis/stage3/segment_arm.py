"""D3, arm 3a: named terms and unflagged phrases without any reading.

Usage: python segment_arm.py CONFIG DATA_DIR SCORING_DIR RAW_DIR OUT_DIR
The first half of `markmanator contest-pilot`, unchanged and with no reading:
the named units on the plan's patents (`contest.named_units`), the segmentation
of every asserted claim by the first agent (`contest_terms@502c6be6`, which
reads the claim alone), and two unflagged phrases per disputed term
(`sample_unflagged`, seed 20261020). Writes OUT_DIR/phrases.parquet and
OUT_DIR/units.parquet in contest-pilot's form, and run.json. Requests run on
the configured backend (the Max plan).
"""

import json
import sys
from pathlib import Path

import pandas as pd

from markmanator.config import load_config
from markmanator.scoring import contest as ct
from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import make_elicitor

CONFIG, DATA, SCORING, RAW, OUT = sys.argv[1], *(Path(a) for a in sys.argv[2:6])
config = load_config(CONFIG)
e = config["scoring"]["elicitation"]
plan = pd.read_parquet(SCORING / "plan.parquet")
terms = pd.read_parquet(DATA / "terms.parquet")


def grant_path(patent_no):
    path = RAW / "uspto" / "grants" / f"{patent_no}.xml"
    return path if path.exists() else None


named, lost = ct.named_units(plan, terms, grant_path)
store = sp.ResponseStore(make_elicitor(e), OUT / "responses", model=e["model"], effort=e["effort"])
phrases, failures = ct.segment_claims(plan, store, e["agents"][0])
OUT.mkdir(parents=True, exist_ok=True)
if not failures.empty:
    failures.to_parquet(OUT / "failures.parquet", index=False)
    sys.exit(f"{len(failures)} segmentation request(s) failed; see {OUT / 'failures.parquet'}")
units = pd.concat([named, ct.sample_unflagged(named, phrases)], ignore_index=True)
phrases.to_parquet(OUT / "phrases.parquet", index=False)
units.to_parquet(OUT / "units.parquet", index=False)
run = {"command": "segment_arm.py", "config": CONFIG, "units": units["tier"].value_counts().to_dict(),
       "named_terms_without_patent": lost, "requests_asked": store.asked, "requests_served_from_disk": store.served}
(OUT / "run.json").write_text(json.dumps(run, indent=2) + "\n")
print(f"Units: {run['units']}; {lost} named terms on no planned patent; asked {store.asked} request(s)")
