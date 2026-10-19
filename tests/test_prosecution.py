import base64

import pandas as pd

from markmanator.scoring import prosecution as pr
from markmanator.scoring.backends import Elicited
from markmanator.scoring.backends.claude import CACHE_MARK, content_blocks, pdf_mark


def test_a_pdf_mark_becomes_a_document_block(tmp_path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4 scanned")
    blocks = content_blocks(pdf_mark(pdf) + "\nRead it." + CACHE_MARK + "Question")
    assert blocks[0]["type"] == "document"
    assert base64.b64decode(blocks[0]["source"]["data"]) == b"%PDF-1.4 scanned"
    assert blocks[1] == {
        "type": "text",
        "text": "\nRead it.",
        "cache_control": {"type": "ephemeral"},
    }
    assert blocks[2] == {"type": "text", "text": "Question"}


class Reader:
    model = "claude-opus-5-5"

    def __init__(self):
        self.prompts = []

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        assert schema["properties"]["excerpts"]["items"]["properties"]["term_ids"]["items"][
            "enum"
        ] == ["c1#t01"]
        data = [
            {"text": "Applicant  argues the screw\nis threaded.", "term_ids": ["c1#t01"], "page": 3}
        ]
        return Elicited({"excerpts": data}, self.model)


def test_excerpts_become_dated_prosecution_passages(tmp_path):
    docs = pd.DataFrame(
        {
            "patent_no": "1234567",
            "application_no": "11000000",
            "doc_id": ["D2", "D1"],
            "code": ["NOA", "REM"],
            "description": ["notice of allowance", "applicant's remarks"],
            "date": ["2011-02-18", "2010-10-25"],
            "path": [str(tmp_path / "d2.pdf"), str(tmp_path / "d1.pdf")],
        }
    )
    terms = pd.DataFrame({"term_id": ["c1#t01"], "term": ["fastener"]})
    reader = Reader()
    excerpts = pd.concat([pr.elicit_excerpts(reader, d, terms) for _, d in docs.iterrows()])
    assert '[c1#t01] "fastener"' in reader.prompts[0]
    assert reader.prompts[0].startswith("<<<pdf:")
    passages = pr.prosecution_passages(docs, excerpts)
    assert passages["passage_id"].tolist() == ["1234567:h001", "1234567:h002"]
    assert passages["section"].iloc[0] == "PROSECUTION HISTORY (applicant's remarks, 2010-10-25)"
    assert passages["text"].iloc[0] == "Applicant argues the screw is threaded."
