import math

import numpy as np
import pandas as pd
import pytest

from markmanator.aggregate.posterior import TermEvidence, log_odds, pooled_log_prior
from markmanator.aggregate.potentials import ChannelScores


def evidence(prior: dict, scores: dict, channels) -> TermEvidence:
    cands = list(prior)
    lp = pd.Series(np.log(list(prior.values())), index=pd.Index(cands, name="cand_id"))
    s = pd.DataFrame(0.0, index=pd.Index(cands, name="cand_id"), columns=channels)
    for ch, vals in scores.items():
        s[ch] = [vals[c] for c in cands]
    zeros = pd.Series(0.0, index=channels)
    return TermEvidence("t", cands, lp, "ordinary", ChannelScores(s, zeros, zeros))


def test_odds_form_matches_plan(config):
    """O_post = O_ord × B^λ for two candidates."""
    channels = config.channels
    ev = evidence({"m1": 0.8, "m2": 0.2}, {"embodiment": {"m1": -1.0, "m2": 1.0}}, channels)
    lam = np.zeros(len(channels))
    lam[channels.index("embodiment")] = 0.3
    lp = ev.log_posterior(lam)
    o_ord, b = 0.8 / 0.2, math.exp(-2.0)
    assert math.exp(lp["m1"] - lp["m2"]) == pytest.approx(o_ord * b**0.3)
    assert np.exp(lp).sum() == pytest.approx(1.0)


def test_pairwise_odds_close_around_loops(config):
    channels = config.channels
    ev = evidence(
        {"a": 0.5, "b": 0.3, "c": 0.2},
        {"background": {"a": 0.4, "b": -0.1, "c": -0.3}},
        channels,
    )
    lp = ev.log_posterior(np.ones(len(channels)))
    loop = (lp["a"] - lp["b"]) + (lp["b"] - lp["c"]) + (lp["c"] - lp["a"])
    assert loop == pytest.approx(0.0, abs=1e-12)


def test_pooled_prior_is_geometric_mean():
    priors = pd.DataFrame(
        {
            "agent_id": ["x", "x", "y", "y"],
            "cand_id": ["A", "B", "A", "B"],
            "log_prior": np.log([0.9, 0.1, 0.5, 0.5]),
            "prior_source": "ordinary",
        }
    )
    pooled, used = pooled_log_prior(priors, ["A", "B"], "ordinary")
    expected = np.sqrt([0.45, 0.05])
    expected /= expected.sum()
    np.testing.assert_allclose(np.exp(pooled), expected)
    assert used == "ordinary"


def test_prior_fallback_is_recorded():
    priors = pd.DataFrame(
        {
            "agent_id": "x",
            "cand_id": ["A", "B"],
            "log_prior": np.log([0.5, 0.5]),
            "prior_source": "ordinary",
        }
    )
    _, used = pooled_log_prior(priors, ["A", "B"], "dictionary", fallback="ordinary")
    assert used == "ordinary"
    with pytest.raises(ValueError):
        pooled_log_prior(priors, ["A", "B"], "dictionary")


def test_log_odds_matches_definition():
    p = np.array([0.1, 0.5, 0.9])
    np.testing.assert_allclose(log_odds(np.log(p)), np.log(p / (1 - p)))
