"""Arm 3c: price the PACER purchases that could add serially asserted patents. Buys nothing.

Usage: python price_3c_pacer.py CONFIG RAW_DIR DATA_ROOT DEV_EXPORT_CSV
Michael asked on 2026-10-27 for a price before any purchase. The free RECAP
supply gave arm 3c 29 pairs (D3 and D5's finders). A patent's second case may
still have a joint statement that only PACER sells. This script:

1. searches RECAP, in the four courts and without `available_only`, for the
   patents of the arm's eligible cases that no pair holds, 15 patent numbers to
   a query (a number matches only in a filing RECAP holds, often a complaint);
2. keeps dockets neither finder screened, ties each to the seed patents that
   its matching filings name (regex on the free PDFs), and drops those naming a
   development or arm 3a/3b patent;
3. lists each kept docket's joint claim construction statements (`classify`),
   free or not, from one docket-filtered search;
4. prices each unavailable statement at $0.10 a page, capped at $3.00 (PACER's
   rate), or at the cap when RECAP lacks a page count.

A patent becomes a candidate when an eligible free case and a new docket with
a statement, or two new dockets with statements, assert it and no docket entry
of either cites the other's docket number. Writes DATA_ROOT/stage3c/pacer_price/
(dockets.parquet, statements.parquet, candidates.parquet, buy_plan.parquet,
run.json). Since one statement per docket suffices and several candidates
share a docket, buy_plan.parquet lists each docket (or docket pair) once with
the one document to buy, ranked by cost per patent. Reads no
statement's text.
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

CONFIG, RAW, ROOT, DEV = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
C = ROOT / "stage3c"
OUT = C / "pacer_price"
OUT.mkdir(exist_ok=True)
config = load_config(CONFIG)
wide = config["stage3c"]["wide"]
cl = CourtListener(config, RAW, max_wait=3600)
BATCH, PAGES, CAP, PER_PAGE = 15, 5, 3.00, 0.10


def pats(r):
    return {p for col in ("patent_no", "other_patents") for p in str(r[col] or "").split(";") if p and p != "nan"}


def fmt(n):
    if n.startswith("RE"):
        d = n[2:]
        return f'"RE{d[:-3]},{d[-3:]}"'
    return '"' + f"{int(n):,}" + '"'


def search(q, pages, **params):
    for attempt in range(4):
        try:
            return cl.search_recap(q, court=wide["courts"], max_pages=pages, page_size=20, **params)
        except httpx.HTTPError as exc:
            print(f"search failed ({type(exc).__name__}); attempt {attempt + 1}", flush=True)
            time.sleep(30 * (attempt + 1))
    raise RuntimeError(f"search kept failing: {q[:80]}")


found = pd.concat([pd.read_parquet(C / "cases_found.parquet"), pd.read_parquet(C / "cases_found_d5.parquet")],
                  ignore_index=True)
screen = pd.concat([pd.read_parquet(C / "pilot_screen.parquet"), pd.read_parquet(C / "pilot_screen_d5.parquet")],
                   ignore_index=True)
pairs = pd.read_parquet(C / "pairs.parquet")
eligible = found[found["docket_id"].isin(screen.loc[screen["kept"] & (screen["arm_reason"].fillna("") == ""),
                                                     "docket_id"])]
seeds = sorted({p for _, r in eligible.iterrows() for p in pats(r)} - set(pairs["patent_no"]))
dev = set(pd.read_csv(DEV, dtype={"patent": str})["patent"])
taken = {p for arm in ("stage3a", "stage3b") for _, r in pd.read_parquet(ROOT / arm / "cases.parquet").iterrows()
         for p in pats(r)}
excluded = {str(k) for s in ("pilot", "stage3c") for k in (config[s].get("exclude_dockets") or {})}
seen = set(screen["docket_id"].astype(str)) | excluded

# 1-2. Dockets that name a seed patent in a filing RECAP holds.
STEP1 = OUT / "dockets.parquet"
if STEP1.exists():  # step 1 parses many PDFs; a restart reuses its table
    dockets = pd.read_parquet(STEP1)
else:
    hits = {}
    try:
        for i in range(0, len(seeds), BATCH):
            group = seeds[i : i + BATCH]
            for d in search("(" + " OR ".join(fmt(n) for n in group) + ")", PAGES):
                did = str(d["docket_id"])
                if did in seen:
                    continue
                named = set()
                for doc in d.get("recap_documents", []):
                    if doc.get("filepath_local"):
                        try:
                            named |= set(fp.patent_numbers(fp.pdf_text(cl.download(doc["filepath_local"]))))
                        except httpx.HTTPStatusError:  # a few RECAP paths are missing from the bucket
                            continue
                h = hits.setdefault(did, {"docket_id": did, "court": d["court_id"], "docket_number": d["docketNumber"],
                                          "case_name": re.sub(r"<[^>]+>", "", d["caseName"]).strip(), "named": set()})
                h["named"] |= named
    except BudgetExhausted as exc:
        sys.exit(f"Stopped in the patent searches: {exc}. Rerun; cached searches are free.")
    dockets = pd.DataFrame(hits.values())
    dockets["seeds"] = [";".join(sorted(n & set(seeds))) for n in dockets["named"]]
    dockets["excluded_patents"] = [";".join(sorted(n & (dev | taken))) for n in dockets["named"]]
    dockets["named"] = [";".join(sorted(n)) for n in dockets["named"]]
keep = dockets[(dockets["seeds"] != "") & (dockets["excluded_patents"] == "")]
if not STEP1.exists():
    dockets.to_parquet(STEP1, index=False)
print(f"{len(dockets)} new dockets name a seed patent in a free filing; {len(keep)} kept", flush=True)

# 3. Each kept docket's joint statements, free or not.
rows = []
try:
    for d in keep.itertuples():
        for r in search(f'docket_id:{d.docket_id} AND "joint claim construction"', 1):
            for doc in r.get("recap_documents", []):
                if fp.classify(doc) != "statement":
                    continue
                pages = doc.get("page_count")
                rows.append({"docket_id": d.docket_id, "doc_id": str(doc["id"]),
                             "entry_number": doc.get("entry_number"), "attachment_number": doc.get("attachment_number"),
                             "entry_date": doc.get("entry_date_filed") or "", "label": fp._label(doc)[:300],
                             "available": bool(doc.get("filepath_local")), "page_count": pages,
                             "price": 0.0 if doc.get("filepath_local") else
                             (min(CAP, PER_PAGE * pages) if pages else CAP)})
except BudgetExhausted as exc:
    sys.exit(f"Stopped in the docket searches: {exc}. Rerun; cached searches are free.")
stmts = pd.DataFrame(rows, columns=["docket_id", "doc_id", "entry_number", "attachment_number", "entry_date",
                                    "label", "available", "page_count", "price"])

# 4. Candidate patents and the cheapest purchase that pairs each.
def number(docket_number):
    return re.sub(r"^\d+:", "", str(docket_number))


labels = stmts.groupby("docket_id")["label"].agg(" ".join).to_dict()
cost = stmts[~stmts["available"]].groupby("docket_id")["price"].sum()
with_stmt = keep[keep["docket_id"].isin(stmts["docket_id"])].copy()
with_stmt["cost"] = with_stmt["docket_id"].map(cost).fillna(0.0)
cands = []
for n in seeds:
    old = eligible[[n in pats(r) for _, r in eligible.iterrows()]]
    new = with_stmt[with_stmt["seeds"].str.split(";").apply(lambda s, n=n: n in s)]
    new = new[[not any(number(o.split("-", 1)[1]) in labels.get(r.docket_id, "") for o in old["case_id"])
               for r in new.itertuples()]]
    if len(old) + len(new) < 2 or new.empty:
        continue
    order = new.sort_values("cost")
    need = 1 if len(old) else 2
    cands.append({"patent_no": n, "free_cases": ";".join(old["case_id"]), "new_dockets": ";".join(
        f"{r.court}-{r.docket_number}" for r in order.itertuples()), "cost_to_pair": float(order["cost"].head(need).sum()),
        "documents_to_pair": int(sum(((stmts["docket_id"] == r.docket_id) & ~stmts["available"]).sum()
                                     for r in order.head(need).itertuples()))})
cands = pd.DataFrame(cands, columns=["patent_no", "free_cases", "new_dockets", "cost_to_pair", "documents_to_pair"])


# 5. One statement per docket suffices; dockets shared by several candidates are bought once.
def pick(docs):
    """The document to buy: a statement before a chart before a brief, never an appendix, then the cheapest."""
    lab = docs["label"].str.lower()
    rank = (lab.str.contains("appendix|exhibit") * 3 + ~lab.str.contains("statement") * 1
            + ~lab.str.contains("statement|chart") * 1)
    return docs.assign(rank=rank).sort_values(["rank", "price"]).iloc[0]


cid = dict(zip(with_stmt["court"] + "-" + with_stmt["docket_number"].astype(str), with_stmt["docket_id"], strict=True))
cands["buy"] = [r.new_dockets.split(";")[0] if r.free_cases else ";".join(r.new_dockets.split(";")[:2])
                for r in cands.itertuples()]
plan_rows = []
for key, g in cands.groupby("buy"):
    chosen = [pick(stmts[(stmts["docket_id"] == cid[k]) & ~stmts["available"]]) for k in key.split(";")]
    plan_rows.append({"buy": key, "patents": len(g), "patent_nos": ";".join(g["patent_no"]),
                      "free_cases": ";".join(sorted(set(";".join(g["free_cases"]).split(";")))),
                      "doc_ids": ";".join(c["doc_id"] for c in chosen), "labels": " | ".join(c["label"][:120] for c in chosen),
                      "cost": float(sum(c["price"] for c in chosen))})
buy = pd.DataFrame(plan_rows)
buy = buy.assign(per_patent=buy["cost"] / buy["patents"]).sort_values(["per_patent", "patents"], ascending=[True, False])
buy["cumulative_patents"], buy["cumulative_cost"] = buy["patents"].cumsum(), buy["cost"].cumsum()

dockets.to_parquet(OUT / "dockets.parquet", index=False)
stmts.to_parquet(OUT / "statements.parquet", index=False)
cands.to_parquet(OUT / "candidates.parquet", index=False)
buy.to_parquet(OUT / "buy_plan.parquet", index=False)
run = {"command": "price_3c_pacer.py", "created": datetime.now(UTC).isoformat(timespec="seconds"),
       "seed_patents": len(seeds), "courtlistener_requests": cl.api.requests_made,
       "new_dockets_naming_a_seed": int(len(keep)), "of_them_with_a_statement": int(len(with_stmt)),
       "candidate_patents": int(len(cands)),
       "dockets_to_buy": int(buy["buy"].str.split(";").explode().nunique()),
       "cost_one_statement_per_docket": round(float(buy["cost"].sum()), 2),
       "unpriced_statements_at_cap": int((~stmts["available"] & stmts["page_count"].isna()).sum())}
(OUT / "run.json").write_text(json.dumps(run, indent=2) + "\n")
pd.set_option("display.width", 220)
print(buy.drop(columns=["patent_nos", "labels"]).to_string(index=False))
print(json.dumps(run, indent=2))
