"""The only module that talks to the Claude API.

Every call asks for structured output, so there is one code path for all
models and no prose to parse. Failures come in two kinds:

- ResponseError: this one answer is unusable. The caller flags the item and moves on.
- ServiceError: the API itself is unavailable or misconfigured. The stage stops
  and can be resumed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

import anthropic

from . import config
from .runstate import RunState

T = TypeVar("T")


class ResponseError(RuntimeError):
    pass


class ServiceError(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    input_tokens: int  # uncached only; the API reports cached tokens separately
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int

    @classmethod
    def from_response(cls, response: Any) -> Usage:
        usage = response.usage
        return cls(
            input_tokens=usage.input_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
        )


def cost_usd(model: str, usage: Usage) -> float:
    price = config.MODEL_PRICING[model]
    return (
        usage.input_tokens * price.input
        + usage.cache_read_tokens * price.cache_read
        + usage.cache_write_tokens * price.cache_write
        + usage.output_tokens * price.output
    ) / 1_000_000


class Claude:
    """Structured questions to Claude, with every attempt billed to the run."""

    ATTEMPTS = 2

    def __init__(self, client: Any, state: RunState):
        self._client = client
        self._state = state

    def ask(
        self,
        *,
        stage: str,
        route: config.ModelRoute,
        system: str,
        content: list[dict],
        schema: dict,
        parse: Callable[[dict], T],
    ) -> T:
        """Send one request and return `parse(output)`.

        `parse` turns the raw output into a domain object and raises
        ValueError, KeyError or TypeError if it makes no sense.
        """
        problem = ""
        for _ in range(self.ATTEMPTS):
            response = self._send(route, system, content, schema)
            self._bill(stage, route.model, response)

            if response.stop_reason == "refusal":
                raise ResponseError("Claude declined this request (stop_reason: refusal)")
            if response.stop_reason != "end_turn":
                problem = f"unfinished output (stop_reason: {response.stop_reason})"
                continue
            try:
                text = [block.text for block in response.content if block.type == "text"][-1]
                return parse(json.loads(text))
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                problem = f"unusable output ({type(exc).__name__}: {exc})"
        raise ResponseError(f"{problem}, after {self.ATTEMPTS} attempts")

    def _send(self, route: config.ModelRoute, system: str, content: list[dict], schema: dict) -> Any:
        request: dict[str, Any] = {
            "model": route.model,
            "max_tokens": route.max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": route.effort, "format": {"type": "json_schema", "schema": schema}},
        }
        try:
            if route.model in config.REFUSAL_FALLBACK_MODELS:
                return self._client.beta.messages.create(
                    **request, betas=[config.REFUSAL_FALLBACK_BETA], fallbacks="default"
                )
            return self._client.messages.create(**request)
        except anthropic.APIError as exc:
            raise ServiceError(f"Claude API error: {exc}") from exc
        except TypeError as exc:
            if "authentication" not in str(exc):
                raise
            raise ServiceError(
                "no Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY"
            ) from exc

    def _bill(self, stage: str, requested_model: str, response: Any) -> None:
        served = response.model if response.model in config.MODEL_PRICING else requested_model
        usage = Usage.from_response(response)
        self._state.add_cost(
            stage,
            cost_usd(served, usage),
            input_tokens=usage.input_tokens + usage.cache_write_tokens,
            cached_input_tokens=usage.cache_read_tokens,
            output_tokens=usage.output_tokens,
        )


def connect() -> Any:
    """SDK client. Reads credentials from the environment or an `ant auth login` profile."""
    return anthropic.Anthropic(max_retries=config.API_MAX_RETRIES)


def text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def nullable(kind: str, description: str) -> dict:
    return {"type": [kind, "null"], "description": description}


def object_schema(**properties: dict) -> dict:
    """An object schema in the shape structured outputs require: closed, all keys required."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
