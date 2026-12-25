"""Stage 3: which screen every still frame shows, and what is on the screens nobody named yet.

A cheap model recognizes known screens. Only what it does not recognize goes
to the stronger model, which lists the widgets for a person to name.
"""

from __future__ import annotations

import copy
import re
from dataclasses import asdict
from itertools import count
from pathlib import Path

from . import config
from .geometry import Region, crop_region, prepare_frame
from .llm import Claude, ResponseError, nullable, object_schema, text_block
from .registry import ROLES, UNKNOWN, Element, Registry, Screen
from .segment import settled_frames

CLASSIFY_SYSTEM = """\
You recognize which screen of an app a screenshot shows.

Known screens:
{screens}

- screen: the exact name of the known screen, or UNKNOWN if none of them fits. A scrolled
  page, a filled-in form or a loading spinner is still the same screen.
- overlay: something on top of the screen, such as a dialog, an open menu or a toast
  (a short message in a small box, often at an edge or corner, that was not there before).
  Answer "none", the exact name of a listed overlay of that screen, or NEW if the
  overlay is not listed.
- confidence: from 0 to 1, how likely it is that both answers are right.

Black bars at the edges are padding, not part of the app."""

CLASSIFY_SCHEMA = object_schema(
    screen={"type": "string"}, overlay={"type": "string"}, confidence={"type": "number"}
)

DISCOVER_SYSTEM = f"""\
You list the widgets on one screenshot of an app. A person checks the names once, and a
test generator uses them from then on.

The image is {config.CANVAS_WIDTH}x{config.CANVAS_HEIGHT} pixels. Black bars at the edges are padding.

- screen: a short snake_case name for the screen under any overlay. Use the exact name of
  a known screen if it is one of them.
- screen_description: one sentence that tells this screen apart from others.
- url: the address if an address bar is visible, otherwise null.
- overlay: a short snake_case name if a dialog, open menu or toast is on top of the
  screen (for example modal_confirm_order), otherwise null.
- widgets: everything a user can operate, and text a test would check, such as totals,
  status messages, badges and the heading that identifies the screen. No decoration and
  no containers. If an overlay is open, list only the widgets inside it. Leave out what is
  listed already on the screen you see, even if its text has changed.

For each widget, from top to bottom:
- element_id: snake_case with a prefix for its kind: btn_, lnk_, txt_ for input fields,
  chk_, tab_, img_, lbl_ for text. Name repeated widgets after their item
  (btn_add_papua, not btn_add_3).
- role: heading is only for the title of a page or dialog. The name or logo of the app is an
  image, even if it is written in letters.
- visible_text: the exact text on it. For a field, its label or placeholder, never what
  was typed into it. Null if none.
- description: one sentence on what it looks like, where it is and what is next to it. If
  its content changes between users or visits, describe what stays the same.
- dynamic_content: true if its text or picture changes between users or visits.
- box: its edges in pixels, tight around the widget."""

_PIXEL = {"type": "integer"}
DISCOVER_SCHEMA = object_schema(
    screen={"type": "string"},
    screen_description={"type": "string"},
    url=nullable("string", "Address shown in the browser"),
    overlay=nullable("string", "Name of the open overlay"),
    widgets={
        "type": "array",
        "items": object_schema(
            element_id={"type": "string"},
            role={"type": "string", "enum": list(ROLES)},
            visible_text=nullable("string", "Exact text on the widget"),
            description={"type": "string"},
            dynamic_content={"type": "boolean"},
            box=object_schema(x0=_PIXEL, y0=_PIXEL, x1=_PIXEL, y1=_PIXEL),
        ),
    },
)


def discover(run_dir: Path, windows: list[dict], registry: Registry, claude: Claude) -> dict:
    """The state of every still frame, plus drafts of the screens and widgets that are new."""
    survey = _Survey(run_dir, registry, claude)
    for index, frame in enumerate(settled_frames(windows)):
        survey.look(frame, after_scroll=index > 0 and windows[index - 1]["type"] == "continuous")
    return {"states": survey.states, "screens": survey.screens, "widgets": survey.widgets}


