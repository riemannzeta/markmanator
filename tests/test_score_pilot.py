import re

import numpy as np
import pandas as pd
import pytest

from markmanator.aggregate import aggregate
from markmanator.ingest.grant import grant_passages, parse_grant
from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import Elicited

GRANT = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE us-patent-grant SYSTEM "us-patent-grant-v45-2014-04-03.dtd" [ ]>
<us-patent-grant>
<us-bibliographic-data-grant><invention-title id="d2e53">Fastening system</invention-title>
</us-bibliographic-data-grant>
<description id="description">
<heading id="h-0001" level="1">BACKGROUND</heading>
<p id="p-0001" num="0001">Prior assemblies loosened under vibration.</p>
<heading id="h-0002" level="1">DETAILED DESCRIPTION</heading>
<p id="p-0002" num="0002">As used herein, a <b>fastener</b> means a threaded screw.</p>
<p id="p-0003" num="0003">The screw engages a tapped bore.</p>
</description>
<claims id="claims">
<claim id="CLM-00001" num="00001"><claim-text>1. An assembly comprising a fastener
joining two parts.</claim-text></claim>
<claim id="CLM-00002" num="00002"><claim-text>2. The assembly of claim 1, wherein the
fastener is removable.</claim-text></claim>
</claims>
</us-patent-grant>
"""


@pytest.fixture
def grant_file(tmp_path):
    path = tmp_path / "1234567.xml"
    path.write_text(GRANT)
    return path


def test_grant_passages_carry_headings_and_claims(grant_file):
    grant = parse_grant(grant_file, "1234567")
    assert grant.title == "Fastening system"
    passages = grant_passages(grant)
    assert passages["passage_id"].tolist() == [
        "1234567:p0001",
        "1234567:p0002",
        "1234567:p0003",
        "1234567:c001",
        "1234567:c002",
    ]
    assert passages.loc[1, "text"] == "As used herein, a fastener means a threaded screw."
    assert passages.loc[1, "section"] == "DETAILED DESCRIPTION"
    assert grant.claim(2).startswith("2. The assembly of claim 1")


def test_resolve_patent_short_forms_and_full_numbers():
    known = ["7519814", "7784058"]
    assert sp.resolve_patent("’814 patent", known) == "7519814"
    assert sp.resolve_patent("U.S. Patent No. 7,784,058", known) == "7784058"
    assert sp.resolve_patent("’999 patent", known) is None


def _tables():
    cases = pd.DataFrame({"case_id": ["c1"], "patent_no": ["1234567"], "other_patents": [""]})
    rows = [
        ("c1#t01", "fastener", True, "’567 patent", "1", "a threaded screw", "any joining device"),
        ("c1#t02", "parts", True, "’567 patent", "1", "Indefinite", "two pieces"),
        ("c1#t03", "assembly", True, "’567 patent", "1", "a unit", "a unit"),
        ("c1#t04", "removable", False, "’567 patent", "2", "a", "b"),
    ]
    terms = pd.DataFrame(
        {
            "term_id": [r[0] for r in rows],
            "case_id": "c1",
            "claim_text": [r[1] for r in rows],
            "disputed": True,
            "in_final_statement": [r[2] for r in rows],
            "term_source": "statement",
            "patents": [r[3] for r in rows],
            "claims": [r[4] for r in rows],
        }
    )
    candidates = pd.DataFrame(
        [
            (f"{r[0]}:{side}", r[0], text, src, "statement")
            for r in rows
            for side, text, src in (("plaintiff", r[5], "party_a"), ("defendant", r[6], "party_b"))
        ],
        columns=["cand_id", "term_id", "text", "source", "proposal_source"],
    )
    return cases, terms, candidates


def test_plan_scores_only_terms_with_two_distinct_meanings(grant_file):
    cases, terms, candidates = _tables()
    plan, skipped = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    assert plan["term_id"].tolist() == ["c1#t01"]
    assert plan.loc[0, "patent_no"] == "1234567"
    assert plan.loc[0, "claim_no"] == 1
    assert dict(zip(skipped["term_id"], skipped["reason"], strict=True)) == {
        "c1#t02": "a side proposes only indefiniteness",
        "c1#t03": "the proposals are the same",
    }


class FakeElicitor:
    """Answers by request shape: priors, Bayes factors, or channel votes."""

    model = "claude-opus-5-5"
    effort = "high"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt, schema):
        self.calls += 1
        item = schema["properties"]
        if "assessments" in item:
            ids = item["assessments"]["items"]["properties"]["cand_id"]["enum"]
            first = re.search(r"\[(\S+)\]", prompt.split("Candidate constructions:")[1])[1]
            data = [
                {"cand_id": c, "probability": 0.7 if c == first else 0.3, "reason": "r"}
                for c in ids
            ]
            return Elicited({"assessments": data}, self.model, {"output_tokens": 5})
        props = item["passages"]["items"]["properties"]
        ids = re.findall(r"^\[(\S+?)\]", prompt, flags=re.M)
        if "channel" in props:
            votes = [{"passage_id": p, "channel": "definition"} for p in ids]
            return Elicited({"passages": votes}, self.model, {"output_tokens": 5})
        sign = 1.0 if "Construction A: a threaded screw" in prompt else -1.0
        scored = [
            {"passage_id": p, "log_bf": sign * 4.0, "reason": "r"} for p in ids if ":p0002" in p
        ]
        return Elicited({"passages": scored}, self.model, {"output_tokens": 5})


def test_score_stores_responses_and_rebuilds_offline(grant_file, tmp_path, config):
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    agents = config["scoring"]["elicitation"]["agents"]
    fake = FakeElicitor()
    store = sp.ResponseStore(fake, tmp_path / "responses")
    result = sp.score(plan, store, agents, config.data, lambda n: grant_file, workers=4)
    assert result.failures.empty
    # 5 agents: one Bayes factor request, two priors, one channel request each.
    assert fake.calls == 20
    # Only the discriminating passage is kept; every agent scored it +4 for the screw.
    m = result.measurements
    assert m["passage_id"].unique().tolist() == ["1234567:p0002"]
    assert (m["log_bf"] == 4.0).all() and len(m) == 5
    assert result.passages["channel"].tolist() == ["definition"]

    offline = sp.ResponseStore(
        None, tmp_path / "responses", model=fake.model, effort=fake.effort, offline=True
    )
    again = sp.score(plan, offline, agents, config.data, lambda n: grant_file, workers=4)
    assert offline.served == 20 and offline.asked == 0
    # Row for row, whatever order the jobs finished in.
    for name in ["measurements", "priors", "channel_votes", "passages"]:
        pd.testing.assert_frame_equal(getattr(again, name), getattr(result, name))


def test_posteriors_reproduce_from_stored_measurements(grant_file, tmp_path, config):
    """Phase 2 gate: the same stored tables give the same posteriors, every regime."""
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    store = sp.ResponseStore(FakeElicitor(), tmp_path / "responses")
    agents = config["scoring"]["elicitation"]["agents"]
    r = sp.score(plan, store, agents, config.data, lambda n: grant_file, workers=4)
    tables = {
        "candidates": r.candidates,
        "passages": r.passages,
        "measurements": r.measurements,
        "priors": r.priors,
        "channel_votes": r.channel_votes,
    }
    first = aggregate(tables, config).posteriors
    second = aggregate(tables, config).posteriors
    pd.testing.assert_frame_equal(first, second)
    assert set(first["regime"]) == set(config["regimes"])
    # A definition worth log B = 4 overrides a 0.7 / 0.3 prior under every regime.
    screw = first[first["cand_id"] == "c1#t01:plaintiff"]
    assert (screw["probability"] > 0.9).all()
    assert np.isfinite(first["log_odds"]).all()


def test_offline_store_refuses_new_requests(tmp_path):
    store = sp.ResponseStore(None, tmp_path, offline=True)
    with pytest.raises(sp.MissingResponse):
        store.ask("bayes_factor", "claude-a", "prompt", {"type": "object"})
