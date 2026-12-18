import json
from pathlib import Path

import httpx
import pandas as pd
import pytest

from markmanator.config import load_config
from markmanator.ingest import pilot
from markmanator.ingest.courtlistener import CourtListener
from markmanator.ingest.http import BudgetExhausted, CachedClient, RateLimiter
from markmanator.ingest.pilot import asserted_patents, classify, is_software, paired_dockets
from markmanator.ingest.uspto import USPTO, normalize_patent_no, summarize


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def test_limiter_waits_inside_a_window_and_refuses_long_waits(tmp_path):
    clock = Clock()
    log = tmp_path / "requests.log"
    limiter = RateLimiter([[2, 60], [3, 3600]], log, max_wait=120, clock=clock, sleep=clock.sleep)
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()  # third in a minute: sleeps out the minute window
    assert clock.slept == [60.0]
    assert limiter.remaining() == {"60s": 1, "3600s": 0}
    # A fresh limiter reads the shared log, so a second run inherits the budget.
    again = RateLimiter([[2, 60], [3, 3600]], log, max_wait=120, clock=clock, sleep=clock.sleep)
    with pytest.raises(BudgetExhausted):
        again.acquire()


def test_cached_client_serves_repeats_from_disk_and_caches_404(tmp_path):
    hits = []

    def handler(request):
        hits.append(str(request.url))
        if "missing" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, json={"n": len(hits)})

    client = CachedClient(tmp_path, transport=httpx.MockTransport(handler))
    assert client.get_json("https://x.test/a", {"q": 1}) == {"n": 1}
    assert client.get_json("https://x.test/a", {"q": 1}) == {"n": 1}
    assert client.get_json("https://x.test/missing", missing_ok=True) == {}
    assert client.get_json("https://x.test/missing", missing_ok=True) == {}
    assert len(hits) == 2
    with pytest.raises(httpx.HTTPStatusError):
        client.get_json("https://x.test/missing/other")


def test_cached_client_backs_off_on_429(tmp_path):
    responses = [httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={})]
    clock = Clock()
    client = CachedClient(
        tmp_path,
        transport=httpx.MockTransport(lambda request: responses.pop(0)),
        sleep=clock.sleep,
    )
    assert client.get_json("https://x.test/a") == {}
    assert clock.slept == [7.0]


def test_courtlistener_pages_search_and_sends_token(tmp_path, monkeypatch):
    monkeypatch.delenv("COURTLISTENER_API_TOKEN", raising=False)
    monkeypatch.setenv("COURTLISTENER_API_KEY", "secret")
    seen = []

    def handler(request):
        seen.append(request.headers.get("Authorization"))
        if "cursor" in str(request.url):
            return httpx.Response(200, json={"results": [{"docket_id": 2}], "next": None})
        nxt = "https://www.courtlistener.com/api/rest/v4/search/?cursor=abc"
        return httpx.Response(200, json={"results": [{"docket_id": 1}], "next": nxt})

    cl = CourtListener(load_config(), tmp_path, transport=httpx.MockTransport(handler))
    results = cl.search_recap('"x"', court="cand", max_pages=3)
    assert [r["docket_id"] for r in results] == [1, 2]
    assert seen == ["Token secret", "Token secret"]


def test_uspto_application_and_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("USPTO_ODP_API_KEY", "k")
    record = {
        "applicationNumberText": "12272570",
        "applicationMetaData": {
            "patentNumber": "8566960",
            "cpcClassificationBag": ["G06F  21/73", "G06F  21/10"],
            "filingDate": "2008-11-17",
        },
    }

    def handler(request):
        assert request.headers["X-API-KEY"] == "k"
        if "8566960" in str(request.url):
            return httpx.Response(200, json={"count": 1, "patentFileWrapperDataBag": [record]})
        return httpx.Response(404)

    uspto = USPTO(load_config(), tmp_path, transport=httpx.MockTransport(handler))
    assert uspto.application("8,566,960") == record
    assert uspto.application("1,234,567") is None
    summary = summarize(record)
    assert summary["cpc"] == ["G06F 21/73", "G06F 21/10"]
    assert is_software(summary["cpc"], ["G06F", "H04L"])
    assert not is_software(["A61K 31/47"], ["G06F"])
    assert normalize_patent_no("RE45,123") == "RE45123"


