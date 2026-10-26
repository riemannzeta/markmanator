"""D5: widen arm 3c's finder with one RECAP search per patent, before any new statement is read.

Usage: python find_3c_wide.py CONFIG RAW_DIR DATA_ROOT DEV_EXPORT_CSV
Run after find_3c.py, whose tables in DATA_ROOT/stage3c it extends. For every
patent of an eligible arm 3c case that is not already in a pair, it searches
RECAP once (the `wide` block of CONFIG's `stage3c` section: the patent number
with "joint claim construction", in the four courts, one page). Each new docket
goes through find_3c.py's screening and exclusions unchanged. Then it pairs, by
find_3c.py's rule, every patent outside the existing pairs that two eligible
cases, old or new, assert with separate statements. The existing 28 pairs stay
as they are, since their statements have been read.

D5 adds one test of separateness to the wording test: two cases are one when a
statement filed on either docket names the other's docket number, as a
consolidated brief's docket entry does ("369 in 1:21-cv-00691").

Reads each document only to count its characters, pull patent numbers by regex
and compare wording; it extracts no term. Keeps find_3c.py's tables as
*_d3.parquet beside the updated cases.parquet, pilot_documents.parquet and
pairs.parquet, and writes pairs_d5.parquet (the new pairs), cases_found_d5.parquet,
pilot_screen_d5.parquet and run_d5.json.
"""

import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd

from markmanator.config import load_config
from markmanator.ingest import pilot as fp
from markmanator.ingest.courtlistener import CourtListener
from markmanator.ingest.http import BudgetExhausted
from markmanator.ingest.uspto import USPTO

CONFIG, RAW, ROOT, DEV = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
SECTION = "stage3c"
OUT = ROOT / SECTION
config = load_config(CONFIG)
sec = config[SECTION]
wide = sec["wide"]
cl = CourtListener(config, RAW, max_wait=3600)  # wait out the hourly limit; the daily one stops the run
uspto = USPTO(config, RAW)

for name in ("cases", "pilot_documents", "pairs"):
    keep = OUT / f"{name}_d3.parquet"
    if not keep.exists():
        pd.read_parquet(OUT / f"{name}.parquet").to_parquet(keep, index=False)
old_found = pd.read_parquet(OUT / "cases_found.parquet")
old_screen = pd.read_parquet(OUT / "pilot_screen.parquet")
old_pairs = pd.read_parquet(OUT / "pairs_d3.parquet")
old_docs_all = pd.read_parquet(OUT / "pilot_documents_d3.parquet")


def pats(r):
    return {p for col in ("patent_no", "other_patents") for p in str(r[col] or "").split(";") if p and p != "nan"}


def fmt(n):
    """A patent number as statements write it: 10,405,457 or RE43,633."""
    if n.startswith("RE"):
        d = n[2:]
        return f'"RE{d[:-3]},{d[-3:]}" OR "RE {d[:-3]},{d[-3:]}"'
    return '"' + f"{int(n):,}" + '"'


eligible_old = old_screen[old_screen["kept"] & (old_screen["arm_reason"] == "")]["docket_id"]
seeds = sorted(
    {p for _, r in old_found[old_found["docket_id"].isin(eligible_old)].iterrows() for p in pats(r)}
    - set(old_pairs["patent_no"])
)

# Searches: one per seed patent.
rows, done, failed = [], 0, []
try:
    for n in seeds:
        q = f'{wide["query"]} AND ({fmt(n)})'
        for attempt in range(4):  # CourtListener's search sometimes times out; a retry is cached once it answers
            try:
                hits = cl.search_recap(q, court=wide["courts"], max_pages=wide["pages"], available_only="on",
                                       page_size=wide["page_size"])
                break
            except httpx.HTTPError as exc:
                print(f"search for {n} failed ({type(exc).__name__}); attempt {attempt + 1}", flush=True)
                time.sleep(30 * (attempt + 1))
        else:
            failed.append(n)
            continue
        for d in hits:
            for doc in d.get("recap_documents", []):
                role = fp.classify(doc)
                if role is None or not doc.get("filepath_local"):
                    continue
                rows.append({
                    "docket_id": str(d["docket_id"]), "court": d["court_id"],
                    "case_name": re.sub(r"<[^>]+>", "", d["caseName"]).strip(),
                    "docket_number": d["docketNumber"], "judge": d.get("assignedTo") or "",
                    "filing_date": d.get("dateFiled") or "", "cause": d.get("cause") or "", "role": role,
                    "doc_id": str(doc["id"]), "entry_number": doc.get("entry_number"),
                    "attachment_number": doc.get("attachment_number"),
                    "entry_date": doc.get("entry_date_filed") or "", "label": fp._label(doc)[:300],
                    "filepath_local": doc["filepath_local"], "seed": n,
                })
        done += 1
