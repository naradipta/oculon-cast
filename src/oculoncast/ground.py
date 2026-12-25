"""Stage 5: what the user did in every window, and to which element."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

from PIL import Image

from . import config
from .geometry import PreparedFrame, image_block, prepare_frame
from .llm import Claude, ResponseError, nullable, object_schema, text_block
from .locators import guess_locator, lookalikes
from .registry import ROLES, UNKNOWN, Element, Registry, listing

ACTIONS = ("tap", "double_tap", "hover", "type", "press_enter", "select", "scroll", "none")
ON_ELEMENT = ("tap", "double_tap", "hover", "type", "select")  # actions that need a target
WITH_TEXT = ("type", "select")
EMPTY_STEP = {
    "window": None,
    "at": None,
    "frame_after": None,
    "action": "none",
    "element_id": None,
    "locator": None,  # overrides the registry for this step
    "typed_text": None,
    "point": None,  # pixels of the recording
    "confidence": 0.0,
    "alternatives": [],
    "escalated": False,
    "needs_review": True,
    "reasoning": "",
}

SYSTEM = f"""\
You read one user action from a screen recording of an app. You get the frame before the
action and the settled frame after it, both {config.CANVAS_WIDTH}x{config.CANVAS_HEIGHT} pixels. Black bars at the edges are padding.

- action: tap, double_tap, hover (a menu or tooltip opened under the pointer), type,
  press_enter (a form was sent from the keyboard), select (an option of a dropdown was
  chosen), scroll, or none. Answer none if the user did nothing: an animation, a page
  that finished loading, a message that disappeared, or the late result of the previous
  action.
- element_id: the exact id from the list below of the element that was acted on, or null
  if it is not listed. Never invent an id. Judge by what the action caused: a new page or
  dialog comes from a button or link, a focus ring from a tap on that field.
- alternatives: up to 2 other ids it could have been, most likely first.
- role, visible_text: the kind of that element and the exact text on it. For a field, its
  label or placeholder. Null if it has no text.
- x, y: where the element is in the frame before the action, in pixels.
- typed_text: for type, the complete content of the field afterwards, not only what was
  added. For select, the chosen option. Otherwise null.
- masked: true if the field hides its content, as password fields do. Then typed_text is null.
- confidence: from 0 to 1, how likely it is that both action and element_id are right.
- reasoning: one short sentence with the visible evidence, for the person who checks it.

