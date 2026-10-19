import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from markmanator.scoring import backend_check as bc
from markmanator.scoring.backends import (
    ClaudeCodeElicitor,
    ClaudeElicitor,
    Incomplete,
    UsageLimit,
    make_elicitor,
)
from markmanator.scoring.backends.claude import CACHE_MARK, Elicited
from markmanator.scoring.pilot import ResponseStore

INIT = {"type": "system", "subtype": "init", "apiKeySource": "none", "tools": ["StructuredOutput"]}


def result(**fields):
    base = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "num_turns": 1,
        "stop_reason": "tool_use",
        "structured_output": {"passages": []},
        "usage": {
            "input_tokens": 12,
            "output_tokens": 30,
            "cache_creation_input_tokens": 4000,
            "cache_read_input_tokens": 0,
            "output_tokens_details": {"thinking_tokens": 20},
        },
        "modelUsage": {"claude-opus-5-5": {"outputTokens": 30}},
    }
    return base | fields


class FakeRun:
    """Stands in for subprocess.run: records each call and replies with events."""

    def __init__(self, *events):
        self.events = list(events) or [INIT, result()]
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append({"cmd": cmd} | kwargs)
        stdout = "\n".join(json.dumps(e) for e in self.events) + "\n"
        return SimpleNamespace(stdout=stdout, stderr="", returncode=0)


def elicitor(*events, **kw):
    run = FakeRun(*events)
    return ClaudeCodeElicitor(token="tok", run=run, **kw), run


