from __future__ import annotations

import anthropic
import httpx2
import pytest

from conftest import reply
from oculoncast import config
from oculoncast.llm import ResponseError, ServiceError, Usage, cost_usd

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


def ask(claude, **overrides):
    request = {
        "stage": "ground",
        "route": config.GROUND,
        "system": "rules",
        "content": [{"type": "text", "text": "hi"}],
        "schema": SCHEMA,
        "parse": lambda data: data["ok"],
    }
    return claude.ask(**{**request, **overrides})


def test_returns_the_parsed_structured_output(make_claude):
    claude, fake = make_claude([{"ok": True}])
    assert ask(claude) is True
    request = fake.requests[0]
    assert request["model"] == config.GROUND.model
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert request["output_config"]["effort"] == config.GROUND.effort
    assert "tool_choice" not in request


def test_system_prompt_is_marked_for_caching(make_claude):
    claude, fake = make_claude([{"ok": True}])
    ask(claude)
    assert fake.requests[0]["system"] == [
        {"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}
    ]


def test_output_the_parser_rejects_is_asked_for_once_more(make_claude):
    claude, fake = make_claude([{"nope": 1}, {"ok": True}])
    assert ask(claude) is True
    assert len(fake.requests) == 2


def test_gives_up_after_the_second_bad_output(make_claude):
    claude, _ = make_claude([{"nope": 1}, "not json"])
    with pytest.raises(ResponseError):
        ask(claude)


@pytest.mark.parametrize("stop_reason", ["max_tokens", "schema_enforcement_failed"])
def test_unfinished_output_is_never_parsed(make_claude, stop_reason):
    claude, _ = make_claude([reply({"ok": True}, stop_reason=stop_reason) for _ in range(2)])
    with pytest.raises(ResponseError, match=stop_reason):
        ask(claude)


def test_refusal_is_not_retried(make_claude):
    claude, fake = make_claude([reply("", stop_reason="refusal")])
    with pytest.raises(ResponseError, match="refusal"):
        ask(claude)
    assert len(fake.requests) == 1


def test_api_errors_abort_the_stage(make_claude):
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "http://x"))
    claude, _ = make_claude([error])
    with pytest.raises(ServiceError):
        ask(claude)


def test_input_tokens_already_exclude_cached_tokens():
    usage = Usage(input_tokens=100, cache_read_tokens=10_000, cache_write_tokens=2_000, output_tokens=50)
    price = config.MODEL_PRICING["claude-sonnet-5-6"]
    expected = (100 * price.input + 10_000 * price.cache_read + 2_000 * price.cache_write + 50 * price.output) / 1e6
    assert cost_usd("claude-sonnet-5-6", usage) == pytest.approx(expected)


def test_every_attempt_is_billed_to_its_stage(make_claude, state):
    claude, _ = make_claude([{"nope": 1}, {"ok": True}])
    ask(claude)
    one_call = cost_usd(config.GROUND.model, Usage(1000, 0, 0, 100))
    assert state.cost["by_stage"]["ground"] == pytest.approx(2 * one_call)
    assert state.cost["total_usd"] == pytest.approx(2 * one_call)
    assert state.cost["tokens"]["input"] == 2000


def test_a_fallback_model_is_billed_at_its_own_rate(make_claude, state):
    claude, _ = make_claude([reply({"ok": True}, model="claude-haiku-5-5")])
    ask(claude)
    assert state.cost["total_usd"] == pytest.approx(cost_usd("claude-haiku-5-5", Usage(1000, 0, 0, 100)))