Elements:
"""

SCHEMA = object_schema(
    action={"type": "string", "enum": list(ACTIONS)},
    element_id=nullable("string", "Id from the list"),
    alternatives={"type": "array", "items": {"type": "string"}},
    role={"type": "string", "enum": list(ROLES)},
    visible_text=nullable("string", "Exact text on the element"),
    x={"type": "integer"},
    y={"type": "integer"},
    typed_text=nullable("string", "Content of the field, or the chosen option"),
    masked={"type": "boolean"},
    confidence={"type": "number"},
    reasoning={"type": "string"},
)


def ground(run_dir: Path, recording: dict, states: list[dict], registry: Registry, claude: Claude) -> list[dict]:
    """One step per window. `states[k]` is what window k acts on, `states[k + 1]` what it led to."""
    steps: list[dict] = []
    for window, before, after in zip(recording["windows"], states, states[1:]):
        start, end = window["frame_range"]
        step = {
            **EMPTY_STEP,
            "step": len(steps) + 1,
            "window": window["index"],
            "at": round(start / recording["fps"], 1),
            "screen": before["screen"],
            "overlay": before["overlay"],
            "frame_before": window["frame_before"],
            "frame_after": window["frame_after"],
        }
        stayed = before["screen"] != UNKNOWN and all(before[key] == after[key] for key in ("screen", "overlay"))
        if window["type"] == "continuous" and stayed:  # a drawer that slides in moves too, but opens an overlay
            step |= {"action": "scroll", "confidence": 1.0, "needs_review": False,
                     "reasoning": f"The page moved {window['direction']}."}  # fmt: skip
        else:
            previous = "This is the first action."
            if steps:
                gap = (start - recording["windows"][window["index"] - 1]["frame_range"][1]) / recording["fps"]
                previous = f"Previous action, {gap:.1f} s earlier: {steps[-1]['action']} {steps[-1]['element_id'] or ''}"
            try:
                step |= _ask(run_dir, window, before, after, previous, registry, claude)
            except ResponseError as exc:
                step["reasoning"] = f"Not analyzed: {exc}"
        steps.append(step)
    return steps


def _ask(
    run_dir: Path, window: dict, before: dict, after: dict, previous: str, registry: Registry, claude: Claude
) -> dict:
    frame = prepare_frame(run_dir / window["frame_before"])
    x0, y0, x1, y1 = _on_canvas(frame, window["diff_region"])
    content = [
        text_block("Before:"),
        frame.block,
        text_block("After:"),
        prepare_frame(run_dir / window["frame_after"]).block,
        text_block(
            f"Screen before: {_name(before)}. Screen after: {_name(after)}.\n"
            f"Everything that changed lies in x {x0}-{x1}, y {y0}-{y1}.\n{previous}\nWhat did the user do?"
        ),
    ]
    elements = registry.on_screen(before["screen"]) or list(registry.elements.values())

    def parse(output: dict) -> dict:
        known = [output["element_id"], *output["alternatives"]]
        if unknown := [i for i in known if i is not None and i not in registry.elements]:
            raise ValueError(f"unknown element {', '.join(unknown)}")
        if output["action"] in WITH_TEXT and not output["masked"] and output["typed_text"] is None:
            raise ValueError(f"{output['action']} without its text")
        return output

    def ask(route: config.ModelRoute, extra: list[dict]) -> dict:
        return claude.ask(
            stage="ground", route=route, system=SYSTEM + listing(elements), content=content + extra, schema=SCHEMA,
            parse=parse,
        )  # fmt: skip

    answer, escalated = ask(config.GROUND, []), False
    if _is_doubtful(answer, before, registry):
        candidates = list(dict.fromkeys(i for i in (answer["element_id"], *answer["alternatives"]) if i))
        crops = _close_ups(registry, candidates[: config.MAX_ESCALATION_CANDIDATES])
        if crops:
            with suppress(ResponseError):  # then the first answer stands, still marked as doubtful
                answer, escalated = ask(config.ESCALATE, crops), True

    text = answer["typed_text"] if answer["action"] in WITH_TEXT else None
    if answer["action"] == "type" and answer["masked"]:
        text = f"{{{{{_parameter(answer['element_id'])}}}}}"
    unlisted = None
    if answer["element_id"] is None and answer["action"] in ON_ELEMENT:  # it was not there when the screen was listed
        seen = Element("", before["screen"], role=answer["role"], visible_text=answer["visible_text"])
        unlisted = guess_locator(seen, registry.on_screen(before["screen"]))
    return {
        "action": answer["action"],
        "element_id": answer["element_id"],
        "locator": unlisted,
        "typed_text": text,
        "point": None if answer["action"] == "none" else list(frame.geometry.to_native(answer["x"], answer["y"])),
        "confidence": round(min(max(answer["confidence"], 0.0), 1.0), 2),
        "alternatives": answer["alternatives"],
        "escalated": escalated,
        "needs_review": _is_doubtful(answer, before, registry, escalated),
        "reasoning": answer["reasoning"],
    }


def _is_doubtful(answer: dict, before: dict, registry: Registry, escalated: bool = False) -> bool:
    """Low confidence, no element, or a point away from where that element is known to be.

    The position check does not depend on the model's own opinion of its answer. After a second
    look it only counts among lookalikes: a growing list moves what is below it.
    """
    if answer["confidence"] < config.CONFIDENCE_ESCALATE:
        return True
    if answer["action"] not in ON_ELEMENT:
        return False
    element = registry.elements.get(answer["element_id"])
    if element is None:
        return True
    if before["scrolled"] or _is_inside(element, answer["x"], answer["y"]):
        return False
    return not escalated or len(lookalikes(element, registry.on_screen(element.screen))) > 1


def _is_inside(element: Element, x: int, y: int) -> bool:
    if element.expected_region is None:
        return True
    x0, y0, x1, y1 = element.expected_region
    px, py, margin = x / config.CANVAS_WIDTH, y / config.CANVAS_HEIGHT, config.REGION_TOLERANCE
    return x0 - margin <= px <= x1 + margin and y0 - margin <= py <= y1 + margin


def _close_ups(registry: Registry, element_ids: list[str]) -> list[dict]:
    blocks: list[dict] = []
    for element_id in element_ids:
        path = registry.root / (registry.elements[element_id].reference_image or "")
        if path.is_file():
            with Image.open(path) as crop:
                blocks += [text_block(f"Close-up of {element_id}:"), image_block(crop.convert("RGB"))]
    return blocks


def _on_canvas(frame: PreparedFrame, region: list[float]) -> tuple[int, int, int, int]:
    width, height = frame.geometry.native_width, frame.geometry.native_height
    x0, y0 = frame.geometry.to_canvas(region[0] * width, region[1] * height)
    x1, y1 = frame.geometry.to_canvas(region[2] * width, region[3] * height)
    return round(x0), round(y0), round(x1), round(y1)


def _name(state: dict) -> str:
    return f"{state['screen']} with {state['overlay']} open" if state["overlay"] else state["screen"]


def _parameter(element_id: str | None) -> str:
    """txt_password -> PASSWORD"""
    name = element_id or "hidden_text"
    return (name.partition("_")[2] or name).upper()