@pytest.mark.parametrize(
    "doc, role",
    [
        ({"description": "Joint Claim Construction and Prehearing Statement by X."}, "statement"),
        (
            {"description": "JOINT CLAIM CONSTRUCTION BRIEF filed by Y. (Attachments: # 1)"},
            "statement",
        ),
        (
            {
                "attachment_number": 1,
                "short_description": "Exhibit A - Joint Claim Construction Chart",
                "description": "NOTICE by X",
            },
            "statement",
        ),
        ({"description": "STIPULATION to amend Joint Claim Construction Statement"}, None),
        ({"description": "CLAIM CONSTRUCTION ORDER. Signed by Judge A on 1/2/2024."}, "order"),
        ({"description": "ORDER CONSTRUING DISPUTED CLAIM TERMS. Signed by Judge B."}, "order"),
        (
            {
                "description": "ORDER denying Motion for Reconsideration of Claim "
                "Construction Order. Signed by Judge C."
            },
            None,
        ),
        ({"description": "Brief re Claim Construction Order filed by Z"}, None),
    ],
)
def test_classify(doc, role):
    assert classify(doc) == role


def test_asserted_patents_prefer_short_forms_over_cited_art():
    text = (
        "U.S. Patent No. 7,519,814 ('814 patent). The '814 patent claims... the '814 patent "
        "teaches... the '814 patent. Prior art: U.S. Patent No. 6,357,042."
    )
    assert asserted_patents(text) == ["7519814"]
    # No short forms: numbers named twice in full count as asserted.
    plain = "the Asserted Patent, U.S. Patent No. 8,549,339 ... Patent No. 8,549,339; 5,000,001"
    assert asserted_patents(plain) == ["8549339"]
    # D4's arm 3b: a Texas P.R. 4-3 statement names each asserted patent once.
    once = "Plaintiff asserts U.S. Patent Nos. 7,120,832 and 7,640,332 ('832 patent)."
    assert asserted_patents(once) == []
    assert sorted(asserted_patents(once, min_full=1)) == ["7120832", "7640332"]
    # Short forms that match no full number mark the full numbers as cited art.
    art = "the '881 patent ... the '881 patent ... the '881 patent; see U.S. Patent No. 12,115,303."
    assert asserted_patents(art, min_full=1) == []


def test_is_software_none_admits_every_field():
    assert is_software(["A61K 31/47"], None)
    assert is_software([], None)
    assert not is_software([], ["G06F"])


def test_paired_dockets_need_both_roles_and_alternate_courts():
    docs = pd.DataFrame(
        [
            ("1", "cand", "order", "2024-01-01"),
            ("1", "cand", "statement", "2023-06-01"),
            ("2", "cand", "order", "2025-01-01"),
            ("2", "cand", "statement", "2024-06-01"),
            ("3", "txed", "order", "2020-01-01"),
            ("3", "txed", "statement", "2019-06-01"),
            ("4", "txed", "statement", "2025-06-01"),
        ],
        columns=["docket_id", "court", "role", "entry_date"],
    )
    assert paired_dockets(docs) == ["2", "3", "1"]
    # The test split's dockets lead, whatever their court.
    assert paired_dockets(docs, first_after="2024-01-01") == ["2", "1", "3"]


def test_validation_searches_recent_filings_in_every_court():
    overlay = Path(__file__).parents[1] / "configs" / "validation.yaml"
    section = load_config(overlay)["validation"]
    searches = pilot._searches(section)
    assert len(searches) == len(section["courts"]) * 2 + 2
    recent = {query: params for court, query, _, params in searches if court is None}
    since = sorted(p["entry_date_filed_after"] for p in recent.values())
    assert since == ["2025-07-01", "2026-07-01"]


