from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from . import config


class ToolCallError(RuntimeError):
    """Raised when a forced tool-use call fails after all retries, or the
    response doesn't contain the expected tool_use block."""


@dataclass
class Usage:
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0

    @classmethod
    def from_response(cls, response: Any) -> "Usage":
        usage = response.usage
        return cls(
            input_tokens=getattr(usage, "input_tokens", 0),
            output_tokens=getattr(usage, "output_tokens", 0),
            cached_input_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
        )


def estimate_cost_usd(model: str, usage: Usage) -> float:
    rates = config.MODEL_PRICING[model]
    billable_input = usage.input_tokens - usage.cached_input_tokens
    cost = (
        billable_input * rates["input"]
        + usage.cached_input_tokens * rates["cached_input"]
        + usage.output_tokens * rates["output"]
    ) / 1_000_000
    return cost


def record_call_cost(state: Any, stage: str, model: str, usage: Usage) -> float:
    """Accumulate a call's cost and token usage into RunState.cost. Returns the
    cost in USD for this call so the caller can log/print it if useful."""
    cost = estimate_cost_usd(model, usage)
    state.cost["total_usd"] = round(state.cost["total_usd"] + cost, 6)
    state.cost["by_stage"][stage] = round(state.cost["by_stage"].get(stage, 0.0) + cost, 6)
    state.cost["tokens"]["input"] += usage.input_tokens
    state.cost["tokens"]["cached_input"] += usage.cached_input_tokens
    state.cost["tokens"]["output"] += usage.output_tokens
    return cost


def call_tool(
    client: Any,
    *,
    model: str,
    system: str,
    image_b64: str,
    image_media_type: str,
    tool_schema: dict,
    tool_name: str,
    user_text: str | None = None,
    max_tokens: int = 2048,
    max_retries: int = config.DISCOVER_MAX_RETRIES,
) -> tuple[dict, Usage]:
    """Call `model` with a single image, forcing use of `tool_name`.

    Retries with exponential backoff on transient API errors. Raises
    ToolCallError if all retries are exhausted, or if the response comes
    back without the expected tool_use block (fail loud on schema mismatch,
    never silently continue).
    """
    content: list[dict] = [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": image_media_type, "data": image_b64},
        }
    ]
    if user_text:
        content.append({"type": "text", "text": user_text})

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                tools=[tool_schema],
                tool_choice={"type": "tool", "name": tool_name},
                messages=[{"role": "user", "content": content}],
            )
        except Exception as exc:  # noqa: BLE001 - anthropic errors, retried generically
            last_error = exc
            if attempt < max_retries - 1:
                time.sleep(2**attempt)
                continue
            raise ToolCallError(f"{tool_name} call failed after {max_retries} attempts: {exc}") from exc

        tool_use = next((block for block in response.content if block.type == "tool_use"), None)
        if tool_use is None or tool_use.name != tool_name:
            raise ToolCallError(
                f"{tool_name} call returned no matching tool_use block (stop_reason={response.stop_reason!r})"
            )
        return tool_use.input, Usage.from_response(response)

    assert last_error is not None
    raise ToolCallError(f"{tool_name} call failed after {max_retries} attempts: {last_error}")
