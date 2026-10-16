import re

import pandas as pd

from markmanator.candidates import dedupe as dd
from markmanator.candidates import generate as gen
from markmanator.candidates import pilot as cp
from markmanator.candidates import rounds as rd
from markmanator.mismatch import branch as br
from markmanator.mismatch.detect import count_phrase, detect
from markmanator.scoring import pilot as sp
from markmanator.scoring.backends import Elicited
from markmanator.validate.coverage import covered, ruling_text
from test_score_pilot import FakeElicitor, _tables, grant_file  # noqa: F401


class CandidateElicitor:
    """Answers generation, dedupe, and coverage requests by schema shape.

    Generators propose a copy of the plaintiff's construction, a threaded
    fastener, and name "screw" as the spec's word; as neutral judges they
    adopt plain meaning. Judges merge every candidate that mentions a screw
    and match the ruling's key word.
    """

    model = "claude-opus-5-5"
    effort = "high"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt, schema):
        self.calls += 1
        item = schema["properties"]
        listing = re.findall(r"^- \[(c\d+)\] (.*)$", prompt, flags=re.M)
        if "spec_terms" in item:
            data = {
                "candidates": [
                    {"axis": "broadest", "text": "A threaded screw.", "same_as": "", "reason": "r"},
                    {
                        "axis": "intermediate",
                        "text": "a screw with threads",
                        "same_as": "",
                        "reason": "r",
                    },
                    {"axis": "narrowest", "text": "a rivet", "same_as": "", "reason": "r"},
                ],
                "spec_terms": ["screw"],
                "explicit_link": True,
                "link_passage": "a fastener means a threaded screw",
            }
        elif "constructions" in item:
            data = {
                "constructions": [
                    {"role": "adopt", "plain_meaning": True, "text": "", "reason": "r"},
                    {
                        "role": "alternative",
                        "plain_meaning": False,
                        "text": "a bolt",
                        "reason": "r",
                    },
                ]
            }
        elif "groups" in item:
            screws = [c for c, text in listing if "screw" in text]
            data = {"groups": [{"members": screws, "reason": "same"}]}
        else:
            ruling = re.search(r"The court's ruling: (.*)", prompt)[1]
            key = "Plain" if ruling.startswith("Plain") else "screw"
            data = {
                "matches": [c for c, text in listing if key in text],
                "closest": "",
                "reason": "r",
            }
        return Elicited(data, self.model, {"output_tokens": 5})


def test_seeds_skip_indefiniteness_and_add_plain_meaning():
    _, _, candidates = _tables()
    s = gen.seeds("c1#t02", candidates[candidates["term_id"] == "c1#t02"])
    assert s["cand_id"].tolist() == ["c1#t02:defendant", "c1#t02:plain"]
    assert s["source"].tolist() == ["party_b", "plain_meaning"]


def test_drop_verbatim_keeps_the_seed():
    df = pd.DataFrame(
        {
            "cand_id": ["a", "b", "c"],
            "term_id": "t",
            "text": ["a threaded screw", "A threaded screw.", "a bolt"],
        }
    )
    assert gen.drop_verbatim(df)["cand_id"].tolist() == ["a", "c"]


def test_cluster_merges_majority_pairs_under_the_party_representative():
    df = pd.DataFrame(
        {
            "cand_id": ["g1", "pa", "g2", "pl"],
            "term_id": "t",
            "source": ["generated", "party_a", "generated", "plain_meaning"],
        }
    )
    partitions = [[["g1", "pa", "g2"], ["pl"]], [["g1", "pa"], ["g2"], ["pl"]], [["g1"], ["pa"]]]
    votes = dd.pair_votes("t", list(df["cand_id"]), partitions)
    out = dd.cluster(df, votes, 0.5).set_index("cand_id")
    # g1-pa: 2 of 3 merge; g2 joins with 1 of 3, too few.
    assert out.loc["g1", "cluster_id"] == "pa" and out.loc["pa", "representative"]
    assert out.loc["g2", "cluster_id"] == "g2"
    assert abs(out.loc["g1", "cluster_min_share"] - 2 / 3) < 1e-9
    assert pd.isna(out.loc["pl", "cluster_min_share"])


def test_mismatch_counts_parallel_terms_against_the_claim_term():
    spec = "A fastener means a screw. Screws engage bores. The screw turns. Two screws."
    assert count_phrase("screw", spec) == 4
    reports = [{"spec_terms": ["screw"], "explicit_link": True}, {"spec_terms": ["Screw"]}]
    row = detect("t", "fastener", spec, reports, ratio=4.0)
    assert row["parallel_spec_term"] == "screw" and row["parallel_votes"] == 2
    assert row["claim_term_count"] == 1 and row["mismatch_flag"]
    assert not detect("t", "fastener", spec, reports, ratio=5.0)["mismatch_flag"]


