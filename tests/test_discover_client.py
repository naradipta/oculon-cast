from __future__ import annotations

from pathlib import Path

from PIL import Image

from oculoncast import config
from oculoncast.discover.client import TOOL_NAME, discover_widgets


class _FakeUsage:
    def __init__(self):
        self.input_tokens = 1200
        self.output_tokens = 80
        self.cache_read_input_tokens = 0


class _FakeContentBlock:
    def __init__(self, input_payload):
        self.type = "tool_use"
        self.name = TOOL_NAME
        self.input = input_payload


class _FakeResponse:
    def __init__(self, input_payload):
        self.content = [_FakeContentBlock(input_payload)]
        self.stop_reason = "tool_use"
        self.usage = _FakeUsage()


class _FakeMessages:
    def __init__(self, payload):
        self._payload = payload
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeResponse(self._payload)


class _FakeClient:
    def __init__(self, payload):
        self.messages = _FakeMessages(payload)


def test_discover_widgets_parses_response_into_candidates(tmp_path: Path):
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (100, 100), color=(1, 2, 3)).save(frame_path)

    payload = {
        "screen": "cart",
        "elements": [
            {
                "element_id": "btn_checkout",
                "role": "button",
                "visible_text": "Checkout",
                "bbox": [0.62, 0.88, 0.98, 0.97],
                "dynamic_content_guess": False,
            }
        ],
    }
    client = _FakeClient(payload)

    result = discover_widgets(client, config.MODEL_DISCOVER, frame_path)

    assert result.screen == "cart"
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.element_id == "btn_checkout"
    assert candidate.role == "button"
    assert candidate.bbox == (0.62, 0.88, 0.98, 0.97)
    assert candidate.screen == "cart"
    assert candidate.source_frame == frame_path
    assert result.usage.input_tokens == 1200


def test_discover_widgets_forces_tool_choice(tmp_path: Path):
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (10, 10)).save(frame_path)
    client = _FakeClient({"screen": "home", "elements": []})

    discover_widgets(client, config.MODEL_DISCOVER, frame_path)

    call = client.messages.calls[0]
    assert call["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
    assert call["model"] == config.MODEL_DISCOVER
