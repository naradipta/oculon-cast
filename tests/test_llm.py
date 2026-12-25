from __future__ import annotations

import pytest

from oculoncast import config, llm
from oculoncast.runstate import RunState


class _FakeUsage:
    def __init__(self, input_tokens=1000, output_tokens=100, cache_read_input_tokens=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read_input_tokens


class _FakeContentBlock:
    def __init__(self, type_="tool_use", name="my_tool", input=None):
        self.type = type_
        self.name = name
        self.input = input


class _FakeResponse:
    def __init__(self, content, stop_reason="tool_use", usage=None):
        self.content = content
        self.stop_reason = stop_reason
        self.usage = usage or _FakeUsage()


class _FakeMessages:
    def __init__(self, items):
        self._items = list(items)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self._items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeClient:
    def __init__(self, items):
        self.messages = _FakeMessages(items)


def _tool_schema(name="my_tool"):
    return {"name": name, "description": "d", "input_schema": {"type": "object", "properties": {}}}


def _call_tool(client, **overrides):
    kwargs = dict(
        client=client,
        model=config.MODEL_DISCOVER,
        system="system prompt",
        image_b64="Zm9v",
        image_media_type="image/png",
        tool_schema=_tool_schema(),
        tool_name="my_tool",
    )
    kwargs.update(overrides)
    return llm.call_tool(**kwargs)


def test_call_tool_returns_parsed_input_and_usage():
    response = _FakeResponse([_FakeContentBlock(input={"foo": "bar"})])
    client = _FakeClient([response])

    result, usage = _call_tool(client)

    assert result == {"foo": "bar"}
    assert usage.input_tokens == 1000
    assert usage.output_tokens == 100


def test_call_tool_forces_tool_choice_and_schema():
    response = _FakeResponse([_FakeContentBlock(input={})])
    client = _FakeClient([response])

    _call_tool(client)

    call = client.messages.calls[0]
    assert call["tool_choice"] == {"type": "tool", "name": "my_tool"}
    assert call["tools"] == [_tool_schema()]


def test_call_tool_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda _seconds: None)
    response = _FakeResponse([_FakeContentBlock(input={"ok": True})])
    client = _FakeClient([RuntimeError("transient"), response])

    result, _usage = _call_tool(client)

    assert result == {"ok": True}
    assert len(client.messages.calls) == 2


def test_call_tool_raises_after_max_retries(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda _seconds: None)
    client = _FakeClient([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])

    with pytest.raises(llm.ToolCallError):
        _call_tool(client, max_retries=3)

    assert len(client.messages.calls) == 3


def test_call_tool_raises_when_no_tool_use_block():
    response = _FakeResponse([_FakeContentBlock(type_="text", name=None, input=None)], stop_reason="end_turn")
    client = _FakeClient([response])

    with pytest.raises(llm.ToolCallError, match="end_turn"):
        _call_tool(client)


def test_estimate_cost_usd_matches_pricing_math():
    usage = llm.Usage(input_tokens=1_000_000, output_tokens=1_000_000, cached_input_tokens=0)
    cost = llm.estimate_cost_usd(config.MODEL_DISCOVER, usage)
    rates = config.MODEL_PRICING[config.MODEL_DISCOVER]
    assert cost == pytest.approx(rates["input"] + rates["output"])


def test_estimate_cost_usd_discounts_cached_tokens():
    usage = llm.Usage(input_tokens=1_000_000, output_tokens=0, cached_input_tokens=1_000_000)
    cost = llm.estimate_cost_usd(config.MODEL_DISCOVER, usage)
    rates = config.MODEL_PRICING[config.MODEL_DISCOVER]
    assert cost == pytest.approx(rates["cached_input"])


def test_record_call_cost_accumulates_into_run_state():
    state = RunState(run_id="r", app="demo", platform="web", input_video="input/x.mp4")
    usage = llm.Usage(input_tokens=1000, output_tokens=100, cached_input_tokens=0)

    cost1 = llm.record_call_cost(state, "discover", config.MODEL_DISCOVER, usage)
    cost2 = llm.record_call_cost(state, "discover", config.MODEL_DISCOVER, usage)

    assert state.cost["total_usd"] == pytest.approx(cost1 + cost2)
    assert state.cost["by_stage"]["discover"] == pytest.approx(cost1 + cost2)
    assert state.cost["tokens"]["input"] == 2000
    assert state.cost["tokens"]["output"] == 200
