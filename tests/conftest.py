from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from PIL import Image

from oculoncast.llm import Claude
from oculoncast.runstate import RunState


def reply(payload: Any, *, stop_reason: str = "end_turn", model: str | None = None, **usage: int) -> SimpleNamespace:
    """A Messages API response carrying `payload` as structured output."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    counts = {
        "input_tokens": 1000,
        "output_tokens": 100,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        **usage,
    }
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        stop_details=None,
        model=model,
        usage=SimpleNamespace(**counts),
    )


class FakeAnthropic:
    """Stands in for the SDK client at the network boundary.

    `script` is a list of replies (or exceptions) used in order, or a function
    that receives the request and returns one.
    """

    def __init__(self, script: list[Any] | Callable[[dict], Any]):
        self._script = script
        self.requests: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request: Any) -> Any:
        self.requests.append(request)
        item = self._script(request) if callable(self._script) else self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        if not hasattr(item, "usage"):
            item = reply(item)
        item.model = item.model or request["model"]
        return item


@pytest.fixture
def state() -> RunState:
    return RunState(run_id="r1", app="demo", platform="web", input_video="input/x.mp4")


@pytest.fixture
def make_claude(state: RunState):
    def build(script: list[Any] | Callable[[dict], Any]) -> tuple[Claude, FakeAnthropic]:
        fake = FakeAnthropic(script)
        return Claude(fake, state), fake

    return build


@pytest.fixture
def make_frame(tmp_path: Path):
    def build(name: str = "frame.png", size: tuple[int, int] = (1280, 800), color: Any = (240, 240, 240)) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, color).save(path)
        return path

    return build
