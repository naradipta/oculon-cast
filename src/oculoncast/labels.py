"""Gate A: a person names the new widgets. The page is one file that works offline."""

from __future__ import annotations

import base64
import io
import re
import shutil
from collections import Counter
from dataclasses import fields
from pathlib import Path

from PIL import Image

from .geometry import letterbox
from .locators import clean_locator
from .pages import write_page
from .registry import ROLES, Element, Registry, Screen
from .runstate import OcastError, archive, read_json

PAGE = "gate_a/widgets.html"
LABELS = "gate_a/widgets.labeled.json"
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def write_gate_a(run_dir: Path, draft: dict) -> None:
    archive(run_dir / LABELS)  # labels belong to the crops they were made for
    data = {
        "run_id": run_dir.name,
        "roles": ROLES,
        "screens": [{**s, "image": _data_uri(run_dir / s["frame"], (640, 400))} for s in draft["screens"]],
        "widgets": [{**w, "image": _data_uri(run_dir / w["crop"])} for w in draft["widgets"]],
    }
    write_page(run_dir / PAGE, "gate_a.html", data)


def import_labels(run_dir: Path, registry: Registry, draft: dict, *, accept_proposed: bool = False) -> list[dict]:
    """Add the named widgets to the registry and return the frame states with their final screen names."""
    path = run_dir / LABELS
    if path.exists():
        try:
            labels = read_json(path)
            labels["widgets"] = _with_lookalikes(labels["widgets"], draft["widgets"])
            names = {s["key"]: s["screen"].strip() for s in labels["screens"]}
            screens = [Screen(names[s["key"]], s["description"], s["url"]) for s in labels["screens"]]
            elements = [Element(**{f.name: w[f.name] for f in fields(Element)}) for w in labels["widgets"]]
            crops = [w["crop"] for w in labels["widgets"]]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise OcastError(f"{path} is not a labels file ({type(exc).__name__}: {exc})") from exc
    elif accept_proposed or not (draft["screens"] or draft["widgets"]):
        names = {}
        screens = [Screen(s["screen"], s["description"], s["url"]) for s in draft["screens"]]
        elements = [Element(**{f.name: w[f.name] for f in fields(Element)}) for w in draft["widgets"]]
        crops = [w["crop"] for w in draft["widgets"]]
    else:
        raise OcastError(f"no labels yet: save {path.name} from {run_dir / PAGE} into {path.parent}")

    problems = []
    for element in elements:
        element.element_id = element.element_id.strip()
        element.screen = names.get(element.screen, element.screen)
        element.reference_image = f"crops/{element.element_id}.png"
        try:
            element.locator = clean_locator(element.locator)
        except ValueError as exc:
            problems.append(f"{element.element_id}: {exc}")
        if element.element_id in registry.elements:
            problems.append(f"{element.element_id} already exists in the registry")
    used = Counter(element.element_id for element in elements)
    problems += [f"{name!r} is used {n} times" for name, n in used.items() if n > 1]
    all_names = [*used, *(screen.screen for screen in screens)]
    problems += [f"{name!r} must be letters, digits and '_'" for name in all_names if not _NAME.fullmatch(name)]
    if problems:
        raise OcastError("the labels need fixing:\n" + "\n".join(f"  - {problem}" for problem in problems))

    for element, crop in zip(elements, crops):
        (registry.root / "crops").mkdir(parents=True, exist_ok=True)
        shutil.copy2(run_dir / crop, registry.root / element.reference_image)
        registry.elements[element.element_id] = element
    for screen in screens:
        registry.screens.setdefault(screen.screen, screen)

    states = [{**state, "screen": names.get(state["screen"], state["screen"])} for state in draft["states"]]
    for state in states:
        known = registry.screens.get(state["screen"])
        if known and state["overlay"] and state["overlay"] not in known.overlays:
            known.overlays.append(state["overlay"])
    registry.save()
    return states


def _with_lookalikes(kept: list[dict], drafts: list[dict]) -> list[dict]:
    """The kept widgets, plus dropped ones that look the same as a kept one.

    Without a locator the test clicks "the second Add button", so it must know of the first.
    """

    def look(widget: dict) -> tuple:
        return widget["screen"], widget["role"], widget["visible_text"]

    by_crop = {widget["crop"]: widget for widget in kept}
    looks = {look(widget) for widget in drafts if widget["crop"] in by_crop}
    return [by_crop.get(widget["crop"], widget) for widget in drafts if widget["crop"] in by_crop or look(widget) in looks]


def _data_uri(path: Path, size: tuple[int, int] | None = None) -> str:
    with Image.open(path) as image:
        picture = letterbox(image)[0].resize(size) if size else image.convert("RGB")
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
