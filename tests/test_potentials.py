import numpy as np
import pandas as pd
import pytest

from markmanator.aggregate.potentials import channel_scores, fit_potentials, orient


def pairs(rows):
    return pd.DataFrame(rows, columns=["cand_a", "cand_b", "log_bf"])


def test_coherent_pairs_recovered_exactly():
    s = {"A": 1.0, "B": -0.5, "C": -0.5}
    p = pairs([(a, b, s[a] - s[b]) for a, b in [("A", "B"), ("A", "C"), ("B", "C")]])
    scores, resid = fit_potentials(["A", "B", "C"], p)
    np.testing.assert_allclose(scores, [1.0, -0.5, -0.5])
    assert resid == pytest.approx(0.0, abs=1e-12)


def test_incoherent_loop_leaves_residual():
    p = pairs([("A", "B", 1.0), ("B", "C", 1.0), ("A", "C", -1.0)])
    _, resid = fit_potentials(["A", "B", "C"], p)
    assert resid > 0.5


def test_tree_needs_no_loops():
    p = pairs([("A", "B", 2.0), ("B", "C", 1.0)])
    scores, resid = fit_potentials(["A", "B", "C"], p)
    assert scores[0] - scores[2] == pytest.approx(3.0)
    assert resid == pytest.approx(0.0, abs=1e-12)


def test_disconnected_graph_rejected():
    p = pairs([("A", "B", 1.0)])
    with pytest.raises(ValueError, match="disconnected"):
        fit_potentials(["A", "B", "C"], p)


def test_orient_negates_swapped_pairs():
    m = pd.DataFrame({"cand_a": ["B"], "cand_b": ["A"], "log_bf": [2.0]})
    o = orient(m)
    assert (o["cand_a"].iloc[0], o["cand_b"].iloc[0], o["log_bf"].iloc[0]) == ("A", "B", -2.0)


def test_demo_scores_near_truth(demo_tables, config):
    from markmanator.demo import TERM, true_scores

    m = demo_tables["measurements"]
    m = m[(m["term_id"] == TERM) & (m["paraphrase_id"] == "base")]
    cs = channel_scores(m, demo_tables["passages"], ["A", "B", "C"], config.channels)
    truth = true_scores()
    for channel in truth.columns:
        np.testing.assert_allclose(cs.scores[channel], truth[channel], atol=0.35)
    assert (cs.scores["definition"] == 0).all()  # no evidence, no movement


def test_untagged_passage_rejected(demo_tables, config):
    passages = demo_tables["passages"].iloc[1:]
    with pytest.raises(ValueError, match="no channel"):
        channel_scores(demo_tables["measurements"], passages, ["A", "B", "C"], config.channels)
