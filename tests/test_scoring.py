import json
import math
from types import SimpleNamespace

import pandas as pd
import pytest

from markmanator.scoring.backends.claude import CACHE_MARK, ClaudeElicitor, Refused
from markmanator.scoring.bayes_factor import elicit_bayes_factors
from markmanator.scoring.prior import elicit_prior
from markmanator.segment.channels import apply_votes, elicit_channels


class FakeMessages:
    def __init__(self, payload, stop_reason="end_turn", model="claude-opus-5-5"):
        self.payload, self.stop_reason, self.model = payload, stop_reason, model
        self.calls = []

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        payload = self.payload(kwargs) if callable(self.payload) else self.payload
        message = SimpleNamespace(
            stop_reason=self.stop_reason,
            stop_details=SimpleNamespace(category="test"),
            model=self.model,
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )
        return FakeStream(message)


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


def prompt_text(kwargs):
    return "".join(block["text"] for block in kwargs["messages"][0]["content"])


def elicitor(payload, **kw):
    messages = FakeMessages(payload, **kw)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return ClaudeElicitor(client=client), messages


PASSAGES = pd.DataFrame(
    {"passage_id": ["p1", "p2"], "patent_no": "1234567", "text": ["one", "two"]}
)


def test_request_uses_structured_output_and_fallback():
    el, messages = elicitor({"passages": []})
    el.ask("hi", {"type": "object"})
    call = messages.calls[0]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"
    assert call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["messages"][0]["content"] == [{"type": "text", "text": "hi"}]


def test_cache_mark_splits_prompt_into_a_cached_prefix():
    el, messages = elicitor({"passages": []})
    result = el.ask(f"passages{CACHE_MARK}question", {"type": "object"})
    first, second = messages.calls[0]["messages"][0]["content"]
    assert first == {"type": "text", "text": "passages", "cache_control": {"type": "ephemeral"}}
    assert second == {"type": "text", "text": "question"}
    assert result.usage["input_tokens"] == 10


def test_stream_cut_off_midway_is_retried():
    import httpx2

    el, messages = elicitor({"passages": []})
    stream = messages.stream
    attempts = []

    def flaky(**kwargs):
        attempts.append(kwargs)
        if len(attempts) == 1:
            raise httpx2.RemoteProtocolError("peer closed connection")
        return stream(**kwargs)

    messages.stream = flaky
    assert el.ask("hi", {"type": "object"}).data == {"passages": []}
    assert len(attempts) == 2


def test_refusal_raises():
    el, _ = elicitor({}, stop_reason="refusal")
    with pytest.raises(Refused):
        el.ask("hi", {})


@pytest.mark.parametrize("seed", range(6))
def test_bayes_factor_orientation_survives_flip(seed):
    """Whichever order the agent sees, stored log B favors cand_a when the text does."""

    def answer(kwargs):
        prompt = prompt_text(kwargs)
        a_is_screw = "Construction A: screw" in prompt
        v = 2.0 if a_is_screw else -2.0
        return {"passages": [{"passage_id": p, "log_bf": v, "reason": "r"} for p in ("p1", "p2")]}

    el, _ = elicitor(answer, model="claude-opus-5-5")
    agent = {"agent_id": "a", "order_seed": seed, "prompt_variant": "plain"}
    rows = elicit_bayes_factors(
        el, agent, "t", "claim", "fastener", ("S", "screw"), ("D", "device"), PASSAGES
    )
    assert (rows["log_bf"] == 2.0).all()
    assert (rows["cand_a"] == "S").all()
    assert rows["model_family"].eq("claude").all()
    assert rows["prompt_id"].str.endswith("/plain").all()


def test_bayes_factor_records_unlisted_passages_as_zero():
    el, _ = elicitor({"passages": [{"passage_id": "p1", "log_bf": 1.5, "reason": "r"}]})
    agent = {"agent_id": "a", "order_seed": 1}
    rows = elicit_bayes_factors(el, agent, "t", "c", "x", ("A", "a"), ("B", "b"), PASSAGES)
    got = dict(zip(rows["passage_id"], rows["log_bf"].abs(), strict=True))
    assert got == {"p1": 1.5, "p2": 0.0}


def test_bayes_factor_restores_a_dropped_patent_prefix():
    passages = PASSAGES.assign(passage_id=["1234567:p1", "1234567:p2"])
    el, _ = elicitor({"passages": [{"passage_id": "p2", "log_bf": 1.5, "reason": "r"}]})
    agent = {"agent_id": "a", "order_seed": 1}
    rows = elicit_bayes_factors(el, agent, "t", "c", "x", ("A", "a"), ("B", "b"), passages)
    got = dict(zip(rows["passage_id"], rows["log_bf"].abs(), strict=True))
    assert got == {"1234567:p1": 0.0, "1234567:p2": 1.5}


def test_bayes_factor_passages_form_a_shared_prefix():
    """Two terms on the same patent send the same passage block to one agent."""
    el, messages = elicitor({"passages": []})
    agent = {"agent_id": "a", "order_seed": 3}
    for term in ("t1", "t2"):
        elicit_bayes_factors(el, agent, term, "c", term, ("A", "a"), ("B", "b"), PASSAGES)
    prefixes = [call["messages"][0]["content"][0]["text"] for call in messages.calls]
    assert prefixes[0] == prefixes[1]
    assert "[p1] one" in prefixes[0]


def test_prior_normalized_with_floor():
    el, _ = elicitor(
        {
            "assessments": [
                {"cand_id": "A", "probability": 0.8, "reason": "r"},
                {"cand_id": "B", "probability": 0.0, "reason": "r"},
            ]
        }
    )
    cands = pd.DataFrame({"cand_id": ["A", "B"], "text": ["a", "b"]})
    rows = elicit_prior(el, {"agent_id": "a", "order_seed": 1}, "t", "claim", "x", cands)
    probs = dict(zip(rows["cand_id"], rows["log_prior"].map(math.exp), strict=True))
    assert sum(probs.values()) == pytest.approx(1.0)
    assert probs["B"] > 0


def test_channel_votes_applied(config):
    el, _ = elicitor(
        {
            "passages": [
                {"passage_id": "p1", "channel": "definition"},
                {"passage_id": "p2", "channel": "embodiment"},
            ]
        }
    )
    votes = elicit_channels(el, {"agent_id": "a", "order_seed": 1}, PASSAGES, config["channels"])
    passages = PASSAGES.assign(channel=None, channel_agreement=float("nan"))
    tagged = apply_votes(passages, votes, config.data)
    assert tagged["channel"].tolist() == ["definition", "embodiment"]
    assert tagged["channel_agreement"].eq(1.0).all()
