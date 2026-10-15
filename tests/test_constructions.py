import json
from types import SimpleNamespace

import pytest

from markmanator.ingest import constructions as cx


def term(text, p="Plain and ordinary meaning", d="Indefinite", disputed=True, agreed=""):
    return {
        "term": text,
        "patents": ["'339 patent"],
        "claims": "1, 21",
        "disputed": disputed,
        "plaintiff_proposal": p,
        "defendant_proposal": d,
        "agreed_construction": agreed,
        "proposed_by": "",
        "source_entry": "30",
    }


def ruling(text, ruling="indefinite", court="Indefinite", adopted="defendant"):
    return {
        "term": text,
        "patents": ["'339 patent"],
        "claims": "1",
        "plaintiff_proposal": "",
        "defendant_proposal": "",
        "ruling": ruling,
        "court_construction": court,
        "adopted_from": adopted,
        "page": "7",
    }


def test_normalize_term_ignores_quotes_cites_and_hyphenation():
    assert (
        cx.normalize_term("“the first clock sig- nal” (Claims 1, 21)") == "the first clock signal"
    )
    assert cx.normalize_term("‘processor [core]’") == "processor core"


def test_match_terms_pairs_best_first_and_one_to_one():
    left = ["first clock signal", "substantially central", "set of cores"]
    right = ["“substantially central” (claim 14)", "the first clock signal", "unrelated term"]
    assert cx.match_terms(left, right) == {0: 1, 1: 0}


def test_case_tables_build_terms_candidates_and_outcomes():
    statement = {
        "terms": [
            term("located in a common region that is substantially central"),
            term("set of processor cores", p="", d="", disputed=False, agreed="group of cores"),
        ],
        "withdrawn_terms": [],
        "notes": "",
    }
    order = {
        "rulings": [
            ruling("“located in a common region that is substantially central” (claim 14)"),
            ruling(
                "clock signal",
                ruling="construed",
                court="signals from different clocks",
                adopted="neither",
            ),
        ],
        "notes": "",
    }
    out = cx.case_tables("txwd-7", statement, order)
    terms, cands, outcomes = out["terms"], out["candidates"], out["outcomes"]
    assert list(terms["term_source"]) == ["statement", "statement", "order"]
    assert list(terms["disputed"]) == [True, False, True]
    first = cands[cands["term_id"] == "txwd-7#t01"]
    assert set(first["source"]) == {"party_a", "party_b"}
    assert first.set_index("source").loc["party_a", "axis"] == "plain_meaning"
    assert outcomes.set_index("term_id").loc["txwd-7#t01", "final_cand_id"] == (
        "txwd-7#t01:defendant"
    )
    assert outcomes.set_index("term_id").loc["txwd-7#t03", "final_cand_id"] == ""


def test_validate_rejects_bad_enums_and_missing_keys():
    good = {"rulings": [ruling("x")], "notes": ""}
    cx.validate(good, "order")
    with pytest.raises(ValueError):
        cx.validate({"rulings": [ruling("x", ruling="sort_of")], "notes": ""}, "order")
    with pytest.raises(ValueError):
        cx.validate({"terms": []}, "statement")


def test_save_and_load_round_trip(tmp_path):
    data = {"terms": [term("a term")], "withdrawn_terms": [], "notes": ""}
    path = cx.save_extraction(data, "statement", tmp_path, "cand-5:18-md-02834")
    assert path.parent.name == "cand-5_18-md-02834"
    assert cx.load_extraction(tmp_path, "cand-5:18-md-02834", "statement") == data
    assert cx.load_extraction(tmp_path, "cand-5:18-md-02834", "order") is None


def test_extract_fills_prompt_and_records_model():
    calls = []

    class Fake:
        model = "m"

        def ask(self, prompt, schema):
            calls.append((prompt, schema))
            return SimpleNamespace(data={"rulings": [], "notes": ""}, model="served-model")

    out = cx.extract(Fake(), "order", "Redstone Logics LLC v. NVIDIA Corporation", "DOC TEXT $5")
    prompt, schema = calls[0]
    assert "Plaintiff side: Redstone Logics LLC" in prompt and "DOC TEXT $5" in prompt
    assert schema is cx.ORDER_SCHEMA
    assert out["model"] == "served-model" and out["prompt_id"].startswith("extract_order@")
    json.dumps(cx.STATEMENT_SCHEMA)


def test_compare_statements_flags_missing_and_changed_fields():
    a = {"terms": [term("alpha"), term("beta", d="a widget")], "withdrawn_terms": [], "notes": ""}
    b = {"terms": [term("alpha"), term("beta", d="a gadget"), term("gamma")]}
    df = cx.compare_statements(a, b).set_index("term_a")
    assert bool(df.loc["alpha", "agree"])
    assert not bool(df.loc["beta", "agree"]) and not bool(df.loc["beta", "defendant_proposal"])
    assert (df["found"] == "b_only").sum() == 1


@pytest.mark.parametrize(
    "text, plain",
    [
        ("Plain and ordinary meaning", True),
        ("No construction necessary; plain and ordinary meaning.", True),
        ("No construction needed", True),
        ("plain and ordinary meaning, which excludes X", False),
    ],
)
def test_is_plain_meaning(text, plain):
    assert cx.is_plain_meaning(text) is plain


def test_earlier_statement_terms_are_flagged_and_order_fills_missing_proposals():
    statement = {
        "terms": [
            term("kept term") | {"source_entry": "84-1"},
            term("dropped term") | {"source_entry": "55"},
            term("chart missing", p="", d="") | {"source_entry": "84"},
        ],
        "withdrawn_terms": [],
        "notes": "",
    }
    restated = ruling("chart missing", ruling="construed", court="a thing", adopted="plaintiff")
    restated |= {"plaintiff_proposal": "a thing", "defendant_proposal": "a widget"}
    out = cx.case_tables("c", statement, {"rulings": [restated], "notes": ""})
    assert list(out["terms"]["in_final_statement"]) == [True, False, True]
    filled = out["candidates"].query("term_id == 'c#t03'")
    assert list(filled["proposal_source"]) == ["order", "order"]
    assert set(out["candidates"].query("term_id == 'c#t01'")["proposal_source"]) == {"statement"}


def test_unreached_rulings_adopt_nothing():
    out = cx.case_tables(
        "c",
        {"terms": [term("moot term")], "withdrawn_terms": [], "notes": ""},
        {"rulings": [ruling("moot term", ruling="not_reached", adopted="neither")], "notes": ""},
    )
    assert out["outcomes"]["adopted_from"].tolist() == ["none"]
