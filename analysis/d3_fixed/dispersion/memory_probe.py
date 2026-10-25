"""Does the model remember which terms of each pilot patent were litigated?

Usage: python memory_probe.py DATA_DIR CONFIG [CONTEST_DIR]
One request per patent, without the patent's text: the patent number and title only.
Stores responses under DATA_DIR/pilot/contest/responses/memory_probe and writes
memory_probe.parquet beside the contest outputs.
"""

import sys
from pathlib import Path

import pandas as pd

from markmanator.config import load_config
from markmanator.ingest.grant import parse_grant
from markmanator.scoring.backends import make_elicitor
from markmanator.scoring.pilot import ResponseStore, _run

D, cfg = Path(sys.argv[1]), load_config(sys.argv[2])
C = Path(sys.argv[3]) if len(sys.argv) > 3 else D / "pilot" / "contest"
e = cfg["scoring"]["elicitation"]
store = ResponseStore(make_elicitor(e), C / "responses", model=e["model"], effort=e["effort"])
units = pd.read_parquet(C / "units.parquet")
PROMPT = """U.S. Patent No. {number}, titled "{title}".

From memory only: has this patent been asserted in U.S. district court litigation, and do you remember any claim construction (Markman) ruling or joint claim construction statement about it? If you do, list the claim terms the parties disputed or the court construed, as exactly as you remember them. If you do not remember any, return an empty list and say so. Do not guess terms from what such a patent would likely claim."""
SCHEMA = {
    "type": "object",
    "properties": {
        "remembers_litigation": {"type": "boolean"},
        "cases": {"type": "array", "items": {"type": "string"}},
        "terms": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["remembers_litigation", "cases", "terms"],
    "additionalProperties": False,
}


def job(p):
    title = parse_grant(D / "raw" / "uspto" / "grants" / f"{p}.xml", p).title
    number = f"{int(p):,}" if p.isdigit() else p
    r = store.view("memory_probe", "claude-a").ask(PROMPT.format(number=number, title=title), SCHEMA)
    return {"patent_no": p, "title": title, **r.data}


results, failures = _run([(p, lambda p=p: job(p)) for p in sorted(units["patent_no"].unique())], 8)
out = pd.DataFrame([results[k] for k in sorted(results)])
out.to_parquet(C / "memory_probe.parquet", index=False)
print(out[["patent_no", "remembers_litigation"]].value_counts("remembers_litigation"))
print("failures:", failures)
