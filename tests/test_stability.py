import re

import pandas as pd

from markmanator.diagnostics import diagnose
from markmanator.diagnostics.paraphrase import paraphrase_gate, paraphrase_stability
from markmanator.scoring import pilot as sp
from markmanator.scoring import stability as st
from markmanator.scoring.backends import Elicited
from test_score_pilot import FakeElicitor, _tables, grant_file  # noqa: F401


class RestatingElicitor(FakeElicitor):
    """Restates by prefixing "In other words,"; judges reject the third restatement.

    Bayes factors favor the screw by 4, or by 3 when the screw is restated, so
    the restated pair moves the total by one unit.
    """

    def ask(self, prompt, schema):
        item = schema["properties"]
        if "restatements" in item:
            text = re.search(r"Proposed construction: (.*)", prompt)[1]
            data = {"restatements": [f"In other words {i}, {text}" for i in range(1, 5)]}
            self.calls += 1
            return Elicited(data, self.model, {"output_tokens": 5})
        if "judgments" in item:
            ids = item["judgments"]["items"]["properties"]["restatement_id"]["enum"]
            data = [{"restatement_id": i, "equivalent": i != "r1", "reason": "r"} for i in ids]
            self.calls += 1
            return Elicited({"judgments": data}, self.model, {"output_tokens": 5})
        if "Construction A: In other words" not in prompt:
            return super().ask(prompt, schema)
        self.calls += 1
        a = prompt.split("Construction A:")[1].split("Construction B:")[0]
        size = 3.0 if "screw" in a else -3.0
        ids = re.findall(r"^\[(\S+?)\]", prompt, flags=re.M)
        scored = [{"passage_id": p, "log_bf": size, "reason": "r"} for p in ids if ":p0002" in p]
        return Elicited({"passages": scored}, self.model, {"output_tokens": 5})


def test_accept_keeps_first_restatements_every_judge_accepts():
    r = pd.DataFrame(
        {
            "term_id": "t",
            "cand_id": "a",
            "rank": [1, 2, 3, 4],
            "text": ["w", "x", "y", "z"],
            "votes_equivalent": [3, 2, 3, 3],
            "votes": 3,
        }
    )
    out = st.accept(r, n_keep=2)
    assert out["accepted"].tolist() == [True, False, True, True]
    assert out["paraphrase_id"].tolist() == ["para-1", pd.NA, "para-2", pd.NA]


def test_restated_runs_measure_wording_and_sampling(grant_file, tmp_path, config):  # noqa: F811
    cases, terms, candidates = _tables()
    plan, _ = sp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    agents = config["scoring"]["elicitation"]["agents"]
    fake = RestatingElicitor()
    store = sp.ResponseStore(fake, tmp_path / "responses")
    base = sp.score(plan, store, agents, config.data, lambda n: grant_file, workers=4)

    result = st.run(plan, store, agents, lambda n: grant_file, workers=4)
    assert result.failures.empty
    # r1 is rejected, so r2 and r3 become para-1 and para-2 for both proposals.
    used = result.restatements.dropna(subset=["paraphrase_id"])
    assert sorted(used["text"].str.extract(r"words (\d)")[0].unique()) == ["2", "3"]
    assert len(result.pairs) == 2 and result.pairs["restated_a"].all()
    # 2 restatement requests, 6 judgments, then 5 agents x (2 paraphrases + 1 replicate).
    assert fake.calls == 20 + 2 + 6 + 15
    m = pd.concat([base.measurements, result.measurements], ignore_index=True)
    assert set(m["paraphrase_id"]) == {"base", "para-1", "para-2", "replicate-1"}
    # A replicate repeats the canonical prompt word for word.
    rep = m[m["paraphrase_id"] == "replicate-1"]
    assert (rep["log_bf"] == 4.0).all()

    stability = paraphrase_stability(m)
    row = stability.iloc[0]
    assert row["n_paraphrases"] == 3 and row["gap"] == 4.0
    assert abs(row["paraphrase_sd"] - pd.Series([4.0, 3.0, 3.0]).std()) < 1e-12
    assert row["stable"] and row["sign_flips"] == 0
    assert paraphrase_gate(stability)["passed"]

    tables = {
        "candidates": base.candidates,
        "passages": base.passages,
        "measurements": m,
        "priors": base.priors,
        "channel_votes": base.channel_votes,
    }
    report = diagnose(tables, config)
    assert report["replicate_noise"]["replicate_sd"].tolist() == [0.0]
    # Dispersion and signal-to-noise rest on the canonical run alone.
    assert report["pair_dispersion"]["n_agents"].tolist() == [5]

    offline = sp.ResponseStore(
        None, tmp_path / "responses", model=fake.model, effort=fake.effort, offline=True
    )
    again = st.run(plan, offline, agents, lambda n: grant_file, workers=4)
    assert offline.asked == 0
    pd.testing.assert_frame_equal(again.measurements, result.measurements)
    pd.testing.assert_frame_equal(again.restatements, result.restatements)