def test_covered_needs_a_majority_of_judges():
    row = covered("t", [["a"], ["a", "b"], []], 0.5)
    assert row["matched"] == ["a"] and row["covered"]
    split = covered("t", [["a"], ["b"], []], 0.5)
    assert split["matched"] == [] and split["covered"]  # two of three matched something
    assert not covered("t", [["a"], [], []], 0.5)["covered"]


def test_ruling_text_names_plain_meaning():
    assert ruling_text(pd.Series({"ruling": "plain_meaning", "district_construction": ""})) == (
        "Plain and ordinary meaning"
    )


def _outcomes():
    return pd.DataFrame(
        {
            "term_id": ["c1#t01", "c1#t02", "c1#t03"],
            "district_construction": ["a threaded screw", "", "a unit"],
            "ruling": ["construed", "plain_meaning", "agreed"],
            "adopted_from": ["plaintiff", "neither", "both"],
        }
    )


def test_run_generates_merges_and_checks_coverage(grant_file, tmp_path, config):  # noqa: F811
    cases, terms, candidates = _tables()
    plan = cp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    assert plan["term_id"].tolist() == ["c1#t01", "c1#t02", "c1#t03"]
    agents = config["scoring"]["elicitation"]["agents"][:2]
    fake = CandidateElicitor()
    store = sp.ResponseStore(fake, tmp_path / "responses")

    def go(s):
        return cp.run(
            plan, candidates, _outcomes(), s, s, agents, lambda n: grant_file, config.data
        )

    result = go(store)
    assert result.failures.empty
    # 2 agents x 2 generation requests x 3 terms; 3 dedupe judges x 3 terms;
    # 3 coverage judges x 2 ruled terms ("agreed" is not checked).
    assert fake.calls == 12 + 9 + 6
    c = result.candidates[result.candidates["term_id"] == "c1#t01"].set_index("cand_id")
    # The generators' copy of the plaintiff's words is dropped; the paraphrase
    # merges into the plaintiff's cluster.
    assert "c1#t01:claude-a-broadest" not in c.index
    assert c.loc["c1#t01:claude-a-intermediate", "cluster_id"] == "c1#t01:plaintiff"
    cov = result.coverage.set_index("term_id")
    assert cov.loc["c1#t01", "covered"] and cov.loc["c1#t01", "by_party"]
    assert cov.loc["c1#t01", "matched"] == "c1#t01:plaintiff"
    # Plain meaning is covered by the seed, and a generator proposed it too.
    assert cov.loc["c1#t02", "covered"] and cov.loc["c1#t02", "by_generator"]
    assert not cov.loc["c1#t02", "plain_seed_only"]
    m = result.mismatch.set_index("term_id")
    assert m.loc["c1#t01", "parallel_spec_term"] == "screw"
    assert m.loc["c1#t01", "explicit_link_votes"] == 2

    offline = go(sp.ResponseStore(None, tmp_path / "responses", "claude-opus-5-5", "high", True))
    pd.testing.assert_frame_equal(offline.candidates, result.candidates)
    pd.testing.assert_frame_equal(offline.coverage, result.coverage)


class RoundsElicitor(CandidateElicitor):
    """Generation and judging as above; priors, Bayes factors, and channels as in Phase 2."""

    def __init__(self):
        super().__init__()
        self.scoring = FakeElicitor()

    def ask(self, prompt, schema):
        if {"spec_terms", "constructions", "groups", "matches"} & set(schema["properties"]):
            return super().ask(prompt, schema)
        self.calls += 1
        if "p_same" in schema["properties"]:
            data = {
                "p_same": 0.8,
                "explicit_link": True,
                "link_passage": "",
                "claim_broader": False,
                "reason": "r",
            }
            return Elicited(data, self.model, {"output_tokens": 5})
        result = self.scoring.ask(prompt, schema)
        if "names a different element" in prompt:  # the diff branch hears only the claims
            for p in result.data.get("passages", []):
                p["log_bf"] = p["log_bf"] / 8
        return result


def test_star_pairs_join_seeds_and_hang_the_rest_on_two_hubs():
    reps = pd.DataFrame(
        {
            "cand_id": ["g1", "pl", "pb", "pa", "g2"],
            "source": ["generated", "plain_meaning", "party_b", "party_a", "generated"],
            "round": [1, 0, 0, 0, 2],
        }
    )
    assert rd.star_pairs(reps) == [
        ("pa", "pb"),
        ("pa", "pl"),
        ("pb", "pl"),
        ("pa", "g1"),
        ("pb", "g1"),
        ("pa", "g2"),
        ("pb", "g2"),
    ]


