import re

import numpy as np
import pandas as pd

from markmanator.aggregate import aggregate
from markmanator.aggregate.potentials import channel_scores, pair_channel_log_bf
from markmanator.config import load_config
from markmanator.scoring import pilot as sp
from markmanator.scoring import rebuild as rb
from markmanator.scoring.backends import Elicited
from markmanator.scoring.features import example_keys
from test_score_pilot import _tables, grant_file  # noqa: F401, F811 (fixture)


def _passages(*ids_channels):
    return pd.DataFrame(
        {"passage_id": [i for i, _ in ids_channels], "channel": [c for _, c in ids_channels]}
    )


def _meas(rows):
    m = pd.DataFrame(rows, columns=["passage_id", "agent_id", "log_bf"])
    return m.assign(term_id="t", cand_a="A", cand_b="B", synonym_branch="none")


def test_majority_marks_make_the_key_and_a_tie_is_silent():
    marks = pd.DataFrame(
        {
            "term_id": "t",
            "passage_id": ["p1", "p1", "p1", "p2", "p2"],
            "feature_id": ["F1", "F1", "F2", "F1", "F1"],
            "mark": ["shown", "shown", "absent", "shown", "absent"],
        }
    )
    features = pd.DataFrame({"term_id": "t", "feature_id": ["F1", "F2"]})
    keys = example_keys(marks, features).set_index("passage_id")["example_key"]
    assert keys["p1"] == "F1=shown|F2=absent"
    assert keys["p2"] == "F1=silent|F2=silent"


def test_restated_examples_count_once_and_distinct_ones_add():
    # Nineteen restatements lean B by 0.3; one different example leans A by 2.
    rows = [(f"r{i}", "x", -0.3) for i in range(19)] + [("y", "x", 2.0), ("d", "x", 1.0)]
    passages = _passages(*[(f"r{i}", "embodiment") for i in range(19)])
    passages = pd.concat([passages, _passages(("y", "embodiment"), ("d", "definition"))])
    examples = pd.DataFrame(
        {
            "term_id": "t",
            "passage_id": [f"r{i}" for i in range(19)] + ["y"],
            "example_key": ["F1=shown"] * 19 + ["F1=absent"],
        }
    )
    summed = pair_channel_log_bf(_meas(rows), passages).set_index("channel")["log_bf"]
    once = pair_channel_log_bf(_meas(rows), passages, examples).set_index("channel")["log_bf"]
    assert np.isclose(summed["embodiment"], 19 * -0.3 + 2.0)
    assert np.isclose(once["embodiment"], -0.3 + 2.0)
    assert np.isclose(once["definition"], 1.0)  # other channels are untouched


def test_the_standing_option_scores_at_the_proposals_mean():
    passages = _passages(("p", "definition"))
    scores = channel_scores(
        _meas([("p", "x", 2.0)]), passages, ["A", "B", "O"], ["definition"], neutral=["O"]
    ).scores["definition"]
    assert np.allclose(scores[["A", "B", "O"]], [1.0, -1.0, 0.0])


def test_long_patents_get_every_agent():
    agents = [{"agent_id": str(i)} for i in range(10)]
    settings = {"long_patent_tokens": 10, "agents_short": 5}
    short = pd.DataFrame({"text": ["x" * 30]})
    long = pd.DataFrame({"text": ["x" * 33]})
    assert len(rb.agents_for(short, agents, settings)) == 5
    assert len(rb.agents_for(long, agents, settings)) == 10


class FakeElicitor:
    """Features, three-way priors, marked Bayes factors and channel votes."""

    model = "claude-opus-5-5"
    effort = "high"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt, schema):
        self.calls += 1
        item = schema["properties"]
        if "features" in item:
            data = [{"feature": "threaded", "a_says": "required", "b_says": "not required"}]
            return Elicited({"features": data}, self.model, {"output_tokens": 5})
        if "assessments" in item:
            ids = item["assessments"]["items"]["properties"]["cand_id"]["enum"]
            data = [{"cand_id": c, "probability": 1 / len(ids), "reason": "r"} for c in ids]
            return Elicited({"assessments": data}, self.model, {"output_tokens": 5})
        props = item["passages"]["items"]["properties"]
        ids = re.findall(r"^\[(\S+?)\]", prompt, flags=re.M)
        if "channel" in props:
            votes = [{"passage_id": p, "channel": "embodiment"} for p in ids]
            return Elicited({"passages": votes}, self.model, {"output_tokens": 5})
        assert "F1: threaded" in prompt
        # Shown first, the screw draws +2; shown second, the order effect adds 1.
        a_first = "Construction A: a threaded screw" in prompt
        value = 2.0 if a_first else -3.0
        marks = [{"feature_id": "F1", "mark": "shown"}]
        scored = [
            {"passage_id": p, "log_bf": value, "reason": "r", "marks": marks}
            for p in ids
            if p.endswith((":p0002", ":p0003"))
        ]
        return Elicited({"passages": scored}, self.model, {"output_tokens": 5})


