"""The app's screens and widgets. Kept across runs, so a person names them once per app."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from .locators import clean_locator
from .runstate import OcastError, read_json, write_json

ROLES = (
    "button", "link", "textbox", "checkbox", "radio", "switch", "combobox", "tab",
    "menuitem", "slider", "image", "heading", "text", "badge", "other",
)  # fmt: skip

UNKNOWN = "UNKNOWN"  # the screen of a frame that Claude could not place


@dataclass
class Element:
    element_id: str
    screen: str
    overlay: str | None = None
    role: str = "other"
    visible_text: str | None = None
    description: str = ""
    dynamic_content: bool = False
    expected_region: list[float] | None = None  # None when it was only seen after scrolling
    reference_image: str | None = None  # relative to the registry folder
    locator: str | None = None  # Playwright, without "page."


@dataclass
class Screen:
    screen: str
    description: str = ""
    url: str | None = None
    overlays: list[str] = field(default_factory=list)


class Registry:
    def __init__(self, root: Path):
        self.root = root
        self.screens: dict[str, Screen] = {}
        self.elements: dict[str, Element] = {}

    @classmethod
    def load(cls, root: Path) -> Registry:
        registry, path = cls(root), root / "registry.json"
        if path.exists():
            try:
                data = read_json(path)
                registry.screens = {row["screen"]: Screen(**row) for row in data["screens"]}
                registry.elements = {
                    row["element_id"]: Element(**{**row, "locator": clean_locator(row["locator"])})
                    for row in data["elements"]
                }
            except (ValueError, KeyError, TypeError) as exc:  # people edit this file
                raise OcastError(f"{path} is not a valid registry ({type(exc).__name__}: {exc})") from exc
        return registry

    def save(self) -> None:
        write_json(
            self.root / "registry.json",
            {
                "screens": [asdict(screen) for screen in self.screens.values()],
                "elements": [asdict(element) for element in self.elements.values()],
            },
        )

    def on_screen(self, screen: str | None) -> list[Element]:
        """The screen's elements, those in its overlays included, in the order they were found."""
        return [element for element in self.elements.values() if element.screen == screen]


def listing(elements: list[Element]) -> str:
    """The elements as prompt text."""
    return "\n".join(
        f"- {e.element_id} ({e.role}, {e.screen}{f' in {e.overlay}' if e.overlay else ''})"
        f"{f' {e.visible_text!r}' if e.visible_text else ''}: {e.description}"
        for e in elements
    )
