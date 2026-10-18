import re
from itertools import combinations

import pandas as pd
import pytest

from markmanator.scoring import joint as jt
from markmanator.scoring.backends import Elicited

PASSAGES = pd.DataFrame(
    {
        "patent_no": ["1234567"] * 3,
        "passage_id": ["1234567:p0001", "1234567:p0002", "1234567:c001"],
        "text": ["A fastener joins two boards.", "The screw is threaded.", "1. A fastener."],
    }
)
CANDIDATES = [
    ("t1:plaintiff", "any fastener"),
    ("t1:defendant", "a threaded screw"),
    ("t1:claude-a-narrowest", "a threaded screw of steel"),
]


def fit(text: str, passage: str) -> float:
    """A consistent reader: the threaded-screw passage favors screw constructions."""
    return 2.0 if passage.endswith(":p0002") and "screw" in text else 0.0


class JointFake:
    model = "claude-sonnet-5-5"

    def __init__(self):
        self.prompts = []

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        reference = re.search(r"^Reference construction R: (.+)$", prompt, re.M)[1]
        labels = dict(re.findall(r"^(C\d+): (.+)$", prompt, re.M))
        ids = re.findall(r"^\[(\S+?)\]", prompt, re.M)
        rows = [
            {
                "passage_id": pid,
                "log_bf": {lab: fit(t, pid) - fit(reference, pid) for lab, t in labels.items()},
                "reason": "r",
            }
            for pid in ids
            if pid.endswith(":p0002")
        ]
        return Elicited({"passages": rows}, self.model, {"output_tokens": 5})


def scores_for(reference: str, seed: int) -> pd.DataFrame:
    agent = {"agent_id": f"agent-{seed:02d}", "prompt_variant": "plain", "order_seed": seed}
    return jt.elicit_joint(
        JointFake(), agent, "t1", "1. A fastener.", "fastener", CANDIDATES, reference, PASSAGES
    )


def test_joint_request_scores_every_candidate_on_every_passage():
    s = scores_for("t1:plaintiff", 1)
    assert len(s) == len(PASSAGES) * len(CANDIDATES)
    assert (s.loc[s["cand_id"] == "t1:plaintiff", "score"] == 0).all()
    p2 = s[s["passage_id"] == "1234567:p0002"].set_index("cand_id")["score"]
    assert p2["t1:defendant"] == pytest.approx(2.0)
    assert p2["t1:claude-a-narrowest"] == pytest.approx(2.0)
    # Unlisted passages are recorded as 0 for every candidate.
    assert (s.loc[s["passage_id"] != "1234567:p0002", "score"] == 0).all()


def test_labels_hide_sources_and_the_schema_requires_each_label():
    fake = JointFake()
    agent = {"agent_id": "agent-01", "prompt_variant": "plain", "order_seed": 1}
    jt.elicit_joint(
        fake, agent, "t1", "1. A fastener.", "fastener", CANDIDATES, "t1:plaintiff", PASSAGES
    )
    prompt = fake.prompts[0]
    assert "plaintiff" not in prompt and "defendant" not in prompt
    assert set(re.findall(r"^(C\d+):", prompt, re.M)) == {"C1", "C2"}
    schema = jt.joint_schema(["C1", "C2"])
    item = schema["properties"]["passages"]["items"]["properties"]["log_bf"]
    assert item["required"] == ["C1", "C2"]


def test_pairwise_rows_are_differences_so_loops_close():
    m = jt.pairwise(scores_for("t1:defendant", 2))
    totals = m.groupby(["cand_a", "cand_b"])["log_bf"].sum()
    assert len(totals) == 3  # every pair of three candidates
    a, b, c = sorted(c for c, _ in CANDIDATES)
    loop = totals[(a, b)] + totals[(b, c)] - totals[(a, c)]
    assert loop == pytest.approx(0.0)
    assert set(m.columns) >= {"meas_id", "cand_a", "cand_b", "passage_id", "agent_id", "log_bf"}


def test_a_consistent_reader_is_reference_invariant():
    s = pd.concat([scores_for("t1:plaintiff", 1), scores_for("t1:defendant", 2)])
    inv = jt.reference_invariance(s, "t1:plaintiff")
    assert inv["t1:plaintiff"].tolist() == pytest.approx(inv["t1:defendant"].tolist())
    assert inv.loc["t1:defendant", "t1:plaintiff"] == pytest.approx(2.0)


def test_every_pair_appears_once():
    m = jt.pairwise(scores_for("t1:plaintiff", 3))
    pairs = set(m[["cand_a", "cand_b"]].itertuples(index=False, name=None))
    assert pairs == set(combinations(sorted(c for c, _ in CANDIDATES), 2))


def test_centered_design_names_no_reference_and_centers_scores():
    fake = CenteredFake()
    agent = {"agent_id": "agent-01", "prompt_variant": "plain", "order_seed": 1}
    s = jt.elicit_joint(fake, agent, "t1", "1. A fastener.", "fastener", CANDIDATES, None, PASSAGES)
    assert "Reference construction" not in fake.prompts[0]
    assert set(re.findall(r"^(C\d+):", fake.prompts[0], re.M)) == {"C1", "C2", "C3"}
    assert (s["reference"] == "centered").all()
    sums = s.groupby("passage_id")["score"].sum()
    assert sums.abs().max() == pytest.approx(0.0)
    m = jt.pairwise(s)
    p2 = m[m["passage_id"] == "1234567:p0002"].set_index(["cand_a", "cand_b"])["log_bf"]
    assert p2[("t1:defendant", "t1:plaintiff")] == pytest.approx(2.0)


class CenteredFake(JointFake):
    """Scores without a reference; deliberately uncentered, as an agent might."""

    def ask(self, prompt, schema):
        self.prompts.append(prompt)
        labels = dict(re.findall(r"^(C\d+): (.+)$", prompt, re.M))
        ids = re.findall(r"^\[(\S+?)\]", prompt, re.M)
        rows = [
            {
                "passage_id": pid,
                "log_bf": {lab: fit(t, pid) for lab, t in labels.items()},
                "reason": "r",
            }
            for pid in ids
            if pid.endswith(":p0002")
        ]
        return Elicited({"passages": rows}, self.model, {"output_tokens": 5})
