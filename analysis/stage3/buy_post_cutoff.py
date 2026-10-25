"""D3 arm 3b: buy the post-cutoff statements Michael approved on 2026-10-25 (25 documents, at most $75).

Usage: python buy_post_cutoff.py LIST_CSV DEV_DOCKETS_JSON LOG_JSONL [--go]
Uses CourtListener's RECAP fetch API with the PACER login in PACER_USERNAME and
PACER_PASSWORD, so each purchase also lands in RECAP. Skips the dockets of
development cases and any document already free. For an entry with attachments,
first fetches its attachment page (free on PACER) so the attachments get ids.
Without --go it prints the plan and buys nothing. Reads no document's text.
"""

import json
import os
import sys
import time

import httpx
import pandas as pd

LIST, DEV, LOG = sys.argv[1:4]
GO = "--go" in sys.argv
CAP = 25
cl = httpx.Client(
    base_url="https://www.courtlistener.com/api/rest/v4/",
    headers={"Authorization": f"Token {os.environ['COURTLISTENER_API_KEY']}"},
    timeout=60,
)
LOGIN = {"pacer_username": os.environ["PACER_USERNAME"], "pacer_password": os.environ["PACER_PASSWORD"]}


def log(row):
    with open(LOG, "a") as f:
        f.write(json.dumps(row) + "\n")


def entry_docs(docket, number):
    time.sleep(4.5)  # Tier 2 allows 15 requests a minute
    r = cl.get("docket-entries/", params={"docket": docket, "entry_number": number})
    r.raise_for_status()
    j = r.json()
    return [d for e in j.get("results", []) for d in e["recap_documents"]]


def fetch(kind, rd):
    """POST one RECAP fetch and wait for it; returns the final record."""
    r = cl.post("recap-fetch/", data={"request_type": kind, "recap_document": rd, **LOGIN})
    r.raise_for_status()
    q = r.json()
    for _ in range(90):
        if q.get("status") in (2, 3):
            break
        time.sleep(10)
        q = cl.get(f"recap-fetch/{q['id']}/").json()
    return q


dev = json.load(open(DEV))
pc = pd.read_csv(LIST)
pc["docket"] = pc["url"].str.rstrip("/").str.split("/").str[-1]
bought = 0
for r in pc.itertuples():
    if r.docket in dev:
        print(f"skip {r.court} {r.docket_number}: development case {dev[r.docket]}")
        continue
    docs = entry_docs(r.docket, int(r.entry_number))
    if r.attachments and len(docs) <= 1 and docs:
        print(f"{r.court} {r.docket_number}: attachment page for #{r.entry_number}")
        if GO:
            q = fetch(3, docs[0]["id"])
            log({"docket": r.docket, "entry": int(r.entry_number), "kind": "attachment_page", "rd": docs[0]["id"],
                 "status": q.get("status"), "message": q.get("message")})
            docs = entry_docs(r.docket, int(r.entry_number))
    for d in docs:
        if d.get("is_available"):
            print(f"  free already: {r.court} {r.docket_number} #{r.entry_number} att {d.get('attachment_number')}")
            continue
        if bought >= CAP:
            print("  cap reached; not buying", d["id"])
            continue
        bought += 1
        print(f"  buy {bought:2d}: {r.court} {r.docket_number} #{r.entry_number} att {d.get('attachment_number')}"
              f" (rd {d['id']})")
        if GO:
            q = fetch(2, d["id"])
            log({"docket": r.docket, "court": r.court, "docket_number": r.docket_number, "entry": int(r.entry_number),
                 "attachment": d.get("attachment_number"), "rd": d["id"], "kind": "pdf", "status": q.get("status"),
                 "message": q.get("message")})
            print(f"    status {q.get('status')}: {q.get('message')}")
print(f"{'bought' if GO else 'would buy'} {bought} documents")
