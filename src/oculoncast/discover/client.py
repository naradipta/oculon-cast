from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anthropic import Anthropic

from .. import llm

TOOL_NAME = "enumerate_ui_elements"

TOOL_SCHEMA: dict = {
    "name": TOOL_NAME,
    "description": (
        "Enumerate the interactive UI elements visible in this screenshot "
        "(buttons, inputs, links, toggles, icons, badges -- anything a user "
        "could tap, type into, or that carries state a test might assert on)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "screen": {
                "type": "string",
                "description": "Short snake_case label for this screen, e.g. 'cart', 'checkout', 'home'.",
            },
            "elements": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "element_id": {
                            "type": "string",
                            "description": "Proposed snake_case id, e.g. 'btn_checkout'.",
                        },
                        "role": {
                            "type": "string",
                            "description": "e.g. button, text_input, link, toggle, badge, icon.",
                        },
                        "visible_text": {
                            "type": "string",
                            "description": "Visible label text, or empty string if none.",
                        },
                        "bbox": {
                            "type": "array",
                            "items": {"type": "number"},
                            "minItems": 4,
                            "maxItems": 4,
                            "description": "[x0, y0, x1, y1] normalized 0-1 against image width/height.",
                        },
                        "dynamic_content_guess": {
                            "type": "boolean",
                            "description": "True if the element's content likely varies per user/session (avatar, badge count, price).",
                        },
                    },
                    "required": ["element_id", "role", "bbox", "dynamic_content_guess"],
                },
            },
        },
        "required": ["screen", "elements"],
    },
}

SYSTEM_PROMPT = (
    "You are cataloguing UI elements from a single screenshot for a UI test "
    "automation tool. Identify every interactive element and report it via "
    "the enumerate_ui_elements tool. Only report what is visible in this image."
)


@dataclass
class WidgetCandidate:
    element_id: str
    role: str
    visible_text: str
    bbox: tuple[float, float, float, float]
    dynamic_content_guess: bool
    screen: str
    source_frame: Path


@dataclass
class ScreenDiscovery:
    screen: str
    candidates: list[WidgetCandidate]
    usage: llm.Usage


def discover_widgets(anthropic_client: Any, model: str, frame_path: Path) -> ScreenDiscovery:
    image_b64 = base64.standard_b64encode(frame_path.read_bytes()).decode("ascii")

    result, usage = llm.call_tool(
        anthropic_client,
        model=model,
        system=SYSTEM_PROMPT,
        image_b64=image_b64,
        image_media_type="image/png",
        tool_schema=TOOL_SCHEMA,
        tool_name=TOOL_NAME,
    )

    screen = result["screen"]
    candidates = [
        WidgetCandidate(
            element_id=element["element_id"],
            role=element["role"],
            visible_text=element.get("visible_text", ""),
            bbox=tuple(element["bbox"]),  # type: ignore[arg-type]
            dynamic_content_guess=element["dynamic_content_guess"],
            screen=screen,
            source_frame=frame_path,
        )
        for element in result["elements"]
    ]
    return ScreenDiscovery(screen=screen, candidates=candidates, usage=usage)


def build_client() -> Anthropic:
    """Reads ANTHROPIC_API_KEY from the environment (Anthropic SDK default).
    A missing/invalid key isn't validated until the first API call, which
    llm.call_tool surfaces as a ToolCallError."""
    return Anthropic()


__all__ = ["discover_widgets", "build_client", "WidgetCandidate", "ScreenDiscovery", "TOOL_SCHEMA", "TOOL_NAME"]
