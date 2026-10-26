"""D3, change 4: arm 3c's finder, before any statement is read.

Usage: python find_3c.py CONFIG RAW_DIR DATA_ROOT DEV_EXPORT_CSV
Runs `find-pilot`'s searches and screening (`markmanator.ingest.pilot`) under
the `stage3c` section of CONFIG, with two changes the arm needs. Every docket
is screened, since no target ends the run, and a case whose patents an earlier
case already holds stays in, since serial assertion is what the arm samples.
Then it applies `arm_cases.py`'s exclusions: no case that shares a patent with
the 219 development patents (DEV_EXPORT_CSV) or with an admitted case of arm
3a or 3b (DATA_ROOT/stage3a and stage3b), and no case of either arm.

A patent enters the arm when at least two remaining cases assert it with
separate statements. Two cases' statements are one when their word 5-gram
sets overlap by at least `same_statement` (Jaccard), as a consolidated
statement filed on several dockets does. A patent's pair is its first case by
latest statement date, then the next case whose statement is separate from it
(D3's "first two by statement date").

Reads each document only to count its characters, pull patent numbers by
regex and compare wording; it extracts no term. Writes DATA_ROOT/stage3c/:
cases.parquet and pilot_documents.parquet (the cases of every pair, for
`parse-pilot`), pairs.parquet, pilot_patents.parquet, pilot_screen.parquet,
cases_found.parquet (every screened case before exclusion) and run.json.
"""

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from markmanator.config import load_config
from markmanator.ingest import pilot as fp
from markmanator.ingest.courtlistener import CourtListener
from markmanator.ingest.uspto import USPTO

CONFIG, RAW, ROOT, DEV = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
SECTION = "stage3c"
OUT = ROOT / SECTION
config = load_config(CONFIG)
sec = config[SECTION]
cl = CourtListener(config, RAW)
uspto = USPTO(config, RAW)

docs = fp.harvest(cl, config, SECTION)
need = set(sec["require"])
excluded = {str(k): v for s in sorted({"pilot", SECTION}) for k, v in (config[s].get("exclude_dockets") or {}).items()}
cases, kept_docs, patents, screen, shingles = [], [], {}, [], {}


def words5(text):
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(w[i : i + 5]) for i in range(len(w) - 4)}


for docket_id in fp.paired_dockets(docs, None, need):
    mine = docs[docs["docket_id"] == docket_id].copy()
    first = mine.iloc[0]
    row = {"docket_id": docket_id, "court": first["court"], "case_name": first["case_name"]}
    if docket_id in excluded:
        screen.append(row | {"kept": False, "reason": f"excluded: {excluded[docket_id]}"})
        continue
    mine["path"] = [str(cl.download(p)) for p in mine["filepath_local"]]
    texts = dict(zip(mine["doc_id"], (fp.pdf_text(Path(p)) for p in mine["path"]), strict=True))
    mine["text_chars"] = [len(texts[i]) for i in mine["doc_id"]]
    readable = mine[mine["text_chars"] >= sec["min_text_chars"]]
    if not need <= set(readable["role"]):
        screen.append(row | {"kept": False, "reason": "statement not machine-readable"})
        continue
    joined = "\n".join(texts[i] for i in readable["doc_id"])
    cited = fp.asserted_patents(joined, min_full=sec.get("min_full_mentions", 2))
    found = []
    for number in cited[:10]:
        if number not in patents:
            record = uspto.application(number)
            patents[number] = fp.summarize(record) | {"record": record} if record else None
        if patents[number] is not None:
            found.append(number)
    if not found:
        screen.append(row | {"kept": False, "reason": "no patent number confirmed by USPTO"})
        continue
    for number in found:
        if "grant_xml" not in patents[number]:
            xml = uspto.grant_xml(patents[number]["record"])
            patents[number]["grant_xml"] = str(xml) if xml else ""
    found = [n for n in found if patents[n]["grant_xml"]]
    if not found:
        screen.append(row | {"kept": False, "reason": "no grant full text"})
        continue
    statement_date = readable.loc[readable["role"] == "statement", "entry_date"].max()
    case_id = f"{first['court']}-{first['docket_number']}"
    cases.append(
        {
            "case_id": case_id,
            "court": first["court"],
            "judge": first["judge"],
            "filing_date": first["filing_date"],
            "patent_no": ";".join(found),
            "cpc_classes": ";".join(sorted({c for n in found for c in patents[n]["cpc"]})),
            "phillips_era": bool(statement_date) and statement_date > fp.PHILLIPS_DATE.isoformat(),
            "docket_id": docket_id,
            "case_name": first["case_name"],
            "order_date": "",
            "statement_date": statement_date,
            "other_patents": "",
            "test_split": bool(statement_date) and statement_date >= str(sec["test_after"]),
        }
    )
    shingles[case_id] = words5("\n".join(texts[i] for i in readable.loc[readable["role"] == "statement", "doc_id"]))
    kept_docs.append(readable.assign(case_id=case_id).drop(columns=["case_name", "path"]))
    screen.append(row | {"kept": True, "reason": ""})

