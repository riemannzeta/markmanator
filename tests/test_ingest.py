import json
from pathlib import Path

import httpx
import pytest

from markmanator.ingest.grant_xml import parse_grant
from markmanator.ingest.uspto import NotFound, OdpClient, patent_passages

FIXTURE = (Path(__file__).parent / "fixtures" / "grant_v4.xml").read_bytes()
XML_URL = "https://api.uspto.gov/api/v1/datasets/products/files/PTGRXML-SPLT/2018/x/9999999.xml"
RECORD = {
    "count": 1,
    "patentFileWrapperDataBag": [
        {
            "applicationNumberText": "15000001",
            "applicationMetaData": {
                "patentNumber": "9999999",
                "inventionTitle": "Vibration-resistant fastening system",
                "filingDate": "2016-01-04",
                "effectiveFilingDate": "2015-06-01",
                "grantDate": "2018-01-23",
                "cpcClassificationBag": ["F16B  39/00", "G06F  17/00"],
            },
            "grantDocumentMetaData": {"fileLocationURI": XML_URL},
        }
    ],
}
DOCUMENTS = {
    "documentBag": [
        {
            "documentIdentifier": "ABC",
            "officialDate": "2017-03-01T00:00:00.000-0500",
            "documentCode": "CTNF",
            "documentCodeDescriptionText": "Non-Final Rejection",
            "directionCategory": "OUTGOING",
            "downloadOptionBag": [
                {
                    "mimeTypeIdentifier": "PDF",
                    "downloadUrl": "https://x/ABC.pdf",
                    "pageTotalQuantity": 9,
                }
            ],
        }
    ]
}


def test_parse_grant():
    g = parse_grant(FIXTURE)
    assert (g.patent_no, g.kind) == ("9999999", "B2")
    assert g.abstract.startswith("A fastening system")
    nums = [p[0] for p in g.paragraphs]
    assert nums == ["0001", "0002", "0003", "0004"]  # abstract paragraph excluded
    assert g.paragraphs[0] == (
        "0001",
        "Prior assemblies loosened—often within hours—under vibration.",
        "BACKGROUND",
    )
    assert (
        g.paragraphs[1][1] == "The present invention provides a threaded fastener, shown in FIG. 1."
    )
    assert g.paragraphs[2][2] == "DETAILED DESCRIPTION"
    assert [c.number for c in g.claims] == [1, 2]
    assert g.claims[0].text.startswith("An assembly comprising: a first part;")
    assert g.claims[0].independent
    assert g.claims[1].depends_on == (1,)


def test_parse_rejects_other_formats():
    with pytest.raises(ValueError, match="us-patent-grant"):
        parse_grant(b"<PATDOC/>")


def test_patent_passages():
    p = patent_passages(parse_grant(FIXTURE))
    assert p["passage_id"].tolist() == [
        "9999999:p0001",
        "9999999:p0002",
        "9999999:p0003",
        "9999999:p0004",
        "9999999:c001",
        "9999999:c002",
    ]
    assert p.loc[p["passage_id"] == "9999999:c002", "section"].item() == "claims"


def mock_client(tmp_path, calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert request.headers["X-API-KEY"] == "k"
        if request.url.path.endswith("/search"):
            if "9999999" in request.url.params["q"]:
                return httpx.Response(200, json=RECORD)
            return httpx.Response(404, json={"error": "Not Found"})
        if request.url.path.endswith("/documents"):
            return httpx.Response(200, json=DOCUMENTS)
        if str(request.url) == XML_URL:
            return httpx.Response(200, content=FIXTURE)
        return httpx.Response(500)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OdpClient(api_key="k", min_interval_s=0, raw_dir=tmp_path, client=http)


def test_client_fetches_and_caches(tmp_path):
    calls = []
    odp = mock_client(tmp_path, calls)
    rec = odp.patent("US 9,999,999".replace(" ", ""))
    assert rec.application_no == "15000001"
    assert rec.cpc_classes == ["F16B 39/00", "G06F 17/00"]
    assert rec.effective_filing_date == "2015-06-01"
    grant = odp.grant(rec)
    assert len(grant.claims) == 2
    docs = odp.documents(rec)
    assert docs.loc[0, "description"] == "Non-Final Rejection" and docs.loc[0, "pages"] == 9
    n = len(calls)
    odp.patent("9999999"), odp.grant(rec), odp.documents(rec)
    assert len(calls) == n  # served from the raw cache
    assert json.loads((tmp_path / "uspto/9999999/record.json").read_text())["count"] == 1


def test_client_not_found(tmp_path):
    odp = mock_client(tmp_path, [])
    with pytest.raises(NotFound):
        odp.patent("5960411")
    assert not (tmp_path / "uspto/5960411/record.json").exists()


def test_client_backs_off_on_429(tmp_path, monkeypatch):
    monkeypatch.setattr("markmanator.ingest.uspto.time.sleep", lambda s: None)
    responses = iter(
        [httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(200, json=RECORD)]
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda r: next(responses)))
    odp = OdpClient(api_key="k", min_interval_s=0, client=http)
    assert odp.patent("9999999").patent_no == "9999999"