def test_rounds_score_until_the_set_settles(grant_file, tmp_path, config):  # noqa: F811
    cases, terms, candidates = _tables()
    plan = cp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    plan = plan[plan["term_id"] == "c1#t01"]
    agents = config["scoring"]["elicitation"]["agents"]
    fake = RoundsElicitor()
    store = sp.ResponseStore(fake, tmp_path / "responses")
    scorer = rd.Scorer(store, agents, config)
    result = rd.run(
        plan, candidates, _outcomes(), store, store, agents[:3], scorer, lambda n: grant_file
    )
    assert result.failures.empty, result.failures
    r = result.rounds.set_index("round")
    # Round 1 adds two candidates (the rivet and the bolt; the screw paraphrase
    # merges with the plaintiff). Round 2's generator repeats round 1 word for
    # word, so nothing moves and the term settles before round 3.
    assert r.loc[0, "candidates"] == 3
    assert r.loc[1, "new"] == 2 and r.loc[1, "absorbed"] > 0 and not r.loc[1, "settled"]
    assert r.loc[2, "new"] == 0 and r.loc[2, "settled"] and r.loc[2, "final"]
    assert 3 not in r.index
    assert set(result.scored["round"]) == {0, 1}
    pairs = set(zip(result.measurements["cand_a"], result.measurements["cand_b"], strict=True))
    assert ("c1#t01:plaintiff", "c1#t01:claude-a-narrowest") in pairs
    assert result.priors["cand_id"].nunique() == len(result.scored)
    assert result.coverage.set_index("term_id").loc["c1#t01", "covered"]


def test_branches_score_a_mismatched_term_both_ways(grant_file, tmp_path, config):  # noqa: F811
    cases, terms, candidates = _tables()
    plan = cp.plan_terms(terms, candidates, cases, lambda n: grant_file)
    plan = plan[plan["term_id"] == "c1#t01"]
    agents = config["scoring"]["elicitation"]["agents"]
    store = sp.ResponseStore(RoundsElicitor(), tmp_path / "responses")
    scorer = rd.Scorer(store, agents, config)
    result = rd.run(
        plan, candidates, _outcomes(), store, store, agents[:1], scorer, lambda n: grant_file
    )
    flagged = pd.DataFrame({"term_id": ["c1#t01"], "parallel_spec_term": ["screw"]})
    out = br.run(
        flagged,
        plan,
        result.scored,
        result.measurements,
        result.priors,
        result.passages,
        cp.passages_for(plan, lambda n: grant_file),
        store,
        agents,
        config,
        ["phillips"],
    )
    assert out["branch_failures"].empty, out["branch_failures"]
    assert len(out["synonymy"]) == 5 and (out["synonymy"]["p_same"] == 0.8).all()
    assert set(out["branch_measurements"]["synonym_branch"]) == {"same", "diff"}
    post = out["branch_posteriors"].set_index("cand_id")
    assert {"base", "same", "diff", "mixed"} <= set(post.columns)
    mixed = 0.8 * post["same"] + 0.2 * post["diff"]
    assert (post["mixed"] - mixed).abs().max() < 1e-12
    assert abs(post["mixed"].sum() - 1) < 1e-9
    flag = out["bifurcation"].iloc[0]
    # Every agent says "same", so the term has one camp, whatever the gap.
    assert flag["share_above"] == 1.0 and not flag["bifurcated"]
    assert abs(flag["log_bf_same"]) > abs(flag["log_bf_diff"])


def test_mismatch_skips_clauses_and_the_claims_own_words():
    spec = "The SC routes calls. " * 6 + "A saturation threshold applies. " * 6
    sc = [{"spec_terms": ["SC"]}]
    assert not detect("t", "session controller", spec, sc, ratio=5.0)["mismatch_flag"]
    sat = [{"spec_terms": ["saturation threshold"]}]
    assert not detect("t", "saturation threshold value", spec, sat, ratio=5.0)["mismatch_flag"]
    clause = detect("t", "means for routing a call to an endpoint", spec, sc, ratio=5.0)
    assert not clause["eligible"] and not clause["mismatch_flag"]


def test_bracketed_passage_ids_resolve():
    from markmanator.scoring.bayes_factor import _resolve_id

    ids = ["1234567:p0002", "1234567:c001"]
    assert _resolve_id("[1234567:p0002]", ids) == "1234567:p0002"
    assert _resolve_id("c001", ids) == "1234567:c001"