OUT.mkdir(parents=True, exist_ok=True)
found_cases = pd.DataFrame(cases)
found_cases.to_parquet(OUT / "cases_found.parquet", index=False)
all_docs = pd.concat(kept_docs, ignore_index=True)


def pats(r):
    return {p for col in ("patent_no", "other_patents") for p in str(r[col] or "").split(";") if p and p != "nan"}


dev = set(pd.read_csv(DEV, dtype={"patent": str})["patent"])
taken, arm_cases = set(), set()
for other in ("stage3a", "stage3b"):
    o = pd.read_parquet(ROOT / other / "cases.parquet")
    arm_cases |= set(o["case_id"])
    taken |= {p for _, r in o.iterrows() for p in pats(r)}
reasons = {}
for _, r in found_cases.iterrows():
    ps = pats(r)
    if r["case_id"] in arm_cases:
        reasons[r["case_id"]] = "a case of arm 3a or 3b"
    elif ps & dev:
        reasons[r["case_id"]] = "shares a patent with the development set: " + ";".join(sorted(ps & dev))
    elif ps & taken:
        reasons[r["case_id"]] = "shares a patent with another arm: " + ";".join(sorted(ps & taken))
eligible = found_cases[~found_cases["case_id"].isin(reasons)]


def jaccard(a, b):
    sa, sb = shingles[a], shingles[b]
    return len(sa & sb) / len(sa | sb) if sa | sb else 1.0


rows, by_patent = [], {}
for _, r in eligible.iterrows():
    for p in pats(r):
        by_patent.setdefault(p, []).append(r)
for p, rs in sorted(by_patent.items()):
    if len(rs) < 2:
        continue
    rs = sorted(rs, key=lambda r: (r["statement_date"], r["case_id"]))
    first = rs[0]
    second = next((r for r in rs[1:] if jaccard(first["case_id"], r["case_id"]) < sec["same_statement"]), None)
    rows.append(
        {
            "patent_no": p,
            "cases_asserting": len(rs),
            "case_1": first["case_id"],
            "case_2": second["case_id"] if second is not None else "",
            "date_1": first["statement_date"],
            "date_2": second["statement_date"] if second is not None else "",
            "jaccard": round(jaccard(first["case_id"], second["case_id"]), 3) if second is not None else None,
            "name_1": first["case_name"],
            "name_2": second["case_name"] if second is not None else "",
            "separate": second is not None,
        }
    )
pairs = pd.DataFrame(rows)
pairs.to_parquet(OUT / "pairs_all.parquet", index=False)
pairs = pairs[pairs["separate"]] if not pairs.empty else pairs
pairs.to_parquet(OUT / "pairs.parquet", index=False)
in_pairs = set(pairs["case_1"]) | set(pairs["case_2"]) if not pairs.empty else set()
found_cases[found_cases["case_id"].isin(in_pairs)].to_parquet(OUT / "cases.parquet", index=False)
all_docs[all_docs["case_id"].isin(in_pairs)].to_parquet(OUT / "pilot_documents.parquet", index=False)
pd.DataFrame(
    [{k: v for k, v in p.items() if k != "record"} | {"cpc": ";".join(p["cpc"])} for p in patents.values() if p]
).to_parquet(OUT / "pilot_patents.parquet", index=False)
scr = pd.DataFrame(screen)
scr["arm_reason"] = scr["docket_id"].map(
    {r["docket_id"]: reasons.get(r["case_id"], "") for _, r in found_cases.iterrows()}
)
scr.to_parquet(OUT / "pilot_screen.parquet", index=False)
run = {
    "command": "find_3c.py",
    "created": datetime.now(UTC).isoformat(timespec="seconds"),
    "config_hash": config.hash,
    "config_source": config.source,
    "courtlistener_requests": cl.api.requests_made,
    "uspto_requests": uspto.client.requests_made,
    "dockets_screened": len(scr),
    "cases_found": len(found_cases),
    "cases_eligible": len(eligible),
    "patents_in_two_or_more_cases": int(len(rows)),
    "patents_with_separate_statements": int(len(pairs)),
    "cases_to_extract": len(in_pairs),
}
(OUT / "run.json").write_text(json.dumps(run, indent=2) + "\n")
pd.set_option("display.width", 200)
print(scr["reason"].str.split(":").str[0].value_counts().to_string())
print(pd.Series(reasons).str.split(":").str[0].value_counts().to_string())
if not pairs.empty:
    print(pairs.drop(columns=["name_1", "name_2", "separate"]).to_string(index=False))
print(json.dumps(run, indent=2))