class _Survey:
    """Walks the still frames in order and remembers what it has found so far."""

    def __init__(self, run_dir: Path, registry: Registry, claude: Claude):
        self._run_dir = run_dir
        self._claude = claude
        self._known = copy.deepcopy(registry.screens)
        self._new: dict[str, str] = {}  # screens found in this recording, and the frame that shows them
        self._ids = set(registry.elements)
        self._half_loaded: str | None = None  # a screen just listed whose fields had no labels yet
        self.states: list[dict] = []
        self.widgets: list[dict] = []

    @property
    def screens(self) -> list[dict]:
        return [{"key": name, "frame": frame, **asdict(self._known[name])} for name, frame in self._new.items()]

    def look(self, frame: str, *, after_scroll: bool) -> None:
        image = prepare_frame(self._run_dir / frame).block
        error, stale, self._half_loaded = None, self._half_loaded, None
        try:
            screen, overlay = self._recognize(image)
            if screen == UNKNOWN or (overlay and overlay not in self._known[screen].overlays):
                screen, overlay = self._explore(frame, image, after_scroll, stale=stale)
            elif not overlay and (screen == stale or (after_scroll and screen in self._new)):
                try:
                    self._explore(frame, image, after_scroll, screen, stale)
                except ResponseError as exc:  # some widgets are missing, but the screen is certain
                    error = str(exc)
        except ResponseError as exc:
            screen, overlay, error = UNKNOWN, None, str(exc)
        last = self.states[-1] if self.states else {}
        scrolled = after_scroll or bool(last.get("scrolled") and last["screen"] == screen)
        self.states.append({"frame": frame, "screen": screen, "overlay": overlay, "scrolled": scrolled, "error": error})

    def _recognize(self, image: dict) -> tuple[str, str | None]:
        if not self._known:
            return UNKNOWN, None
        try:
            answer = self._claude.ask(
                stage="classify",
                route=config.CLASSIFY,
                system=CLASSIFY_SYSTEM.format(screens=self._screen_list()),
                content=[image, text_block("Which screen is this?")],
                schema=CLASSIFY_SCHEMA,
                parse=dict,
            )
        except ResponseError:
            return UNKNOWN, None  # the stronger model gets a try
        if answer["screen"] not in self._known or answer["confidence"] < config.CONFIDENCE_CLASSIFY:
            return UNKNOWN, None
        return answer["screen"], None if answer["overlay"] == "none" else answer["overlay"]

    def _explore(
        self, frame: str, image: dict, after_scroll: bool, screen: str | None = None, stale: str | None = None
    ) -> tuple[str, str | None]:
        """List the widgets of a frame. `screen` is set when the screen is already certain.

        `stale` is the screen that was still loading when it was listed. If this is it, it is listed anew.
        """
        question = f"Known screens:\n{self._screen_list() or '(none yet)'}\n"
        for name in self._new:
            if name != stale:
                listed = ", ".join(w["element_id"] for w in self.widgets if w["screen"] == name)
                question += f"\nListed already on {name}: {listed or 'nothing'}"
        question += f"\n\nList the widgets on this screenshot.{f' This is {screen}.' if screen else ''}"
        answer = self._claude.ask(
            stage="discover",
            route=config.DISCOVER,
            system=DISCOVER_SYSTEM,
            content=[image, text_block(question)],
            schema=DISCOVER_SCHEMA,
            parse=dict,
        )
        certain, screen = screen, screen or _snake(answer["screen"])
        overlay = _snake(answer["overlay"]) if answer["overlay"] and not certain else None
        again = screen == stale and not overlay
        if again:
            self._forget(screen)
        known = self._known.get(screen)
        if known and not certain and not overlay:  # it looks different by now, so describe both
            known.description += f" Or: {answer['screen_description']}"
        if known and (overlay in known.overlays or (overlay is None and screen not in self._new)):
            return screen, overlay  # known after all, so its widgets have names already

        if known is None:
            known = self._known[screen] = Screen(screen, answer["screen_description"], answer["url"])
            self._new[screen] = frame
            unlabeled = any(w["role"] == "textbox" and not w["visible_text"] for w in answer["widgets"])
            if unlabeled and not again and not overlay:
                self._half_loaded = screen
        if overlay:
            known.overlays.append(overlay)
        for widget in answer["widgets"]:
            self._add(frame, screen, overlay, widget, after_scroll)
        return screen, overlay

    def _forget(self, screen: str) -> None:
        del self._known[screen], self._new[screen]
        self._ids -= {w["element_id"] for w in self.widgets if w["screen"] == screen}
        self.widgets = [w for w in self.widgets if w["screen"] != screen]

    def _add(self, frame: str, screen: str, overlay: str | None, widget: dict, after_scroll: bool) -> None:
        proposed = _snake(widget["element_id"])
        same = (proposed, screen, overlay)
        if any((w["proposed_id"], w["screen"], w["overlay"]) == same and w["frame"] != frame for w in self.widgets):
            return  # seen again, such as a sticky header after scrolling

        element_id = proposed if proposed not in self._ids else next(
            name for n in count(1) if (name := f"{screen}_{proposed}{f'_{n}' if n > 1 else ''}") not in self._ids
        )  # fmt: skip
        self._ids.add(element_id)
        region = _region(widget["box"])
        crop = f"gate_a/crops/{element_id}.png"
        crop_region(self._run_dir / frame, region, self._run_dir / crop)
        element = Element(
            element_id=element_id,
            screen=screen,
            overlay=overlay,
            role=widget["role"],
            visible_text=widget["visible_text"],
            description=widget["description"],
            dynamic_content=widget["dynamic_content"],
            expected_region=None if after_scroll else [round(value, 4) for value in region],
        )
        self.widgets.append({"proposed_id": proposed, "frame": frame, "crop": crop, **asdict(element)})

    def _screen_list(self) -> str:
        return "\n".join(
            f"- {s.screen}: {s.description} Overlays: {', '.join(s.overlays) or 'none listed'}."
            for s in self._known.values()
        )


def _snake(text: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return name if name[:1].isalpha() else f"w_{name}"


def _region(box: dict) -> Region:
    """Normalized, ordered, inside the canvas and never empty."""

    def edges(a: int, b: int, size: int) -> tuple[float, float]:
        low, high = sorted(min(max(value, 0), size) for value in (a, b))
        low = min(low, size - 1)
        return low / size, max(high, low + 1) / size

    x0, x1 = edges(box["x0"], box["x1"], config.CANVAS_WIDTH)
    y0, y1 = edges(box["y0"], box["y1"], config.CANVAS_HEIGHT)
    return x0, y0, x1, y1
