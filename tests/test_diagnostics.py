import numpy as np
import pandas as pd

from markmanator.diagnostics import diagnose
from markmanator.diagnostics.agreement import channel_agreement
from markmanator.diagnostics.loops import loop_coherence
from markmanator.diagnostics.paraphrase import paraphrase_gate, paraphrase_stability
from markmanator.tables import BASE_PARAPHRASE


def meas(rows):
    """rows: (agent, cand_a, cand_b, log_bf[, paraphrase])"""
    out = []
    for r in rows:
        agent, a, b, v = r[:4]
        out.append(
            {
                "term_id": "t",
                "cand_a": a,
                "cand_b": b,
                "passage_id": "p1",
                "agent_id": agent,
                "model_family": "f",
                "paraphrase_id": r[4] if len(r) > 4 else BASE_PARAPHRASE,
                "log_bf": v,
            }
        )
    return pd.DataFrame(out)


def test_coherent_agents_close_loops(config):
    s = {"A": 1.0, "B": 0.0, "C": -1.0}
    rows = [
        (agent, a, b, s[a] - s[b])
        for agent in ("x", "y", "z")
        for a, b in [("A", "B"), ("B", "C"), ("A", "C")]
    ]
    loops = loop_coherence(meas(rows), config.data)
    assert len(loops) == 1
    assert abs(loops["sum"].iloc[0]) < 1e-12
    assert not loops["flag"].iloc[0]
    assert loops["agent_coherent_share"].iloc[0] == 1.0
    assert not loops["majority_cycle"].iloc[0]


def test_condorcet_cycle_detected(config):
    """Each agent is coherent, yet the majority prefers A>B, B>C, and C>A."""
    rankings = {
        "x": {"A": 2, "B": 1, "C": 0},
        "y": {"B": 2, "C": 1, "A": 0},
        "z": {"C": 2, "A": 1, "B": 0},
    }
    rows = [
        (agent, a, b, float(r[a] - r[b]))
        for agent, r in rankings.items()
        for a, b in [("A", "B"), ("B", "C"), ("A", "C")]
    ]
    loops = loop_coherence(meas(rows), config.data)
    assert loops["agent_coherent_share"].iloc[0] == 1.0
    assert loops["majority_cycle"].iloc[0]
    assert abs(loops["sum"].iloc[0]) < 1e-12  # means still close: the cycle is in the votes


def test_paraphrase_instability_flagged():
    rows = [("x", "A", "B", 0.5), ("x", "A", "B", -1.5, "p1"), ("x", "A", "B", 2.5, "p2")]
    st = paraphrase_stability(meas(rows))
    assert not st["stable"].iloc[0]
    assert paraphrase_gate(st)["passed"] is False


def test_channel_agreement_flags_split_votes(config):
    votes = pd.DataFrame(
        {
            "passage_id": ["p"] * 5 + ["q"] * 5,
            "agent_id": list("abcde") * 2,
            "channel": ["definition"] * 3 + ["embodiment"] * 2 + ["background"] * 5,
        }
    )
    out = channel_agreement(votes, config.data).set_index("passage_id")
    assert out.loc["p", "channel"] == "definition"
    assert out.loc["p", "channel_agreement"] == 0.6
    assert out.loc["p", "flag"]
    assert not out.loc["q", "flag"]


def test_diagnose_runs_on_demo(demo_tables, config):
    report = diagnose(demo_tables, config)
    assert report["pair_dispersion"]["n_agents"].eq(5).all()
    assert report["paraphrase_gate"]["terms_tested"] == 1
    snr = report["snr"].iloc[0]
    assert snr["n_agents"] == 5 and np.isfinite(snr["snr"])
    flagged = report["channel_agreement"].query("flag")["passage_id"].tolist()
    assert flagged == ["demo:p0005"]
