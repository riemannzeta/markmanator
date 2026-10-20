import re

import pandas as pd
import pytest

from markmanator.scoring import contest as ct
from markmanator.scoring.backends import Elicited


def test_normalize_drops_articles_brackets_and_punctuation():
    assert ct.normalize("The [first] code-module,") == "code-module"
    assert ct.normalize("said server hostname") == "server hostname"


def test_overlap_by_containment_or_shared_words():
    assert ct.overlaps("code module", "first code module embedded in said web page")
    assert ct.overlaps("server hostname", "hostname of server")
    assert not ct.overlaps("redirector file", "unique identifier")


def test_unit_ids_hide_the_tier_and_merge_spellings():
    assert ct.unit_id("1", "The server hostname") == ct.unit_id("1", "server hostname")
    assert re.fullmatch(r"u[0-9a-f]{8}", ct.unit_id("1", "x"))


def test_unflagged_terms_avoid_named_ones_and_come_two_per_disputed_term():
    named = pd.DataFrame(
        {
            "patent_no": ["1", "1", "2"],
            "text": ["server hostname", "redirector file", "playlist server"],
            "tier": ["disputed", "agreed", "disputed"],
        }
    )
    phrases = pd.DataFrame(
        {
            "patent_no": ["1"] * 6 + ["2"],
            "text": [
                "hostname",  # inside a named term
                "redirector file",  # named
                "unique identifier",
                "ingest server",
                "digital content",
                "link",
                "playlist server",  # named on patent 2: its pool is empty
            ],
        }
    )
    out = ct.sample_unflagged(named, phrases)
    assert set(out["patent_no"]) == {"1"}
    assert len(out) == 2  # one disputed term on patent 1
    assert set(out["text"]) <= {"unique identifier", "ingest server", "digital content", "link"}
    assert (out["tier"] == "unflagged").all()


class Fake:
    model = "fake"

    def __init__(self, skip=False):
        self.prompts, self.skip = [], skip

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        ids = schema["properties"]["terms"]["items"]["properties"]["term_id"]["enum"]
        ids = ids[1:] if self.skip else ids
        terms = [
            {"term_id": i, "p_owner": 0.7, "p_plain": 1.0, "p_invalid": 0.0, "narrower": "none"}
            for i in ids
        ]
        return Elicited(data={"terms": terms}, model="fake")


def _units():
    return pd.DataFrame(
        {"unit_id": ["u1", "u2"], "text": ["server hostname", "ingest server"], "patent_no": "1"}
    )


def _passages():
    return pd.DataFrame({"passage_id": ["p1"], "text": ["A server."], "patent_no": ["1"]})


def test_a_reading_is_blind_framed_and_clipped():
    fake = Fake()
    agent = {"agent_id": "a", "order_seed": 1}
    df = ct.elicit_contest(fake, agent, "accused", _units(), _passages())
    prompt = fake.prompts[0]
    assert "accused of infringing" in prompt
    assert "disputed" not in prompt.split("<<<cache>>>")[1].lower()
    assert prompt.index("<<<cache>>>") < prompt.index("accused of infringing")
    assert set(df["unit_id"]) == {"u1", "u2"}
    assert df["p_plain"].max() == 0.99 and df["p_invalid"].min() == 0.01
    assert (df["framing"] == "accused").all()


def test_a_reading_that_skips_a_term_fails():
    with pytest.raises(ValueError, match="skipped 1"):
        ct.elicit_contest(
            Fake(skip=True), {"agent_id": "a", "order_seed": 1}, "owner", _units(), _passages()
        )


def test_rerun_sample_is_a_fixed_quarter():
    pats = [str(i) for i in range(50)]
    assert ct.rerun_sample(pats) == ct.rerun_sample(list(reversed(pats)))
    assert len(ct.rerun_sample(pats)) == 12