def test_child_runs_on_the_token_alone(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-pass")
    monkeypatch.setenv("MARKMANATOR_ANTHROPIC_API_KEY", "sk-should-not-pass")
    monkeypatch.setenv("CLAUDE_CODE_EFFORT_LEVEL", "low")
    el, run = elicitor()
    el.ask("hi", {"type": "object"})
    env = run.calls[0]["env"]
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "tok"
    assert not {
        "ANTHROPIC_API_KEY",
        "MARKMANATOR_ANTHROPIC_API_KEY",
        "CLAUDE_CODE_EFFORT_LEVEL",
    } & set(env)
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "64000"
    cmd = run.calls[0]["cmd"]
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == {"type": "object"}


def test_cache_mark_keeps_its_breakpoint_in_stream_json():
    el, run = elicitor()
    el.ask(f"passages{CACHE_MARK}question", {"type": "object"})
    message = json.loads(run.calls[0]["input"])
    first, second = message["message"]["content"]
    assert first == {
        "type": "text",
        "text": "passages",
        "cache_control": {"type": "ephemeral", "ttl": "1h"},
    }
    assert second == {"type": "text", "text": "question"}


def test_structured_output_model_and_usage():
    el, _ = elicitor(INIT, result(structured_output={"passages": [{"passage_id": "p1"}]}))
    out = el.ask("hi", {})
    assert out.data == {"passages": [{"passage_id": "p1"}]}
    assert out.model == "claude-opus-5-5"
    assert out.backend == "claude_code"
    assert out.usage["cache_creation_input_tokens"] == 4000
    assert out.usage["thinking_tokens"] == 20


def test_usage_limit_halts_every_later_request():
    limit = result(is_error=True, api_error_status=429, result="You've hit your limit")
    el, run = elicitor(INIT, limit)
    with pytest.raises(UsageLimit):
        el.ask("hi", {})
    with pytest.raises(UsageLimit):
        el.ask("again", {})
    assert len(run.calls) == 1


def rate_limit(five_hour=0.1, seven_day=0.1, overage=False):
    windows = {"five_hour": {"utilization": five_hour}, "seven_day": {"utilization": seven_day}}
    info = {"status": "allowed", "isUsingOverage": overage, "unifiedWindows": windows}
    return {"type": "rate_limit_event", "rate_limit_info": info}


def test_the_plan_ceiling_keeps_the_answer_and_halts_later_requests():
    el, run = elicitor(INIT, rate_limit(seven_day=0.5), result())
    assert el.ask("hi", {}).data == {"passages": []}
    with pytest.raises(UsageLimit, match="seven_day window 50%"):
        el.ask("again", {})
    assert len(run.calls) == 1


def test_below_the_ceiling_requests_go_on():
    el, run = elicitor(INIT, rate_limit(five_hour=0.3, seven_day=0.2), result(), plan_ceiling=0.4)
    el.ask("hi", {})
    el.ask("again", {})
    assert len(run.calls) == 2


def test_extra_usage_halts():
    el, _ = elicitor(INIT, rate_limit(overage=True), result())
    el.ask("hi", {})
    assert "extra usage" in el.halted


def test_extra_usage_within_the_budget_goes_on_and_the_ledger_stops_it(tmp_path):
    ledger = tmp_path / "overage.jsonl"
    events = (INIT, rate_limit(five_hour=1.0, overage=True), result(total_cost_usd=0.6))
    kw = {"plan_ceiling": 1.0, "overage_budget_usd": 1.0, "overage_ledger": ledger}
    el, run = elicitor(*events, **kw)
    el.ask("hi", {})
    assert not el.halted  # a full window does not stop a run with a ceiling of 1
    el.ask("again", {})
    assert "extra-usage budget: $1.20" in el.halted
    # The ledger outlasts the run: a new run with the same budget asks nothing more.
    rerun, _ = elicitor(*events, **kw)
    rerun.ask("hi", {})
    assert "$1.80" in rerun.halted


def test_plan_requests_leave_the_ledger_alone(tmp_path):
    ledger = tmp_path / "overage.jsonl"
    el, _ = elicitor(
        INIT,
        rate_limit(),
        result(total_cost_usd=0.6),
        plan_ceiling=1.0,
        overage_budget_usd=1.0,
        overage_ledger=ledger,
    )
    el.ask("hi", {})
    assert not ledger.exists()


def test_failed_sign_in_halts():
    failed = result(is_error=True, api_error_status=401, result="Failed to authenticate.")
    el, run = elicitor(INIT, {"type": "assistant", "error": "authentication_failed"}, failed)
    with pytest.raises(RuntimeError, match="could not sign in"):
        el.ask("hi", {})
    with pytest.raises(UsageLimit):
        el.ask("again", {})
    assert len(run.calls) == 1


def test_an_api_key_sign_in_halts():
    el, _ = elicitor(INIT | {"apiKeySource": "ANTHROPIC_API_KEY"}, result())
    with pytest.raises(RuntimeError, match="not the plan token"):
        el.ask("hi", {})
    assert el.halted


def test_missing_structured_output_is_incomplete():
    el, _ = elicitor(INIT, result(structured_output=None))
    with pytest.raises(Incomplete):
        el.ask("hi", {})


def test_factory_picks_the_configured_backend(monkeypatch):
    monkeypatch.setenv("MARKMANATOR_CLAUDE_CODE_OAUTH_TOKEN", "tok")
    monkeypatch.setenv("MARKMANATOR_ANTHROPIC_API_KEY", "sk-test")
    cfg = {"model": "claude-opus-5-5", "effort": "high", "max_tokens": 64000}
    assert isinstance(make_elicitor(cfg | {"backend": "claude_code"}), ClaudeCodeElicitor)
    assert isinstance(make_elicitor(cfg), ClaudeElicitor)
    with pytest.raises(ValueError):
        make_elicitor(cfg | {"backend": "fax"})


def test_store_records_the_backend(tmp_path):
    el, _ = elicitor()
    store = ResponseStore(el, tmp_path)
    store.ask("bayes_factor", "a", "hi", {})
    (path,) = (tmp_path / "bayes_factor").glob("*.json")
    assert json.loads(path.read_text())["backend"] == "claude_code"
    assert store.ask("bayes_factor", "a", "hi", {}).backend == "claude_code"


def test_checked_view_refuses_prompts_the_reference_never_saw(tmp_path):
    class Echo:
        model, effort = "claude-opus-5-5", "high"

        def ask(self, prompt, schema):
            return Elicited({"passages": []}, self.model)

    reference = ResponseStore(Echo(), tmp_path / "ref")
    reference.ask("bayes_factor", "a", "known", {})
    store = ResponseStore(Echo(), tmp_path / "new")
    view = bc.Checked(store, reference, "bayes_factor", "a")
    assert view.ask("known", {}).data == {"passages": []}
    with pytest.raises(bc.PromptDrift):
        view.ask("changed", {})


def runs(n_terms=12, shift=0.0, scale=1.0, seed=1):
    """Canonical, replicate and new measurement rows for n_terms x 5 agents."""
    rng = np.random.default_rng(seed)
    rows = []
    for t in range(n_terms):
        for a in range(5):
            signal = rng.normal(0, 2, size=3)
            for name, noise, extra in [
                ("canonical", 1, 0),
                ("replicate", 1, 0),
                ("new", scale, shift),
            ]:
                for p, s in enumerate(signal):
                    rows.append(
                        {
                            "run": name,
                            "term_id": f"t{t}",
                            "agent_id": f"a{a}",
                            "passage_id": f"p{p}",
                            "log_bf": s + rng.normal(0, noise) + extra / 3,
                        }
                    )
    df = pd.DataFrame(rows)
    answered = [(f"t{t}", f"a{a}") for t in range(n_terms) for a in range(5)]
    return {name: g.drop(columns="run") for name, g in df.groupby("run")}, answered


def test_an_equivalent_backend_passes():
    r, answered = runs()
    verdict, table = bc.compare(r["canonical"], r["replicate"], r["new"], answered)
    assert verdict["passed"]
    assert len(table) == 60


def test_a_backend_that_leans_one_way_fails():
    r, answered = runs(shift=1.5)
    verdict, _ = bc.compare(r["canonical"], r["replicate"], r["new"], answered)
    assert verdict["bias_fails"] and not verdict["passed"]


def test_a_noisier_backend_fails():
    r, answered = runs(scale=3.0)
    verdict, _ = bc.compare(r["canonical"], r["replicate"], r["new"], answered)
    assert verdict["spread_fails"] and not verdict["passed"]


def test_a_lost_response_is_dropped_but_an_all_zero_term_counts():
    rows = pd.DataFrame(
        {"term_id": ["t1", "t1"], "agent_id": ["a1", "a2"], "passage_id": "p", "log_bf": [1.0, 2.0]}
    )
    index = pd.MultiIndex.from_tuples(
        [("t1", "a1"), ("t1", "a3"), ("t2", "a1")], names=["term_id", "agent_id"]
    )
    totals = bc.response_totals(rows, index)
    assert totals.iloc[0] == 1.0
    assert np.isnan(totals.iloc[1])  # t1 has rows, none from a3: a3's response was lost
    assert totals.iloc[2] == 0.0  # t2 has no rows: every agent answered all zeros
