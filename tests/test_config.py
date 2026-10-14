import pytest
import yaml

from markmanator.aggregate.regimes import Regime
from markmanator.config import load_config


def test_hash_is_stable(config):
    assert load_config().hash == config.hash


def test_overlay_changes_hash(tmp_path, config):
    overlay = tmp_path / "o.yaml"
    overlay.write_text(yaml.safe_dump({"sweep": {"samples": 10}}))
    other = load_config(overlay)
    assert other["sweep"]["samples"] == 10
    assert other["regimes"] == config["regimes"]
    assert other.hash != config.hash


@pytest.mark.parametrize("name", ["bayesian", "phillips", "texas_digital"])
def test_defaults_are_admissible(config, name):
    regime = Regime.from_config(config, name)
    assert regime.admissible(regime.default)


def test_unknown_channel_rejected(tmp_path):
    overlay = tmp_path / "o.yaml"
    overlay.write_text(yaml.safe_dump({"regimes": {"phillips": {"lambda": {"bogus": 1.0}}}}))
    with pytest.raises(ValueError, match="unknown"):
        load_config(overlay)


def test_inadmissible_default_rejected(tmp_path):
    overlay = tmp_path / "o.yaml"
    overlay.write_text(yaml.safe_dump({"regimes": {"phillips": {"lambda": {"embodiment": 0.9}}}}))
    with pytest.raises(ValueError, match="violates"):
        Regime.from_config(load_config(overlay), "phillips")


def test_secret_strips_quotes_and_whitespace(monkeypatch):
    from markmanator.config import secret

    for raw in ['"abc123"', "'abc123'", " abc123\n", '"abc123" ']:
        monkeypatch.setenv("MM_TEST_SECRET", raw)
        assert secret("MM_TEST_SECRET") == "abc123"
    monkeypatch.setenv("MM_TEST_SECRET", '"unbalanced')
    assert secret("MM_TEST_SECRET") == '"unbalanced'
    monkeypatch.delenv("MM_TEST_SECRET")
    assert secret("MM_TEST_SECRET") == ""
