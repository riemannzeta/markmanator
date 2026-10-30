"""D5, change 7: screen the dockets bought under change 6 and pair their patents, before any term is read.

Usage: python pair_3c_pacer.py CONFIG RAW_DIR DATA_ROOT DEV_EXPORT_CSV PURCHASE_LOG_JSONL
Run after find_3c_wide.py and buy_3c_pacer.py. Each bought docket becomes a
case through find_3c.py's screening, applied to the documents bought for it
(all of one joint claim construction filing, so all count as its statement):
at least `min_text_chars` of text, an asserted patent named in it
(`asserted_patents`, at least once in full, as D4 set) that USPTO confirms with
a grant's full text, and none of find_3c.py's exclusions. Then every patent
outside the existing pairs that two eligible cases, old or new, assert with
separate statements gets a pair by D3's rule (first case by statement date,
then the next whose statement is separate from it, by find_3c_wide.py's two
tests). The existing pairs stay as they are.

Reads each document only to count its characters, pull patent numbers by
regex and compare wording; it extracts no term. Keeps the pre-purchase tables
as *_pre_pacer.parquet beside the updated cases.parquet, pilot_documents.parquet and
pairs.parquet, and writes pairs_pacer.parquet (the new pairs),
pairs_pacer_all.parquet, cases_found_pacer.parquet, pilot_screen_pacer.parquet
and run_pacer.json.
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

CONFIG, RAW, ROOT, DEV, LOG = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])
SECTION = "stage3c"
OUT = ROOT / SECTION
config = load_config(CONFIG)
sec = config[SECTION]
cl = CourtListener(config, RAW, max_wait=3600)
uspto = USPTO(config, RAW)

for name in ("cases", "pilot_documents", "pairs"):
    keep = OUT / f"{name}_pre_pacer.parquet"
    if not keep.exists():
        pd.read_parquet(OUT / f"{name}.parquet").to_parquet(keep, index=False)
old_pairs = pd.read_parquet(OUT / "pairs_pre_pacer.parquet")
old_docs_all = pd.read_parquet(OUT / "pilot_documents_pre_pacer.parquet")
old_found = pd.concat([pd.read_parquet(OUT / "cases_found.parquet"), pd.read_parquet(OUT / "cases_found_d5.parquet")],
                      ignore_index=True)
old_screen = pd.concat([pd.read_parquet(OUT / "pilot_screen.parquet"), pd.read_parquet(OUT / "pilot_screen_d5.parquet")],
                       ignore_index=True)
eligible_old = old_screen[old_screen["kept"] & (old_screen["arm_reason"].fillna("") == "")]["docket_id"]


def pats(r):
    return {p for col in ("patent_no", "other_patents") for p in str(r[col] or "").split(";") if p and p != "nan"}


def words5(text):
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(w[i : i + 5]) for i in range(len(w) - 4)}


# The bought documents, one row each, as pilot_documents.parquet holds them.
bought = [json.loads(line) for line in open(LOG)]
bought = pd.DataFrame([b for b in bought if b["kind"] == "pdf" and b.get("filepath_local")])
plan = pd.read_csv(Path(__file__).with_name("stage3c_purchase.csv"), dtype={"docket_id": str})
rows = []
for b in bought.itertuples():
    meta = cl.get(f"dockets/{b.docket}/")
    listed = plan[plan["docket_id"] == b.docket].iloc[0]
    rows.append({"docket_id": b.docket, "court": b.court, "docket_number": b.docket_number,
                 "case_name": listed["case_name"], "judge": meta.get("assigned_to_str") or "",
                 "filing_date": meta.get("date_filed") or "", "cause": meta.get("cause") or "", "role": "statement",
                 "doc_id": str(b.rd), "entry_number": int(b.entry),
                 "attachment_number": float(b.attachment) if b.attachment else float("nan"),
                 "entry_date": listed["entry_date"], "label": (b.short_description if b.attachment else b.description)
                 or listed["label"], "filepath_local": b.filepath_local})
docs = pd.DataFrame(rows)

# Screening, as find_3c.py does it.
excluded = {str(k): v for s in sorted({"pilot", SECTION}) for k, v in (config[s].get("exclude_dockets") or {}).items()}
cases, kept_docs, patents, screen, shingles = [], [], {}, [], {}
for docket_id, mine in docs.groupby("docket_id", sort=False):
    mine = mine.copy()
    first = mine.iloc[0]
    row = {"docket_id": docket_id, "court": first["court"], "case_name": first["case_name"]}
    if docket_id in excluded:
        screen.append(row | {"kept": False, "reason": f"excluded: {excluded[docket_id]}"})
        continue
    texts = dict(zip(mine["doc_id"], (fp.pdf_text(cl.download(p)) for p in mine["filepath_local"]), strict=True))
    mine["text_chars"] = [len(texts[i]) for i in mine["doc_id"]]
    readable = mine[mine["text_chars"] >= sec["min_text_chars"]]
    if readable.empty:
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
    statement_date = readable["entry_date"].max()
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
    shingles[case_id] = words5(joined)
    kept_docs.append(readable.assign(case_id=case_id).drop(columns=["case_name"]))
    screen.append(row | {"kept": True, "reason": ""})

new_found = pd.DataFrame(cases, columns=old_found.columns)
new_found.to_parquet(OUT / "cases_found_pacer.parquet", index=False)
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
    if r["case_id"] in arm_cases or r["case_id"] in set(old_found["case_id"]):
        reasons[r["case_id"]] = "a case of arm 3a or 3b, or screened before"
    elif ps & dev:
        reasons[r["case_id"]] = "shares a patent with the development set: " + ";".join(sorted(ps & dev))
    elif ps & taken:
        reasons[r["case_id"]] = "shares a patent with another arm: " + ";".join(sorted(ps & taken))
eligible = pd.concat([old_found[old_found["docket_id"].isin(eligible_old)],
                      new_found[~new_found["case_id"].isin(reasons)]], ignore_index=True)

# The old cases' statements: find_3c.py's cached searches and find_3c_wide.py's documents (no new request).
old_docs = fp.harvest(cl, config, SECTION).merge(old_found[["docket_id", "case_id"]], on="docket_id")
stmts = pd.concat([old_docs[old_docs["role"] == "statement"], old_docs_all[old_docs_all["role"] == "statement"],
                   new_docs], ignore_index=True).drop_duplicates("doc_id")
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
        "separate": second is not None, "finder": "pacer",
    })
cand = pd.DataFrame(rows)
cand.to_parquet(OUT / "pairs_pacer_all.parquet", index=False)
new_pairs = cand[cand["separate"]] if not cand.empty else cand
new_pairs.to_parquet(OUT / "pairs_pacer.parquet", index=False)
pairs = pd.concat([old_pairs, new_pairs], ignore_index=True)
pairs.to_parquet(OUT / "pairs.parquet", index=False)

in_pairs = set(pairs["case_1"]) | set(pairs["case_2"])
all_found = pd.concat([old_found, new_found], ignore_index=True).drop_duplicates("case_id")
all_found[all_found["case_id"].isin(in_pairs)].to_parquet(OUT / "cases.parquet", index=False)
add_old = old_docs[old_docs["case_id"].isin(in_pairs - set(old_docs_all["case_id"]))].copy()
add_old["text_chars"] = [len(fp.pdf_text(cl.download(f))) for f in add_old["filepath_local"]]
add_old = add_old[add_old["text_chars"] >= sec["min_text_chars"]].drop(columns=["case_name"])
docs_out = pd.concat([old_docs_all, add_old, new_docs], ignore_index=True)
docs_out = docs_out[docs_out["case_id"].isin(in_pairs)].drop_duplicates("doc_id")
docs_out[old_docs_all.columns].to_parquet(OUT / "pilot_documents.parquet", index=False)
scr = pd.DataFrame(screen, columns=["docket_id", "court", "case_name", "kept", "reason"])
scr["arm_reason"] = scr["docket_id"].map({r["docket_id"]: reasons.get(r["case_id"], "") for _, r in new_found.iterrows()})
scr.to_parquet(OUT / "pilot_screen_pacer.parquet", index=False)
run = {
    "command": "pair_3c_pacer.py",
    "created": datetime.now(UTC).isoformat(timespec="seconds"),
    "config_hash": config.hash,
    "documents_bought": int(len(bought)),
    "dollars": round(float(bought["price"].sum()), 2),
    "dockets_bought": int(docs["docket_id"].nunique()),
    "new_cases_found": len(new_found),
    "new_cases_eligible": int(len(new_found) - len(reasons)),
    "new_patents_in_two_or_more_cases": int(len(cand)),
    "new_pairs": int(len(new_pairs)),
    "pairs_total": int(len(pairs)),
    "cases_to_extract": len(in_pairs - set(old_pairs["case_1"]) - set(old_pairs["case_2"])),
}
(OUT / "run_pacer.json").write_text(json.dumps(run, indent=2) + "\n")
pd.set_option("display.width", 200)
print(scr["reason"].str.split(":").str[0].value_counts().to_string())
print(pd.Series(reasons, dtype=str).str.split(":").str[0].value_counts().to_string())
if not new_pairs.empty:
    print(new_pairs.drop(columns=["separate", "finder"]).to_string(index=False))
print(json.dumps(run, indent=2))
