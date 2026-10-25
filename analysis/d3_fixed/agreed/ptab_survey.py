"""Task C, stakes proxy: PTAB trials, petitions and patent-owner papers for the 219 patents.

Usage: python ptab_survey.py EXPORT_CSV WORK_DIR
Model-free. Lists every PTAB trial on each patent of the per-term table and
each trial's papers (USPTO Open Data Portal, one request per 1.5 s), labels
the papers with analysis/ipr/scripts/classify.py, and downloads

- every petition, whose claim construction section the stakes proxy reads;
- every patent owner's paper (preliminary response, response, sur-replies) on
  the patents that carry an agreed term, which the record check reads.

API JSON is cached under WORK_DIR/json; the pilot survey's cache
(data/raw/ptab/json) is read first, so no pilot listing is asked again. PDFs
already under data/raw/ptab are linked, not fetched: each file URL may be
requested only 20 times a year. New PDFs land in WORK_DIR/ptab/<trial>/.
Writes WORK_DIR/trials.parquet and WORK_DIR/papers.parquet.
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, "/mnt/project-files/markmanator/analysis/ipr/scripts")
from classify import label  # noqa: E402

CSV, W = Path(sys.argv[1]), Path(sys.argv[2])
ROOT = "https://api.uspto.gov/api/v1/patent/trials/"
OLD = Path("/mnt/project-files/markmanator/data/raw/ptab")
(W / "json").mkdir(parents=True, exist_ok=True)
KEY = os.environ["USPTO_ODP_API_KEY"]
api = httpx.Client(headers={"X-API-KEY": KEY}, timeout=60, follow_redirects=False)
cdn = httpx.Client(timeout=180)
last = [0.0]
PO = {"po_preliminary_response", "po_prelim_sur_reply", "po_response", "po_sur_reply"}


def pace():
    wait = 1.5 - (time.time() - last[0])
    if wait > 0:
        time.sleep(wait)
    last[0] = time.time()


def get(url, params, cache):
    for root in (OLD / "json", W / "json"):
        if (root / cache).exists():
            return json.loads((root / cache).read_text())
    for attempt in range(8):
        pace()
        try:
            r = api.get(url, params=params)
        except httpx.HTTPError as e:
            print("net error", e, file=sys.stderr, flush=True)
            time.sleep(5 * 2**attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            print(r.status_code, "backing off", 5 * 2**attempt, file=sys.stderr, flush=True)
            time.sleep(5 * 2**attempt)
            continue
        if r.status_code == 404:
            body = {"count": 0}
        else:
            r.raise_for_status()
            body = r.json()
        (W / "json" / cache).write_text(json.dumps(body))
        return body
    raise RuntimeError(f"gave up on {url} {params}")


u = pd.read_csv(CSV, dtype={"patent": str})
patents = sorted(u["patent"].unique())
agreed_patents = set(u.loc[u["category"] == "agreed", "patent"])
trials, docs = [], []
for pn in patents:
    body = get(ROOT + "proceedings/search", {"q": f"patentOwnerData.patentNumber:{pn}", "limit": 100}, f"proc_{pn}.json")
    for t in body.get("patentTrialProceedingDataBag") or []:
        m = t.get("trialMetaData") or {}
        trials.append({
            "patent_no": pn, "trial_number": t["trialNumber"], "trial_type": m.get("trialTypeCode"),
            "status": m.get("trialStatusCategory"), "petition_filing_date": m.get("petitionFilingDate"),
            "institution_decision_date": m.get("institutionDecisionDate"),
            "petitioner": (t.get("regularPetitionerData") or {}).get("realPartyInInterestName"),
            "patent_owner": (t.get("patentOwnerData") or {}).get("realPartyInInterestName"),
        })
    print("patent", pn, body.get("count"), flush=True)

for t in trials:
    tn, offset, bag = t["trial_number"], 0, []
    while True:
        body = get(ROOT + "documents/search", {"q": f"trialNumber:{tn}", "limit": 100, "offset": offset},
                   f"docs_{tn}_{offset}.json")
        page = body.get("patentTrialDocumentDataBag") or []
        bag += page
        offset += len(page)
        if not page or offset >= body.get("count", 0):
            break
    for x in bag:
        d = x.get("documentData") or {}
        docs.append({
            "patent_no": t["patent_no"], "trial_number": tn, "doc_id": str(d.get("documentIdentifier")),
            "doc_number": d.get("documentNumber"), "filing_date": (d.get("documentFilingDate") or "")[:10],
            "party": d.get("filingPartyCategory"), "category": d.get("documentCategory"),
            "title": d.get("documentTitleText"), "size_bytes": d.get("documentSizeQuantity"),
            "url": d.get("fileDownloadURI"),
        })
    print("trial", tn, len(bag), flush=True)

trials = pd.DataFrame(trials)
trials.to_parquet(W / "trials.parquet")
docs = label(pd.DataFrame(docs))
want = docs[(docs["kind"] == "petition") | (docs["kind"].isin(PO) & docs["patent_no"].isin(agreed_patents))]
want = want[want["url"].notna()].drop_duplicates(["patent_no", "doc_id"])
print(len(want), "papers wanted:", want["kind"].value_counts().to_dict(), flush=True)

paths = {}
for r in want.drop_duplicates("doc_id").itertuples():
    dest = W / "ptab" / r.trial_number / f"{r.doc_id}.pdf"
    old = OLD / r.trial_number / f"{r.doc_id}.pdf"
    if old.exists() and old.stat().st_size > 0:
        paths[r.doc_id] = str(old)
        continue
    if dest.exists() and dest.stat().st_size > 0:
        paths[r.doc_id] = str(dest)
        continue
    dest.parent.mkdir(parents=True, exist_ok=True)
    resp = None
    for attempt in range(6):
        pace()
        try:
            resp = api.get(r.url)
        except httpx.HTTPError:
            time.sleep(5 * 2**attempt)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(5 * 2**attempt)
            continue
        break
    if resp is None or resp.status_code != 302:
        print("FAIL", r.trial_number, r.doc_id, getattr(resp, "status_code", None), flush=True)
        continue
    try:
        got = cdn.get(resp.headers["location"])
    except httpx.HTTPError as e:
        print("FAIL cdn", r.trial_number, r.doc_id, e, flush=True)
        continue
    if got.status_code != 200 or not got.content.startswith(b"%PDF"):
        print("FAIL cdn", r.trial_number, r.doc_id, got.status_code, flush=True)
        continue
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(got.content)
    tmp.rename(dest)
    paths[r.doc_id] = str(dest)
    print("ok", r.trial_number, r.doc_id, r.kind, len(got.content), flush=True)

want = want.assign(path=want["doc_id"].map(paths))
want.to_parquet(W / "papers.parquet")
print("papers on disk:", int(want["path"].notna().sum()), "of", len(want))
