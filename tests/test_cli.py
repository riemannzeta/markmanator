import json

from markmanator.cli import main


def test_demo_end_to_end(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "regime=phillips" in out and "paraphrase gate" in out
    manifest = json.loads((tmp_path / "aggregate" / "run.json").read_text())
    assert len(manifest["config_hash"]) == 16
    assert (tmp_path / "aggregate" / "posteriors.parquet").exists()
    assert (tmp_path / "diagnostics" / "loops.parquet").exists()


def test_config_command(capsys):
    assert main(["config"]) == 0
    assert "phillips" in capsys.readouterr().out
