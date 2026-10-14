import numpy as np
import pandas as pd

from markmanator.aggregate import aggregate
from markmanator.aggregate.regimes import Regime
from markmanator.aggregate.sweep import sweep
from markmanator.demo import TERM
from test_posterior import evidence


def test_express_definition_determines_phillips(config):
    """A definition swamps a prior favoring the rival at every admissible λ."""
    ev = evidence(
        {"broad": 0.9, "defined": 0.1},
        {
            "definition": {"broad": -4.5, "defined": 4.5},
            "embodiment": {"broad": 0.5, "defined": -0.5},
        },
        config.channels,
    )
    result = sweep(ev, Regime.from_config(config, "phillips"), samples=500, seed=1)
    assert result.top == "defined"
    assert result.determinate
    assert result.win_share["defined"] == 1.0


def test_embodiment_only_term_is_open_under_phillips(config):
    ev = evidence(
        {"broad": 0.7, "narrow": 0.3},
        {"embodiment": {"broad": -1.0, "narrow": 1.0}},
        config.channels,
    )
    result = sweep(ev, Regime.from_config(config, "phillips"), samples=2000, seed=1)
    # Default λ_emb = 0.3: margin = log(0.3/0.7) + 0.3 * 2 = -0.247, so broad leads.
    assert result.top == "broad"
    assert not result.determinate
    row = result.rivals.iloc[0]
    # Worst case pushes λ_emb to its upper limit, just below λ_present_invention ≤ 1.
    assert row["argmin_embodiment"] > 0.99
    assert 0 < result.win_share["narrow"] < 1


def test_lp_worst_case_bounds_samples(config):
    regime = Regime.from_config(config, "phillips")
    ev = evidence(
        {"a": 0.5, "b": 0.5},
        {"present_invention": {"a": 1.0, "b": -1.0}, "embodiment": {"a": -2.0, "b": 2.0}},
        config.channels,
    )
    result = sweep(ev, regime, samples=3000, seed=3)
    lams = regime.sample(3000, 3)
    lp = ev.log_posterior_many(lams)
    i, j = ev.candidates.index(result.top), 1 - ev.candidates.index(result.top)
    assert (lp[:, i] - lp[:, j]).min() >= result.rivals["min_margin"].iloc[0] - 1e-9


def test_samples_respect_constraints(config):
    for name in config["regimes"]:
        regime = Regime.from_config(config, name)
        lams = regime.sample(500, 0)
        assert all(regime.admissible(lam) for lam in lams)


def test_demo_regimes_disagree(demo_tables, config):
    result = aggregate(demo_tables, config)
    top = (
        result.posteriors.sort_values("probability")
        .groupby("regime")
        .tail(1)
        .set_index("regime")["cand_id"]
    )
    assert top["bayesian"] == "B"
    assert top["texas_digital"] == "A"
    assert (
        result.posteriors.query("regime == 'texas_digital'")["prior_source"].eq("dictionary").all()
    )
    assert result.posteriors.groupby("regime")["probability"].sum().round(12).eq(1.0).all()
    assert set(result.win_share["term_id"]) == {TERM}


def test_posteriors_reproduce_exactly_from_stored_tables(demo_tables, config, tmp_path):
    """Phase 2 gate: posteriors reproduce exactly from stored measurements."""
    from markmanator import tables

    for name, df in demo_tables.items():
        tables.write(df, name, tmp_path)
    stored = {name: tables.read(name, tmp_path) for name in demo_tables}
    first = aggregate(demo_tables, config).posteriors
    second = aggregate(stored, config).posteriors
    pd.testing.assert_frame_equal(first, second, check_exact=True)
    assert np.isfinite(first["log_odds"]).all()