except BudgetExhausted as exc:
    sys.exit(f"Stopped after {done} of {len(seeds)} searches: {exc}. Rerun; cached searches are free.")
if not rows:
    sys.exit("The searches found no statement.")
docs = pd.DataFrame(rows).drop_duplicates("doc_id")
docs = docs[~docs["docket_id"].isin(set(old_screen["docket_id"]))]  # screened before

# Screening, as find_3c.py does it.
need = set(sec["require"])
excluded = {str(k): v for s in sorted({"pilot", SECTION}) for k, v in (config[s].get("exclude_dockets") or {}).items()}
cases, kept_docs, patents, screen, shingles = [], [], {}, [], {}


def words5(text):
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(w[i : i + 5]) for i in range(len(w) - 4)}


def statement_shingles(frame):
    texts = [fp.pdf_text(cl.download(p)) for p in frame.loc[frame["role"] == "statement", "filepath_local"]]
    return words5("\n".join(texts))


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
    cases.append({
        "case_id": case_id, "court": first["court"], "judge": first["judge"],
        "filing_date": first["filing_date"], "patent_no": ";".join(found),
        "cpc_classes": ";".join(sorted({c for n in found for c in patents[n]["cpc"]})),
        "phillips_era": bool(statement_date) and statement_date > fp.PHILLIPS_DATE.isoformat(),
        "docket_id": docket_id, "case_name": first["case_name"], "order_date": "",
        "statement_date": statement_date, "other_patents": "",
        "test_split": bool(statement_date) and statement_date >= str(sec["test_after"]),
    })
    shingles[case_id] = words5("\n".join(texts[i] for i in readable.loc[readable["role"] == "statement", "doc_id"]))
    kept_docs.append(readable.assign(case_id=case_id).drop(columns=["case_name", "path", "seed"]))
    screen.append(row | {"kept": True, "reason": ""})

new_found = pd.DataFrame(cases)
new_found.to_parquet(OUT / "cases_found_d5.parquet", index=False)
new_docs = pd.concat(kept_docs, ignore_index=True) if kept_docs else pd.DataFrame(columns=old_docs_all.columns)

# Exclusions, as find_3c.py applies them.
dev = set(pd.read_csv(DEV, dtype={"patent": str})["patent"])
taken, arm_cases = set(), set()
for other in ("stage3a", "stage3b"):
    o = pd.read_parquet(ROOT / other / "cases.parquet")
    arm_cases |= set(o["case_id"])
    taken |= {p for _, r in o.iterrows() for p in pats(r)}
reasons = {}
for _, r in new_found.iterrows():
    ps = pats(r)
    if r["case_id"] in arm_cases:
        reasons[r["case_id"]] = "a case of arm 3a or 3b"
    elif ps & dev:
        reasons[r["case_id"]] = "shares a patent with the development set: " + ";".join(sorted(ps & dev))
    elif ps & taken:
        reasons[r["case_id"]] = "shares a patent with another arm: " + ";".join(sorted(ps & taken))
eligible = pd.concat([old_found[old_found["docket_id"].isin(eligible_old)],
                      new_found[~new_found["case_id"].isin(reasons)] if len(new_found) else new_found],
                     ignore_index=True)

# The old cases' statements, from find_3c.py's cached searches (no new request).
old_docs = fp.harvest(cl, config, SECTION)
old_docs = old_docs.merge(old_found[["docket_id", "case_id"]], on="docket_id")
stmts = pd.concat([old_docs[old_docs["role"] == "statement"],
                   new_docs[new_docs["role"] == "statement"] if len(new_docs) else None], ignore_index=True)
for cid in eligible["case_id"]:
    if cid not in shingles:
        texts = [fp.pdf_text(cl.download(f)) for f in stmts.loc[stmts["case_id"] == cid, "filepath_local"]]
        shingles[cid] = words5("\n".join(t for t in texts if len(t) >= sec["min_text_chars"]))
label_text = stmts.groupby("case_id")["label"].agg(" ".join).to_dict()


def number(cid):
    """A case's docket number as other dockets' entries cite it: 21-cv-00691."""
    return cid.split(":", 1)[1] if ":" in cid else cid


