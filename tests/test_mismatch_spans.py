import pandas as pd
import pytest

from markmanator.mismatch import spans as ms
from markmanator.scoring.backends import Elicited


class Fake:
    model = "fake"

    def __init__(self, skip=False):
        self.prompts, self.skip = [], skip

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        ids = schema["properties"]["terms"]["items"]["properties"]["term_id"]["enum"]
        ids = ids[1:] if self.skip else ids
        terms = [
            {"term_id": i, "spec_terms": ["fastener", " "], "explicit_link": i == "u2"} for i in ids
        ]
        return Elicited(data={"terms": terms}, model="fake")


def _units():
    return pd.DataFrame(
        {"unit_id": ["u1", "u2"], "text": ["coupling member", "bracket"], "patent_no": "1"}
    )


def _passages():
    return pd.DataFrame({"passage_id": ["p1"], "text": ["A fastener."], "patent_no": ["1"]})


def test_a_report_is_blind_and_covers_every_phrase():
    fake = Fake()
    rows = ms.elicit_spec_terms(fake, {"agent_id": "a", "order_seed": 1}, _units(), _passages())
    prompt = fake.prompts[0]
    assert "disputed" not in prompt.lower()
    assert prompt.index("<<<cache>>>") < prompt.index("coupling member")
    assert [r["unit_id"] for r in rows] == ["u1", "u2"]
    assert rows[0]["spec_terms"] == ["fastener"] and rows[1]["explicit_link"]
    assert rows[0]["prompt_id"].startswith("spec_terms@")


def test_a_report_that_skips_a_phrase_fails():
    with pytest.raises(ValueError, match="skipped 1"):
        ms.elicit_spec_terms(
            Fake(skip=True), {"agent_id": "a", "order_seed": 1}, _units(), _passages()
        )


def test_mismatch_rows_flag_a_dominant_parallel_term():
    reports = pd.DataFrame(
        [
            {"unit_id": u, "agent_id": a, "spec_terms": ["fastener"], "explicit_link": False}
            for u in ["u1", "u2"]
            for a in ["a", "b"]
        ]
    )
    spec = {"1": "The fastener holds. " * 6 + "A bracket and a bracket."}
    out = ms.mismatch_rows(_units(), spec, reports, ratio=5.0).set_index("term_id")
    assert out.loc["u1", "mismatch_flag"]  # absent claim term, fastener six times
    assert not out.loc["u2", "mismatch_flag"]  # bracket twice: 6 < 5 x 2
    assert out.loc["u1", "parallel_votes"] == 2
