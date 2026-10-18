import math

import pandas as pd
import pytest

from markmanator.scoring.backends import Elicited
from markmanator.validate import recall as rp


def _tables():
    cases = pd.DataFrame(
        {
            "case_id": ["txed-2:22-cv-00001", "cand-5:26-cv-00002"],
            "case_name": ["Acme v. Widget", "Beta v. Gamma"],
            "order_date": ["2024-03-05", "2026-08-01"],
        }
    )
    terms = pd.DataFrame(
        {
            "term_id": [
                "txed-2:22-cv-00001#t01",
                "txed-2:22-cv-00001#t02",
                "cand-5:26-cv-00002#t01",
            ],
            "case_id": ["txed-2:22-cv-00001", "txed-2:22-cv-00001", "cand-5:26-cv-00002"],
            "claim_text": ["fastener", "board", "hinge"],
            "patents": ["’567 patent", "’567 patent", "’890 patent"],
        }
    )
    rows = []
    for t in terms["term_id"]:
        rows += [
            {
                "term_id": t,
                "cand_id": f"{t}:plaintiff",
                "source": "party_a",
                "text": "plain meaning",
            },
            {
                "term_id": t,
                "cand_id": f"{t}:defendant",
                "source": "party_b",
                "text": "a narrow reading",
            },
        ]
    candidates = pd.DataFrame(rows)
    outcomes = pd.DataFrame(
        {"term_id": terms["term_id"], "adopted_from": ["plaintiff", "neither", "defendant"]}
    )
    claims = pd.DataFrame(
        {
            "term_id": ["txed-2:22-cv-00001#t01"],
            "patent_no": ["1234567"],
            "claim_text": ["1. A fastener joining boards."],
        }
    )
    return cases, terms, candidates, outcomes, claims


class ProbeFake:
    """Knows the case when it is named: puts 0.9 on the court's side, else 1/3 each."""

    model = "claude-sonnet-5-5"

    def __init__(self, truth):
        self.truth = truth

    def ask(self, prompt, schema):
        named = "Case: " in prompt
        term = next(t for t in self.truth if f'"{t[1]}"' in prompt)
        probs = {k: 1 / 3 for k in rp.OUTCOMES}
        if named:
            probs = {k: 0.9 if k == self.truth[term] else 0.05 for k in rp.OUTCOMES}
        data = {
            "recall": "specific" if named else "none",
            "recalled_construction": "",
            "probabilities": probs,
            "reason": "r",
        }
        return Elicited(data, self.model, {"output_tokens": 5})


def test_items_carry_proposals_court_and_period():
    items = rp.probe_items(*_tables(), cutoff="2026-07-01")
    assert len(items) == 3
    first = items.set_index("term_id").loc["txed-2:22-cv-00001#t01"]
    assert first["court"] == "E.D. Tex." and first["docket"] == "2:22-cv-00001"
    assert first["plaintiff"] == "plain meaning" and first["patent_no"] == "1234567"
    assert items["post_cutoff"].tolist() == [True, False, False]


def test_anonymous_prompt_withholds_every_identifier():
    items = rp.probe_items(*_tables()).set_index("term_id")
    item = items.loc["txed-2:22-cv-00001#t01"]
    named = rp.probe_prompt(item, "named")
    anonymous = rp.probe_prompt(item, "anonymous")
    for marker in ["Acme v. Widget", "2:22-cv-00001", "E.D. Tex.", "1,234,567", "March 2024"]:
        assert marker in named and marker not in anonymous
    assert "Claim language: 1. A fastener joining boards." in anonymous


def test_memory_shows_as_a_named_minus_anonymous_gap():
    items = rp.probe_items(*_tables())
    truth = {
        (t, n): a
        for t, n, a in zip(items["term_id"], items["term_text"], items["adopted_from"], strict=True)
    }
    fake = ProbeFake(truth)
    results, failures = rp.run_probe(items, {"fake": lambda condition: fake}, workers=2)
    assert not failures and len(results) == 6
    scored = rp.score_responses(results, items)
    named = scored[scored["condition"] == "named"]
    assert named["correct"].all() and named["p_true"].tolist() == pytest.approx([0.9] * 3)
    summary = rp.summarize(scored, n_boot=50).set_index("period")
    pre = summary.loc["pre-cutoff"]
    assert pre["terms"] == 2 and pre["recall_specific"] == 2
    # Named: ln 0.9 on the court's side; anonymous: ln 1/3.
    assert pre["log_score_gap"] == pytest.approx(math.log(0.9) + math.log(3))
