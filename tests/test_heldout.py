import pandas as pd

from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import Elicited
from markmanator.validate import heldout as ho


def _plan():
    return pd.DataFrame(
        {
            "term_id": ["c:1#t1", "c:1#t2", "c:1#t3"],
            "case_id": "c:1",
            "term": ["screw", "bolt", "nut"],
            "claim_text": "A fastener.",
            "cand_a": ["c:1#t1:plaintiff", "c:1#t2:plaintiff", "c:1#t3:plaintiff"],
            "text_a": ["Plain and ordinary meaning", "a threaded rod", "a hex nut"],
            "cand_b": ["c:1#t1:defendant", "c:1#t2:defendant", "c:1#t3:defendant"],
            "text_b": ["a threaded screw", "No construction necessary", "a square nut"],
        }
    )


def test_split_follows_d1s_worked_example():
    assert ho.split_of("cand-4:11-cv-06591") == "calibration"


def test_rule_picks_the_plain_meaning_side_else_the_plaintiff():
    picks = ho.rule_picks(_plan())
    assert picks.to_dict() == {"c:1#t1": "plaintiff", "c:1#t2": "defendant", "c:1#t3": "plaintiff"}


class Judge:
    """Matches the ruling to a proposal with the same words."""

    model = "m"
    effort = "medium"

    def ask(self, prompt, schema):
        lines = prompt.splitlines()
        ruling = next(x for x in lines if x.startswith("The court's ruling:")).split(": ", 1)[1]
        listed = {x[3:6]: x[8:] for x in lines if x.startswith("- [c")}
        hits = [i for i, text in listed.items() if text == ruling]
        return Elicited({"matches": hits, "closest": "c01", "reason": "r"}, self.model, {})


def test_labels_name_one_side_or_neither(tmp_path):
    plan = _plan().iloc[[1, 2]]
    outcomes = pd.DataFrame(
        {
            "term_id": ["c:1#t2", "c:1#t3"],
            "ruling": ["construed", "construed"],
            "district_construction": ["a threaded rod", "a round washer"],
            "adopted_from": ["plaintiff", "neither"],
        }
    )
    store = sp.ResponseStore(Judge(), tmp_path / "responses")
    labels, failures = ho.proposal_labels(plan, outcomes, store)
    assert not failures
    assert labels.set_index("term_id")["label"].to_dict() == {
        "c:1#t2": "plaintiff",
        "c:1#t3": "neither",
    }
    assert labels.set_index("term_id")["adopted_from"].to_dict() == {
        "c:1#t2": "plaintiff",
        "c:1#t3": "neither",
    }


def test_screen_fails_remembered_or_gaining_cases():
    scored = pd.DataFrame(
        {
            "case_id": ["a", "a", "b", "b", "c", "c"],
            "term_id": ["a1", "a1", "b1", "b1", "c1", "c1"],
            "condition": ["named", "anonymous"] * 3,
            "log_score": [-0.5, -0.6, -0.1, -0.7, -0.6, -0.6],
            "recall": ["none", "none", "none", "none", "specific", "none"],
        }
    )
    passed = ho.screen(scored).set_index("case_id")["passed"].to_dict()
    assert passed == {"a": True, "b": False, "c": False}


def test_main_test_counts_discordant_terms_and_corrects_for_two_forecasts():
    idx = [f"t{i}" for i in range(10)]
    label = pd.Series(["plaintiff"] * 10, index=idx)
    picks = pd.DataFrame(
        {
            "prior": ["plaintiff"] * 10,
            "holistic": ["plaintiff"] * 5 + ["defendant"] * 5,
            "rule": ["plaintiff"] * 2 + ["defendant"] * 8,
        },
        index=idx,
    )
    out = ho.main_test(picks, label).set_index("forecast")
    assert out.loc["prior", "forecast_only"] == 8 and out.loc["prior", "rule_only"] == 0
    assert abs(out.loc["prior", "p"] - 0.5**8) < 1e-12
    assert out.loc["prior", "p_holm"] == 2 * 0.5**8
    assert bool(out.loc["prior", "skill_over_rule"])


def test_main_test_drops_terms_a_forecast_could_not_price():
    idx = ["t0", "t1", "t2"]
    label = pd.Series(["plaintiff"] * 3, index=idx)
    picks = pd.DataFrame(
        {
            "prior": ["plaintiff"] * 3,
            "holistic": ["plaintiff", None, "defendant"],
            "rule": ["plaintiff"] * 3,
        },
        index=idx,
    )
    out = ho.main_test(picks, label).set_index("forecast")
    assert (out["terms"] == 2).all()
    assert out.loc["holistic", "right"] == 1
