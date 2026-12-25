"""Gate B: a person checks the steps. Edit gate_b/actions.json by hand or through the page."""

from __future__ import annotations

from pathlib import Path

from . import config
from .ground import ACTIONS, EMPTY_STEP, ON_ELEMENT, WITH_TEXT
from .locators import clean_locator
from .pages import write_page
from .registry import Registry
from .runstate import OcastError, archive, read_json, write_json

PAGE = "gate_b/actions.html"
ACTIONS_FILE = "gate_b/actions.json"


def write_gate_b(run_dir: Path, steps: list[dict], registry: Registry) -> None:
    archive(run_dir / ACTIONS_FILE)
    write_json(run_dir / ACTIONS_FILE, steps)
    data = {
        "run_id": run_dir.name,
        "actions": ACTIONS,
        "elements": sorted(registry.elements),
        "collapse_from": config.CONFIDENCE_AUTO_COLLAPSE,
        "steps": steps,
    }
    write_page(run_dir / PAGE, "gate_b.html", data)


def read_review(run_dir: Path, registry: Registry, proposed: list[dict], final: dict) -> list[dict]:
    """The reviewed steps, renumbered. Reports everything that is wrong at once.

    An inserted step needs only its action and target. It happens where the step after it
    starts, or on the `final` state of the app.
    """
    path, steps, problems = run_dir / ACTIONS_FILE, [], []
    guesses = {step["window"]: step for step in proposed}
    end = {**final, "frame_before": final["frame"]}
    try:
        rows = read_json(path)
        if not isinstance(rows, list) or not rows:
            raise ValueError("no steps")
        for i, row in enumerate(rows):
            if "action" not in row:
                raise ValueError(f"step {i + 1} has no action")
            place = next(r for r in [*rows[i:], end] if "frame_before" in r)
            place = {key: place[key] for key in ("screen", "overlay", "frame_before")}
            step = {**EMPTY_STEP, **place, **row, "step": i + 1}
            guess = guesses.get(step["window"], step)
            if step["element_id"] != guess["element_id"]:  # what was guessed belongs to another element
                step["point"] = None if guess["element_id"] else step["point"]
                step["locator"] = None if step["locator"] == guess["locator"] else step["locator"]
            problems += [f"step {i + 1}: {problem}" for problem in _problems(step, registry)]
            steps.append(step)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise OcastError(f"{path} is not a list of steps ({type(exc).__name__}: {exc})") from exc
    if problems:
        raise OcastError(f"{path} needs fixing:\n" + "\n".join(f"  - {problem}" for problem in problems))
    return steps


def _problems(step: dict, registry: Registry) -> list[str]:
    problems = []
    if step["action"] not in ACTIONS:
        return [f"unknown action {step['action']!r}, use one of {', '.join(ACTIONS)}"]
    if step["element_id"] and step["element_id"] not in registry.elements:
        problems.append(f"{step['element_id']!r} is not in the registry")
    try:
        step["locator"] = clean_locator(step["locator"])
    except ValueError as exc:
        problems.append(str(exc))
    if step["action"] in ON_ELEMENT and not (step["element_id"] or step["locator"] or step["point"]):
        problems.append(f"{step['action']} needs an element_id or a locator")
    if step["action"] == "select" and not (step["element_id"] or step["locator"]):
        problems.append("select does not work with a position only")
    if step["action"] in WITH_TEXT and step["typed_text"] is None:
        problems.append(f"{step['action']} needs typed_text")
    if not isinstance(step["typed_text"], str | None):
        problems.append('typed_text must be text, in "quotes"')
    return problems
