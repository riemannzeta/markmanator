import pandas as pd

from markmanator.ingest import ptab
from markmanator.scoring import prosecution as pr
from test_prosecution import Reader


def paper(title, party="PATENT OWNER", category="Paper", number=6):
    return {
        "documentData": {
            "documentTitleText": title,
            "filingPartyCategory": party,
            "documentCategory": category,
            "documentNumber": number,
        }
    }


def test_only_the_patent_owners_merits_papers_are_read():
    assert ptab.kind(paper("Patent Owner's Preliminary Response")) == "po_preliminary_response"
    assert ptab.kind(paper("Patent Owner Preliminary Sur-Reply")) == "po_prelim_sur_reply"
    assert ptab.kind(paper("Patent Owner's Response")) == "po_response"
    assert ptab.kind(paper("Patent Owner's Sur-Reply")) == "po_sur_reply"
    assert ptab.kind(paper("Patent Owner's Brief on Discretionary Denial")) is None
    assert ptab.kind(paper("Patent Owner's Motion to Amend")) is None
    assert ptab.kind(paper("Declaration of Dr. Smith", number=2001)) is None
    assert ptab.kind(paper("Petition for Inter Partes Review", party="PETITIONER")) is None
    assert ptab.kind(paper("Final Written Decision", party="BOARD")) is None


def ipr_docs(tmp_path, scanned):
    return pd.DataFrame(
        {
            "patent_no": "1234567",
            "trial_number": ["IPR2020-00002", "IPR2020-00001"],
            "doc_id": ["D2", "D1"],
            "kind": "po_preliminary_response",
            "description": "patent owner's preliminary response",
            "date": ["2020-05-01", "2020-04-01"],
            "pages": 2,
            "scanned": scanned,
            "path": [str(tmp_path / "d2.pdf"), str(tmp_path / "d1.pdf")],
        }
    )


def test_text_papers_are_quoted_page_by_page(tmp_path, monkeypatch):
    monkeypatch.setattr(ptab, "pdf_pages", lambda path: ["Cover", "The screw is threaded."])
    terms = pd.DataFrame({"term_id": ["c1#t01"], "term": ["fastener"]})
    reader = Reader()
    docs = ipr_docs(tmp_path, scanned=False)
    pr.elicit_ipr_excerpts(reader, docs.iloc[0], terms)
    prompt = reader.prompts[0]
    assert prompt.startswith("[Page 1]\nCover\n\n[Page 2]\nThe screw is threaded.")
    assert "preliminary response in inter partes review IPR2020-00002" in prompt
    assert '[c1#t01] "fastener"' in prompt


def test_scanned_papers_go_as_pdfs(tmp_path):
    reader = Reader()
    terms = pd.DataFrame({"term_id": ["c1#t01"], "term": ["fastener"]})
    pr.elicit_ipr_excerpts(reader, ipr_docs(tmp_path, scanned=True).iloc[0], terms)
    assert reader.prompts[0].startswith("<<<pdf:")


def test_a_brief_refiled_in_a_joined_trial_counts_once(tmp_path):
    docs = ipr_docs(tmp_path, scanned=True)
    reader = Reader()
    terms = pd.DataFrame({"term_id": ["c1#t01"], "term": ["fastener"]})
    excerpts = pd.concat([pr.elicit_ipr_excerpts(reader, d, terms) for _, d in docs.iterrows()])
    passages = pr.ipr_passages(docs, excerpts)
    assert passages["passage_id"].tolist() == ["1234567:r001"]
    assert passages["section"].iloc[0] == (
        "INTER PARTES REVIEW (patent owner's preliminary response, IPR2020-00001, 2020-04-01)"
    )