def test_config_lists_both_courtlistener_env_names():
    names = load_config()["sources"]["courtlistener"]["token_env"]
    assert "COURTLISTENER_API_KEY" in names
    json.dumps(names)


def test_tier2_overlay_changes_only_courtlistener_limits():
    overlay = Path(__file__).parents[1] / "configs" / "courtlistener_tier2.yaml"
    default, tier2 = load_config(), load_config(overlay)
    assert tier2["sources"]["courtlistener"]["rate_limits"] == [[14, 60], [150, 3600], [600, 86400]]
    tier2.data["sources"]["courtlistener"]["rate_limits"] = default["sources"]["courtlistener"][
        "rate_limits"
    ]
    assert tier2.data == default.data


def test_packaged_config_hash_matches_the_phase2_posteriors():
    # The Phase 2 posteriors store this hash, and `aggregate --check` compares
    # it; new settings belong in an overlay under configs/.
    assert load_config().hash == "73926986f0038f99"


def test_find_pilot_skips_excluded_dockets_before_fetching(monkeypatch):
    docs = pd.DataFrame(
        [
            ("7", "txed", "Netlist v. Micron", "order", "2023-10-22"),
            ("7", "txed", "Netlist v. Micron", "statement", "2023-07-05"),
        ],
        columns=["docket_id", "court", "case_name", "role", "entry_date"],
    )
    monkeypatch.setattr(pilot, "harvest", lambda cl, config, section="pilot": docs)
    config = load_config()
    config["pilot"]["exclude_dockets"] = {7: "no free term chart"}
    # Neither client is touched: an excluded docket costs no requests.
    result = pilot.find_pilot(None, None, config)
    assert result.cases.empty
    assert result.screen.to_dict("records") == [
        {
            "docket_id": "7",
            "court": "txed",
            "case_name": "Netlist v. Micron",
            "kept": False,
            "reason": "excluded: no free term chart",
        }
    ]


def test_statement_only_dockets_qualify_when_orders_are_not_needed():
    docs = pd.DataFrame(
        [
            ("1", "ded", "order", "2024-01-01"),
            ("1", "ded", "statement", "2023-06-01"),
            ("4", "ded", "statement", "2025-06-01"),
            ("5", "txed", "statement", "2026-08-01"),
        ],
        columns=["docket_id", "court", "role", "entry_date"],
    )
    assert paired_dockets(docs) == ["1"]
    # Without orders, the latest statement sets the order and the split.
    assert paired_dockets(docs, first_after="2026-07-01", need=["statement"]) == ["5", "4", "1"]


def test_extension_searches_post_cutoff_statements_in_three_courts():
    overlay = Path(__file__).parents[1] / "configs" / "dispersion_extension.yaml"
    section = load_config(overlay)["extension"]
    searches = pilot._searches(section)
    recent = [(court, params) for court, _, _, params in searches if params]
    assert sorted(court for court, _ in recent) == ["ded", "txed", "txwd"]
    assert {p["entry_date_filed_after"] for _, p in recent} == {"2026-07-01"}


def test_harvest_skips_non_pacer_documents(tmp_path, monkeypatch):
    """Supreme Court records in RECAP search have null ids; they must not become doc_id "None"."""
    monkeypatch.setenv("COURTLISTENER_API_KEY", "secret")
    pacer = {"id": 7, "description": "JOINT CLAIM CONSTRUCTION STATEMENT", "filepath_local": "a.pdf"}
    scotus = {"id": None, "uid": "scotus_1255630", "description": "JOINT CLAIM CONSTRUCTION STATEMENT",
              "filepath_local": "b.pdf"}
    docket = {"docket_id": 1, "court_id": "scotus", "caseName": "X v. Y", "docketNumber": "1",
              "recap_documents": [pacer, scotus, dict(scotus, uid="scotus_2", filepath_local="c.pdf")]}

    def handler(request):
        return httpx.Response(200, json={"results": [docket], "next": None})

    config = load_config()
    cl = CourtListener(config, tmp_path, transport=httpx.MockTransport(handler))
    docs = pilot.harvest(cl, config)
    assert set(docs["doc_id"]) <= {"7"}
