import re

import pandas as pd
import pytest

from markmanator.ingest.grant import grant_passages, parse_grant
from markmanator.scoring import instrument as it
from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import Elicited
from test_score_pilot import GRANT


@pytest.fixture
def passages(tmp_path):
    path = tmp_path / "1234567.xml"
    path.write_text(GRANT)
    return grant_passages(parse_grant(path, "1234567")), path


def _plan():
    return pd.DataFrame(
        {
            "term_id": ["c1#t01", "c1#t02"],
            "patent_no": "1234567",
            "term": ["fastener", "parts"],
            "claim_text": "1. An assembly comprising a fastener joining two parts.",
            "cand_a": ["c1#t01:plaintiff", "c1#t02:plaintiff"],
            "text_a": [
                "“a threaded screw”",
                "Plain and ordinary meaning. No construction required.",
            ],
            "cand_b": ["c1#t01:defendant", "c1#t02:defendant"],
            "text_b": ["any joining device", "two pieces"],
        }
    )


def test_definition_sentences_state_a_meaning_or_none():
    assert it.definition_sentence("fastener", "“a threaded screw”") == (
        'As used herein, the term "fastener" means a threaded screw.'
    )
    assert it.definition_sentence("x", "Plain and ordinary meaning. No construction required.") == (
        'As used herein, the term "x" has its plain and ordinary meaning.'
    )
    assert it.definition_sentence("x", "As set forth above, plaintiff contends …") is None


def test_as_invention_replaces_an_embodiment_lead_or_adds_one():
    assert it.as_invention("In one embodiment, the screw is steel.") == (
        "In the present invention, the screw is steel."
    )
    assert it.as_invention("The screw is steel.") == it.INVENTION_LEAD + "The screw is steel."


def test_plant_adds_alternating_definitions_before_the_claims(passages):
    ps, _ = passages
    ed = it.plant(ps, _plan(), "plant-1", "a")
    assert [p["side"] for p in ed.probes] == ["a", "b"]
    added = ed.passages[ed.passages["passage_id"].isin([p["passage_id"] for p in ed.probes])]
    assert added["passage_id"].tolist() == ["1234567:p0004", "1234567:p0005"]
    assert added["text"].iloc[1] == 'As used herein, the term "parts" means two pieces.'
    assert ed.passages["section"].iloc[-1] == "CLAIMS"
    assert ed.passages["section"].iloc[-3] == "DETAILED DESCRIPTION"


def test_terms_with_the_same_proposals_share_a_side(passages):
    ps, _ = passages
    same = ("“changing the appearance”", "Plain and ordinary meaning.")
    plan = pd.DataFrame(
        {
            "term_id": ["c1#t01", "c1#t02", "c1#t03", "c1#t04"],
            "patent_no": "1234567",
            "term": ["server", "modifying [a cursor]", "modify [said cursor]", "modifying [it]"],
            "text_a": ["“a computer”", *[same[0]] * 3],
            "text_b": ["Plain and ordinary meaning.", *[same[1]] * 3],
        }
    )
    ed = it.plant(ps, plan, "plant-1", "a")
    assert [p["side"] for p in ed.probes] == ["a", "b", "b", "b"]
    added = ed.passages[ed.passages["passage_id"].isin([p["passage_id"] for p in ed.probes])]
    assert added["text"].tolist()[1:] == [
        'As used herein, the term "modifying" has its plain and ordinary meaning.',
        'As used herein, the term "modify" has its plain and ordinary meaning.',
    ]
    where = {p["term_id"]: p["passage_id"] for p in ed.probes}
    assert where["c1#t02"] == where["c1#t04"] != where["c1#t03"]


def test_repeat_copies_each_source(passages):
    ps, _ = passages
    ed = it.repeat(ps, ["1234567:p0003"], 3, "repeat-3")
    copies = ed.passages[ed.passages["text"] == "The screw engages a tapped bore."]
    assert len(copies) == 3 and len(ed.probes) == 3
    assert {p["source_id"] for p in ed.probes} == {"1234567:p0003"}


def test_capped_stops_after_its_limit():
    class Echo:
        model, effort = "m", "high"

        def ask(self, prompt, schema):
            return Elicited({}, self.model)

    capped = it.Capped(Echo(), 2)
    capped.ask("a", {})
    capped.ask("b", {})
    with pytest.raises(it.RequestCap):
        capped.ask("c", {})


class Drafter:
    """Scores definitions at 9 toward their meaning, and each copy of p0003 at 1."""

    model, effort = "claude-opus-5-5", "high"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt, schema):
        self.calls += 1
        props = schema["properties"]["passages"]["items"]["properties"]
        listing = prompt.split("<<<cache>>>")[0]
        ids = re.findall(r"^\[(\S+?)\]", listing, flags=re.M)
        if "channel" in props:
            votes = [{"passage_id": p, "channel": "definition"} for p in ids]
            return Elicited({"passages": votes}, self.model, {"output_tokens": 1})
        a = re.search(r"Construction A: (.*)", prompt)[1]
        scored = []
        for block in listing.split("\n\n"):
            head = re.match(r"\[(\S+?)\]", block)
            if head is None:
                continue
            pid = head[1]
            if "As used herein, the term" in block and "fastener" in block:
                meant = block.split(" means ")[-1].rstrip(".")
                scored.append(
                    {"passage_id": pid, "log_bf": 9.0 if meant in a else -9.0, "reason": "r"}
                )
            elif "tapped bore" in block:
                scored.append(
                    {"passage_id": pid, "log_bf": 1.0 if "screw" in a else -1.0, "reason": "r"}
                )
        return Elicited({"passages": scored}, self.model, {"output_tokens": 1})


def test_score_and_summarize_on_a_known_drafter(passages, tmp_path, config):
    ps, path = passages
    plan = _plan().iloc[:1]
    agents = config["scoring"]["elicitation"]["agents"]
    tagged = ps.assign(
        channel=["background", "definition", "embodiment", "other_claims", "other_claims"]
    )
    canonical = pd.DataFrame(
        {
            "term_id": "c1#t01",
            "passage_id": "1234567:p0003",
            "agent_id": [a["agent_id"] for a in agents],
            "log_bf": 1.0,
            "paraphrase_id": "base",
        }
    )
    replicate = canonical.assign(paraphrase_id="replicate-1", log_bf=0.9)
    store = sp.ResponseStore(Drafter(), tmp_path / "responses")
    conds = ["plant-1", "plant-2", "repeat-3", "repeat-10"]
    run = it.score(
        plan, store, agents, lambda n: path, canonical, tagged, config["channels"], conds, workers=2
    )
    assert run.failures.empty
    summary, tables = it.summarize(run, canonical, replicate, plan)
    assert summary["planted"]["median_toward"] == 9.0
    assert summary["planted"]["share_right_side"] == 1.0
    ratios = summary["repeated"]
    assert ratios["3_copies"]["median_ratio"] == pytest.approx(3 / 0.9, abs=0.01)
    assert ratios["10_copies"]["median_ratio"] == pytest.approx(10 / 0.9, abs=0.01)

    offline = sp.ResponseStore(
        None, tmp_path / "responses", model="claude-opus-5-5", effort="high", offline=True
    )
    again = it.score(
        plan,
        offline,
        agents,
        lambda n: path,
        canonical,
        tagged,
        config["channels"],
        conds,
        workers=2,
    )
    assert offline.asked == 0
    pd.testing.assert_frame_equal(again.measurements, run.measurements)
