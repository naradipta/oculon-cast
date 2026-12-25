"""How the test finds an element: a locator a person gave, or one guessed from the recording."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .registry import Element

_LOCATOR = re.compile(r"(getBy(TestId|Role|Label|Placeholder|Text|AltText|Title)|locator)\(.+\)")
_STRONG = re.compile(r"getBy(TestId|Role|Label)\(|locator\(\s*['\"`](\[data-test|#[\w-]+['\"`]\s*\))")
_LABELED = {"checkbox": "checkbox", "radio": "radio", "switch": "switch", "slider": "slider", "image": "img"}
_WITH_OWN_TEXT = ("button", "link", "tab", "menuitem", "heading")


def clean_locator(text: str | None) -> str | None:
    """Normalize a hand-typed locator. It ends up in generated code, so its shape is checked."""
    text = (text or "").strip().removeprefix("await ").removeprefix("page.").rstrip(";").strip()
    if not text:
        return None
    if "\n" in text or ";" in text or not _LOCATOR.fullmatch(text):
        raise ValueError(f"locator {text!r} must look like getByTestId('...'), getByRole(...) or locator('...')")
    return text


def is_strong(locator: str) -> bool:
    """Test ids, ids, roles and labels survive a redesign. Text and CSS paths often do not."""
    return bool(_STRONG.match(locator))


def lookalikes(element: Element, neighbors: list[Element]) -> list[Element]:
    """The elements of the same kind and text, itself included if it is one of the neighbors."""
    return [e for e in neighbors if e.role == element.role and _words(e) == _words(element)]


def guess_locator(element: Element, neighbors: list[Element], *, one: bool = True) -> str | None:
    """A locator from the visible text, given the other elements on that screen.

    A picture shows the text, not what an element is in HTML: a button may be a link and a
    title plain text. So the role is only used to tell apart elements with the same text.
    """
    if not re.search(r"\w", element.visible_text or ""):  # a lone symbol is mostly an icon
        return None
    twins = lookalikes(element, neighbors)
    if twins and element not in twins:
        return None  # one of several, and nobody knows which

    name, role = _pattern(element), element.role
    if role == "textbox":  # password fields have no role, so go by label
        locator = f"getByLabel({name}).or(page.getByPlaceholder({name}))"
    elif role == "combobox":  # without a label, what is visible is the chosen option
        options = f'page.locator("option", {{ hasText: {name} }})'
        locator = f'getByRole("combobox", {{ name: {name} }}).or(page.locator("select", {{ has: {options} }}))'
    elif role in _LABELED:
        locator = f"getByRole({js(_LABELED[role])}, {{ name: {name} }})"
    elif role in _WITH_OWN_TEXT and any(_words(e) == _words(element) and e.role != role for e in neighbors):
        locator = f"getByRole({js(role)}, {{ name: {name} }})"
    else:
        locator = f"getByText({name}).filter({{ visible: true }})"
    return f"{locator}.nth({twins.index(element)})" if one and len(twins) > 1 else locator


def _words(element: Element) -> str:
    return " ".join((element.visible_text or "").split()).casefold()


def _pattern(element: Element) -> str:
    """The visible text as a whole-match pattern.

    CSS may change its case, the HTML may have white space around it, and numbers change by themselves.
    """
    pattern = escape(element.visible_text.strip())
    if element.dynamic_content:
        pattern = re.sub(r"\d+((\\\.|,)\d+)*", lambda _: r"[\d.,]+", pattern)
    elif element.role in ("link", "tab"):  # a counter next to "Cart" makes it "Cart 2"
        pattern += r"(\s*\d+)?"
    return rf"/^\s*{pattern}\s*$/i"


def escape(text: str) -> str:
    """Text as part of a JavaScript pattern, with any white space between the words."""
    return re.sub(r"\s+", lambda _: r"\s+", re.sub(r"[.*+?^${}()|\[\]\\/]", r"\\\g<0>", text))


def js(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)
