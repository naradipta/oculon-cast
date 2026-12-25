from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pytest
from PIL import Image

from oculoncast.llm import Claude
from oculoncast.runstate import RunState


def reply(output: Any = None, **changes: Any) -> dict:
    """The closing message of `claude -p`, as far as ocast reads it."""
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 900, "cache_read_input_tokens": 98, "output_tokens": 100}
    result = {"type": "result", "subtype": "success", "is_error": False, "stop_reason": "tool_use", "usage": usage}
    return {**result, **({} if output is None else {"structured_output": output}), **changes}


NO_ANSWER = reply(subtype="error_max_structured_output_retries", is_error=True)


class FakeClaude:
    """Stands in for the installed Claude Code.

    `script` is a list of answers (or exceptions) used in order, or a function
    that receives the question and returns one.
    """

    def __init__(self, script: list[Any] | Callable[[dict], Any]):
        self._script = script
        self.questions: list[dict] = []

    def __call__(self, question: dict) -> dict:
        self.questions.append(question)
        item = self._script(question) if callable(self._script) else self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if item.get("type") == "result" else reply(item)


@pytest.fixture
def state() -> RunState:
    return RunState(run_id="r1", app="demo", input_video="input/x.mp4")


@pytest.fixture
def make_claude(state: RunState, tmp_path: Path):
    def build(script: list[Any] | Callable[[dict], Any]) -> tuple[Claude, FakeClaude]:
        fake = FakeClaude(script)
        return Claude(state, tmp_path / "cache", fake), fake

    return build


@pytest.fixture
def make_frame(tmp_path: Path):
    def build(name: str = "frame.png", size: tuple[int, int] = (1280, 800), color: Any = (240, 240, 240)) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, color).save(path)
        return path

    return build
