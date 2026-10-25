"""D3, changes 2 to 4: apply the arm rules to a finder's cases before any statement is read.

Usage: python arm_cases.py ARM DATA_ROOT DEV_EXPORT_CSV [OTHER_ARM ...]
ARM is stage3a or stage3b; DATA_ROOT holds DATA_ROOT/ARM/cases.parquet from
`find-pilot --section ARM`. Keeps the finder's table as cases_found.parquet and
rewrites cases.parquet (and pilot_documents.parquet) with the cases D3 admits:

- no case that shares a patent (software or other) with the 219 development
  patents (DEV_EXPORT_CSV's `patent` column) or with an OTHER_ARM's admitted cases;
- arm 3a: the case's latest statement predates 2026-07-01 (`test_split` false);
- arm 3b: it was filed on or after that date (`test_split` true).

Prints the admitted cases and software patents, and writes DATA_ROOT/ARM/screen_d3.csv
with each case's reason. Reads only the finder's tables, never a document's text.
"""

import sys
from pathlib import Path

import pandas as pd

ARM, ROOT, DEV = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
OTHERS = sys.argv[4:]
D = ROOT / ARM
found = D / "cases_found.parquet"
if not found.exists():
    pd.read_parquet(D / "cases.parquet").to_parquet(found, index=False)
    pd.read_parquet(D / "pilot_documents.parquet").to_parquet(D / "pilot_documents_found.parquet", index=False)
cases = pd.read_parquet(found)
docs = pd.read_parquet(D / "pilot_documents_found.parquet")


def patents(row):
    return {p for col in ("patent_no", "other_patents") for p in str(row[col] or "").split(";") if p and p != "nan"}


dev = set(pd.read_csv(DEV, dtype={"patent": str})["patent"])
taken = set()
for other in OTHERS:
    o = ROOT / other / "cases.parquet"
    if o.exists():
        taken |= {p for _, r in pd.read_parquet(o).iterrows() for p in patents(r)}

rows = []
for _, r in cases.iterrows():
    ps = patents(r)
    if ps & dev:
        reason = "shares a patent with the development set: " + ";".join(sorted(ps & dev))
    elif ps & taken:
        reason = "shares a patent with another arm: " + ";".join(sorted(ps & taken))
    elif ARM == "stage3a" and bool(r["test_split"]):
        reason = f"latest statement {r['statement_date']} is on or after 2026-07-01 (arm 3b)"
    elif ARM == "stage3b" and not bool(r["test_split"]):
        reason = f"latest statement {r['statement_date']} predates 2026-07-01 (arm 3a)"
    else:
        reason = ""
    rows.append({"case_id": r["case_id"], "court": r["court"], "statement_date": r["statement_date"],
                 "patent_no": r["patent_no"], "admitted": reason == "", "reason": reason})
screen = pd.DataFrame(rows)
screen.to_csv(D / "screen_d3.csv", index=False)
keep = set(screen.loc[screen["admitted"], "case_id"])
cases[cases["case_id"].isin(keep)].to_parquet(D / "cases.parquet", index=False)
docs[docs["case_id"].isin(keep)].to_parquet(D / "pilot_documents.parquet", index=False)
pats = {p for s in screen.loc[screen["admitted"], "patent_no"] for p in str(s).split(";") if p}
print(f"{ARM}: {len(keep)} of {len(cases)} cases admitted, {len(pats)} software patents")
print(screen.loc[~screen["admitted"], "reason"].str.split(":").str[0].value_counts().to_string())