def jaccard(a, b):
    sa, sb = shingles[a], shingles[b]
    return len(sa & sb) / len(sa | sb) if sa | sb else 1.0


def separate(a, b):
    cited = number(b) in label_text.get(a, "") or number(a) in label_text.get(b, "")
    return jaccard(a, b) < sec["same_statement"] and not cited


rows, by_patent = [], {}
for _, r in eligible.iterrows():
    for p in pats(r):
        by_patent.setdefault(p, []).append(r)
for p, rs in sorted(by_patent.items()):
    if len(rs) < 2 or p in set(old_pairs["patent_no"]):
        continue
    rs = sorted(rs, key=lambda r: (r["statement_date"], r["case_id"]))
    first = rs[0]
    second = next((r for r in rs[1:] if separate(first["case_id"], r["case_id"])), None)
    rows.append({
        "patent_no": p, "cases_asserting": len(rs), "case_1": first["case_id"],
        "case_2": second["case_id"] if second is not None else "",
        "date_1": first["statement_date"], "date_2": second["statement_date"] if second is not None else "",
        "jaccard": round(jaccard(first["case_id"], second["case_id"]), 3) if second is not None else None,
        "name_1": first["case_name"], "name_2": second["case_name"] if second is not None else "",
        "separate": second is not None, "finder": "d5",
    })
cand = pd.DataFrame(rows)
cand.to_parquet(OUT / "pairs_d5_all.parquet", index=False)
new_pairs = cand[cand["separate"]] if not cand.empty else cand
new_pairs.to_parquet(OUT / "pairs_d5.parquet", index=False)
pairs = pd.concat([old_pairs.assign(finder="d3"), new_pairs], ignore_index=True)
pairs.to_parquet(OUT / "pairs.parquet", index=False)

in_pairs = set(pairs["case_1"]) | set(pairs["case_2"])
all_found = pd.concat([old_found, new_found], ignore_index=True).drop_duplicates("case_id")
all_found[all_found["case_id"].isin(in_pairs)].to_parquet(OUT / "cases.parquet", index=False)
readable_old = old_docs.copy()
readable_old["text_chars"] = [len(fp.pdf_text(cl.download(f))) if c in in_pairs else 0
                              for f, c in zip(readable_old["filepath_local"], readable_old["case_id"], strict=True)]
readable_old = readable_old[readable_old["text_chars"] >= sec["min_text_chars"]]
docs_out = pd.concat([old_docs_all, readable_old[readable_old["case_id"].isin(in_pairs - set(old_docs_all["case_id"]))]
                      .drop(columns=["case_name"]), new_docs], ignore_index=True)
docs_out = docs_out[docs_out["case_id"].isin(in_pairs)].drop_duplicates("doc_id")
docs_out[old_docs_all.columns].to_parquet(OUT / "pilot_documents.parquet", index=False)
scr = pd.DataFrame(screen, columns=["docket_id", "court", "case_name", "kept", "reason"])
scr["arm_reason"] = scr["docket_id"].map({r["docket_id"]: reasons.get(r["case_id"], "") for _, r in new_found.iterrows()})
scr.to_parquet(OUT / "pilot_screen_d5.parquet", index=False)
run = {
    "command": "find_3c_wide.py",
    "created": datetime.now(UTC).isoformat(timespec="seconds"),
    "config_hash": config.hash,
    "seed_patents": len(seeds),
    "searches_failed": failed,
    "courtlistener_requests": cl.api.requests_made,
    "uspto_requests": uspto.client.requests_made,
    "new_dockets_screened": len(scr),
    "new_cases_found": len(new_found),
    "new_cases_eligible": int(len(new_found) - len(reasons)),
    "new_patents_in_two_or_more_cases": int(len(cand)),
    "new_pairs": int(len(new_pairs)),
    "pairs_total": int(len(pairs)),
    "cases_to_extract": len(in_pairs - set(old_pairs["case_1"]) - set(old_pairs["case_2"])),
}
(OUT / "run_d5.json").write_text(json.dumps(run, indent=2) + "\n")
pd.set_option("display.width", 200)
if len(scr):
    print(scr["reason"].str.split(":").str[0].value_counts().to_string())
print(pd.Series(reasons, dtype=str).str.split(":").str[0].value_counts().to_string())
if not new_pairs.empty:
    print(new_pairs.drop(columns=["separate", "finder"]).to_string(index=False))
print(json.dumps(run, indent=2))