def test_rebuild_scores_both_orders_and_counts_one_example_once(grant_file, tmp_path):  # noqa: F811
    config = load_config("configs/rebuild.yaml")
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    agents = config["scoring"]["elicitation"]["agents"]
    fake = FakeElicitor()
    store = sp.ResponseStore(fake, tmp_path / "responses")
    r = rb.score(plan, store, agents, config.data, lambda n: grant_file, workers=4)
    assert r.failures.empty
    # One feature request; five agents: two orders, two priors, one channel request each.
    assert fake.calls == 1 + 5 * 5
    assert set(r.measurements["prompt_id"].str[-2:]) == {"ab", "ba"}
    per_passage = r.measurements.groupby("passage_id")["log_bf"].mean()
    assert np.allclose(per_passage, 2.5)  # (2 + 3) / 2: the order effect cancels
    assert r.examples["example_key"].nunique() == 1
    assert sorted(r.candidates["source"]) == ["other", "party_a", "party_b"]

    tables = {
        "candidates": r.candidates,
        "passages": r.passages,
        "measurements": r.measurements,
        "priors": r.priors,
        "examples": r.examples,
    }
    post = aggregate(tables, config, ["bayesian"]).posteriors.set_index("cand_id")
    a, b = plan.loc[0, "cand_a"], plan.loc[0, "cand_b"]
    other = rb.other_id(plan.loc[0, "term_id"])
    # Two passages of one example add 2.5 once: s_A = 1.25, s_B = -1.25, s_other = 0.
    lp = np.log(post["probability"])
    assert np.isclose(lp[a] - lp[b], 2.5)
    assert np.isclose(lp[a] - lp[other], 1.25)


def test_prosecution_passages_join_the_listing(grant_file, tmp_path):  # noqa: F811
    config = load_config("configs/rebuild.yaml")
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    prosecution = pd.DataFrame(
        {
            "passage_id": ["1234567:h001"],
            "patent_no": "1234567",
            "text": ["Applicant argues the claimed fastener is threaded."],
            "channel": pd.Series([None], dtype="string"),
            "channel_agreement": float("nan"),
            "section": "PROSECUTION HISTORY (applicant's remarks, 2010-10-25)",
            "doc_id": "D1",
        }
    )
    seen = []

    class Watching(FakeElicitor):
        def ask(self, prompt, schema):
            seen.append(prompt)
            return super().ask(prompt, schema)

    store = sp.ResponseStore(Watching(), tmp_path / "responses")
    agents = config["scoring"]["elicitation"]["agents"]
    rb.score(plan, store, agents, config.data, lambda n: grant_file, prosecution=prosecution)
    bf = [p for p in seen if "Drafter A" in p]
    assert bf and all("[1234567:h001] (PROSECUTION HISTORY" in p for p in bf)


def test_reversed_priors_list_each_agents_candidates_backwards(grant_file, tmp_path):  # noqa: F811
    config = load_config("configs/rebuild.yaml")
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    agents = config["scoring"]["elicitation"]["agents"]
    seen = []

    class Watching(FakeElicitor):
        def ask(self, prompt, schema):
            seen.append(prompt)
            return super().ask(prompt, schema)

    store = sp.ResponseStore(Watching(), tmp_path / "responses")
    forward = rb.score(plan, store, agents, config.data, lambda n: grant_file).priors
    n_forward = len(seen)
    backward, failures = rb.reversed_priors(plan, store, agents, config.data, lambda n: grant_file)
    assert failures.empty
    assert len(backward) == len(forward)
    assert set(backward["prompt_id"].str.split("/").str[-1]) == {"reversed"}

    def listed(prompt):
        return re.findall(r"^- \[(\S+)\]", prompt, flags=re.M)

    priors_asked = [p for p in seen[:n_forward] if listed(p)]
    reversed_asked = seen[n_forward:]
    assert sorted(map(listed, reversed_asked)) == sorted(listed(p)[::-1] for p in priors_asked)


def test_plain_meaning_gets_content_and_priors_keep_the_parties_words(grant_file, tmp_path):  # noqa: F811
    config = load_config("configs/rebuild_plain.yaml")
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    plan = plan.assign(text_a="No construction necessary; plain and ordinary meaning.")
    seen = []

    class Plain(FakeElicitor):
        def ask(self, prompt, schema):
            seen.append(prompt)
            if "meaning" in schema["properties"]:
                data = {"meaning": "a fastener of any kind", "features": []}
                return Elicited(data, self.model, {"output_tokens": 5})
            return super().ask(
                prompt.replace(
                    "Construction A: No construction", "Construction A: a threaded screw"
                ),
                schema,
            )

    store = sp.ResponseStore(Plain(), tmp_path / "responses")
    agents = config["scoring"]["elicitation"]["agents"]
    r = rb.score(plan, store, agents, config.data, lambda n: grant_file)
    assert r.plain["meaning"].tolist() == ["on the disputed features, threaded: required"]
    assert not any("plain and ordinary meaning, as a person" in p for p in seen)  # no request
    bf = [p for p in seen if "Drafter A" in p]
    assert bf and all("plain meaning says: on the disputed features, threaded" in p for p in bf)
    assert all("Descriptions of examples" in p for p in bf)
    priors = [p for p in seen if "Candidate constructions" in p]
    assert priors and not any("plain meaning says" in p for p in priors)


def test_holistic_forecast_reads_the_passages_and_lists_three_options(grant_file, tmp_path):  # noqa: F811
    config = load_config("configs/rebuild.yaml")
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    agents = config["scoring"]["elicitation"]["agents"]
    seen = []

    class Watching(FakeElicitor):
        def ask(self, prompt, schema):
            seen.append(prompt)
            return super().ask(prompt, schema)

    store = sp.ResponseStore(Watching(), tmp_path / "responses")
    forecasts, failures = rb.holistic(plan, store, agents, config.data, lambda n: grant_file)
    assert failures.empty
    n_agents = config["rebuild"]["agents_short"]
    assert len(seen) == len(plan) * n_agents
    assert forecasts.groupby(["term_id", "agent_id"]).size().eq(3).all()
    # Each forecast is a distribution over the two proposals and "some other construction".
    total = forecasts.assign(p=np.exp(forecasts["log_p"])).groupby(["term_id", "agent_id"]).p.sum()
    assert np.allclose(total, 1.0)
    assert all(rb.OTHER_TEXT in p and "[" in p.split("<<<cache>>>")[0] for p in seen)
    assert forecasts["prompt_id"].str.startswith("holistic@").all()
