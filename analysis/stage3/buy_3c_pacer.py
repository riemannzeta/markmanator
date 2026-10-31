"""D5, change 6: buy the arm 3c statements Michael approved on 2026-10-30 (20 dockets, at most $58).

Usage: python buy_3c_pacer.py LIST_CSV LOG_JSONL [--go]
LIST_CSV is analysis/stage3/stage3c_purchase.csv: the 20 dockets that pair the
most candidate patents per dollar (price_3c_pacer.py's buy_plan.parquet), with
three rows of the top 20 that are no statement marked `skip` and replaced by
the next three. Uses CourtListener's RECAP fetch API with the PACER login in
PACER_USERNAME and PACER_PASSWORD, so each purchase also lands in RECAP.

First pass: each listed document, in rank order. Second pass, while money
remains: the attachments of each listed entry that hold its exhibits, charts
or term lists (a Texas or California statement often puts the disputed terms
in its Exhibit A), after fetching the entry's attachment page, which PACER
gives free. PACER charges $0.10 a page, at most $3.00 a document; the script
counts what each purchase cost from its page count and buys nothing that could
take the total past $58 (an unpriced document counts at the cap). Without
--go it prints the plan and buys nothing. Reads no document's text.
"""

import json
import os
import re
import sys
import time

import httpx
import pandas as pd

LIST, LOG = sys.argv[1:3]
GO = "--go" in sys.argv
BUDGET, CAP, PER_PAGE = 58.00, 3.00, 0.10
EXTRA = re.compile(r"exhibit|appendix|chart|terms", re.I)
cl = httpx.Client(
    base_url="https://www.courtlistener.com/api/rest/v4/",
    headers={"Authorization": f"Token {os.environ['COURTLISTENER_API_KEY']}"},
    timeout=60,
)
LOGIN = {"pacer_username": os.environ.get("PACER_USERNAME", ""), "pacer_password": os.environ.get("PACER_PASSWORD", "")}


def log(row):
    with open(LOG, "a") as f:
        f.write(json.dumps(row) + "\n")


def get(path, **params):
    for attempt in range(5):
        time.sleep(4.5 * (attempt + 1))  # Tier 2 allows 15 requests a minute
        r = cl.get(path, params=params)
        if r.status_code < 500:  # CourtListener sometimes answers 502 while a fetch runs
            break
    r.raise_for_status()
    return r.json()


def entry_docs(docket, number):
    return [d for e in get("docket-entries/", docket=docket, entry_number=number).get("results", [])
            for d in e["recap_documents"]]


def fetch(kind, rd):
    """POST one RECAP fetch and wait for it; returns the final record."""
    r = cl.post("recap-fetch/", data={"request_type": kind, "recap_document": rd, **LOGIN})
    r.raise_for_status()
    q = r.json()
    for i in range(90):
        if q.get("status") in (2, 3):
            break
        if kind == 2 and i % 3 == 2 and get(f"recap-documents/{rd}/").get("filepath_local"):
            break  # the PDF arrived although the fetch record still says queued or retrying
        time.sleep(10)
        q = get(f"recap-fetch/{q['id']}/")
    return q


def price(doc):
    pages = doc.get("page_count")
    return min(CAP, PER_PAGE * pages) if pages else CAP


done = set()
if os.path.exists(LOG):  # a rerun skips what an earlier run bought
    done = {str(json.loads(line)["rd"]) for line in open(LOG) if '"kind": "pdf"' in line}
spent = sum(json.loads(line).get("price", 0) for line in open(LOG)) if os.path.exists(LOG) else 0.0


def buy(row, doc, why):
    global spent
    rd = str(doc["id"])
    if rd in done:
        return
    if doc.get("is_available") or doc.get("filepath_local"):
        print(f"  free already: {row.court} {row.docket_number} rd {rd}")
        if GO:  # logged so that pair_3c_pacer.py reads it with the bought documents
            done.add(rd)
            log({"docket": str(row.docket_id), "court": row.court, "docket_number": row.docket_number,
                 "rank": int(row.rank), "entry": int(row.entry_number), "attachment": doc.get("attachment_number"),
                 "rd": rd, "kind": "pdf", "why": why + ", free before purchase", "status": None, "message": "",
                 "page_count": doc.get("page_count"), "price": 0.0, "filepath_local": doc.get("filepath_local") or "",
                 "description": doc.get("description") or "", "short_description": doc.get("short_description") or ""})
        return
    if spent + price(doc) > BUDGET:
        print(f"  budget: not buying {row.court} {row.docket_number} rd {rd} (spent ${spent:.2f})")
        return
    print(f"  buy ({why}): {row.court} {row.docket_number} #{doc.get('entry_number', row.entry_number)} "
          f"att {doc.get('attachment_number')} rd {rd}, at most ${price(doc):.2f}")
    if not GO:
        spent += price(doc)
        return
    q = fetch(2, rd)
    after = get(f"recap-documents/{rd}/")
    cost = price(after) if after.get("filepath_local") else 0.0
    spent += cost
    done.add(rd)
    log({"docket": str(row.docket_id), "court": row.court, "docket_number": row.docket_number, "rank": int(row.rank),
         "entry": int(row.entry_number), "attachment": after.get("attachment_number"), "rd": rd, "kind": "pdf",
         "why": why, "status": q.get("status"), "message": q.get("message"), "page_count": after.get("page_count"),
         "price": cost, "filepath_local": after.get("filepath_local") or "",
         "description": after.get("description") or "", "short_description": after.get("short_description") or ""})
    print(f"    status {q.get('status')}: {q.get('message')}; {after.get('page_count')} pages, ${cost:.2f}")


plan = pd.read_csv(LIST, dtype={"docket_id": str, "doc_id": str}).fillna({"skip": ""})
plan = plan[plan["skip"] == ""].sort_values("rank")
print(f"First pass: {len(plan)} listed documents")
for row in plan.itertuples():
    buy(row, get(f"recap-documents/{row.doc_id}/"), "listed")
print(f"Second pass: exhibits and charts of the listed entries (spent ${spent:.2f})")
for row in plan.itertuples():
    if "attachments:" not in str(row.label).lower() or not pd.isna(row.attachment_number):
        continue
    docs = entry_docs(row.docket_id, int(row.entry_number))
    if len(docs) <= 1 and docs:
        print(f"{row.court} {row.docket_number}: attachment page for #{row.entry_number}")
        if GO:
            q = fetch(3, docs[0]["id"])
            log({"docket": str(row.docket_id), "entry": int(row.entry_number), "kind": "attachment_page",
                 "rd": docs[0]["id"], "status": q.get("status"), "message": q.get("message"), "price": 0.0})
            docs = entry_docs(row.docket_id, int(row.entry_number))
    for d in docs:
        if d.get("attachment_number") and EXTRA.search(d.get("description") or d.get("short_description") or ""):
            buy(row, d, "attachment")
print(f"{'spent' if GO else 'would spend at most'} ${spent:.2f}")
