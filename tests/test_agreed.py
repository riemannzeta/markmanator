import pandas as pd
import pytest

from markmanator.scoring import agreed as ag
from markmanator.scoring.backends import Elicited


class Fake:
    model = "fake"

    def __init__(self, skip=False):
        self.prompts, self.skip = [], skip

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        props = schema["properties"]
        if "basis" in props:
            data = {
                "basis": "D",
                "definition_in_record": True,
                "prosecution_in_record": False,
                "earlier_construction_cited": False,
                "evidence": "Kernel mode: The context",
                "reason": "glossary",
            }
            return Elicited(data=data, model="fake")
        ids = props["terms"]["items"]["properties"]["term_id"]["enum"]
        ids = ids[1:] if self.skip else ids
        terms = [{"term_id": i, "definition": i == "u1", "prosecution": False} for i in ids]
        return Elicited(data={"terms": terms}, model="fake")


def _item(uid="u1", tier="agreed"):
    return {
        "unit_id": uid,
        "patent_no": "7784058",
        "tier": tier,
        "term": "kernel mode",
        "construction": "The context in which the kernel portion of an operating system executes.",
        "filing_date": "2025-01-10",
        "filing": "kernel mode ’058 Patent, claim 1 The context in which ...",
        "definitions": ["Kernel mode: The context in which the kernel portion executes."],
        "excerpts": [
            {"source": "prosecution: remarks", "date": "2010-01-02", "text": "Kernel mode is ..."}
        ],
    }


def test_term_forms_fold_plurals_and_split_alternatives():
    assert ag.term_forms("a processor” / “the processor", "processor") == ["processor"]
    assert ag.term_forms("protected resources") == ["protected resource"]
    assert ag.term_forms("pre-execution monitor / pre-execution module") == [
        "pre-execution monitor",
        "pre-execution module",
    ]


def test_definitional_hits_find_cues_glossary_entries_and_quotes():
    texts = [
        "Kernel mode: The context in which the kernel portion of an operating system executes.",
        "Up call mechanism: A means by which a service in kernel mode executes a function.",
        "The system then enters kernel mode. Nothing here defines it.",
        'In some embodiments a "kernel mode" switch occurs.',
    ]
    hits = ag.definitional_hits(texts, ag.term_forms("kernel mode"))
    assert [k for _, k in hits] == ["glossary", "cue", "quoted"]
    assert hits[0][0].startswith("Kernel mode:")
    assert ag.definitional_hits(["A widget is a part."], ag.term_forms("kernel mode")) == []


def test_filing_section_reads_entries_and_attachments():
    text = (
        "Instructions.\n===== Docket entry 299, attachment 1, filed 2023-03-29 =====\nchart"
        "\n===== Docket entry 299, filed 2023-03-30 =====\nstatement\n"
    )
    assert ag.filing_section(text, "299-1") == ("\nchart\n", "2023-03-29")
    assert ag.filing_section(text, "299")[0].strip() == "statement"
    body, date = ag.filing_section(text, "400")
    assert "chart" in body and "statement" in body and date == "2023-03-30"


def test_filing_window_finds_the_construction_or_the_term():
    filing = (
        "x " * 2000 + "kernel mode ’058 Patent The context in which the kernel runs" + " y" * 2000
    )
    window = ag.filing_window(filing, "“The context in which the kernel runs”", "kernel mode", 100)
    assert "kernel mode" in window and len(window) < 400
    assert ag.filing_window(filing, "", "absent words here", 100) == ""


def test_basis_prompt_carries_every_source():
    fake = Fake()
    row = ag.elicit_basis(fake, {"agent_id": "a", "order_seed": 1}, _item())
    prompt = fake.prompts[0]
    for part in ["kernel mode", "2025-01-10", "Kernel mode: The context", "prosecution: remarks"]:
        assert part in prompt
    assert row["basis"] == "D" and row["definition_in_record"]


def test_record_check_is_blind_and_covers_every_term():
    fake = Fake()
    items = [_item("u1", "agreed"), _item("u2", "disputed")]
    rows = ag.elicit_record(fake, {"agent_id": "a", "order_seed": 1}, "7784058", items)
    prompt = fake.prompts[0].lower()
    assert "agreed" not in prompt and "disputed" not in prompt
    assert [(r["unit_id"], r["definition"]) for r in rows] == [("u1", True), ("u2", False)]
    with pytest.raises(ValueError):
        ag.elicit_record(Fake(skip=True), {"agent_id": "a", "order_seed": 1}, "7784058", items)


def test_majority_sends_ties_to_s():
    assert ag.majority(["D", "D", "O"]) == "D"
    assert ag.majority(["D", "P", "O"]) == "S"
    assert ag.majority([]) == "S"


def test_item_excerpts_select_by_unit():
    x = pd.DataFrame(
        {
            "term_ids": [["u1"], ["u1", "u2"], ["u2"], ["u1"]],
            "text": ["a", "b", "c", "a"],
            "source": "s",
            "date": "2000-01-01",
        }
    )
    assert [e["text"] for e in ag.item_excerpts(x, "u1")] == ["a", "b"]
