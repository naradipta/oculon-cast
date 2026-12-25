"""Stage 8: reviewed steps and checks to a Playwright test. No AI: the same input gives the same file."""

from __future__ import annotations

import re

from .locators import escape, guess_locator, is_strong, js, lookalikes
from .registry import Element, Registry

_ON_LOCATOR = {
    "tap": ".click()",
    "double_tap": ".dblclick()",
    "hover": ".hover()",
    "type": ".fill({text})",
    "select": ".selectOption({text})",
    "press_enter": '.press("Enter")',
}
_ON_POINT = {
    "tap": "page.mouse.click({at})",
    "double_tap": "page.mouse.dblclick({at})",
    "hover": "page.mouse.move({at})",
    "type": "page.mouse.click({at});\n  await page.keyboard.type({text})",
}
_EXPECT = {
    "visible": ".toBeVisible()",
    "not_visible": ".toBeHidden()",
    "enabled": ".toBeEnabled()",
    "text_equals": ".toHaveText({text})",
    "text_contains": ".toContainText({text})",
    "count_equals": ".toHaveCount({number})",
}
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
_ENV = """\
function env(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`Set ${name} before running this test`);
  return value;
}

"""


def generate(
    steps: list[dict],
    checks: list[dict],
    registry: Registry,
    *,
    title: str,
    start_url: str | None,
    viewport: tuple[int, int],
) -> tuple[str, list[str]]:
    """The test file, and a note for everything in it that needs a person's eye."""
    body: list[str] = []
    notes: list[str] = []

    def write(comment: str, code: str | None, doubt: str | None) -> None:
        if doubt:
            notes.append(f"{comment}: {doubt}")
        body.append("  // " + " ".join(f"{comment}{f' -- REVIEW: {doubt}' if doubt else ''}".split()))
        if code:
            body.append(f"  await {code};")

    for step in steps:
        if step["action"] == "none" and not step["needs_review"]:
            continue
        code, doubt = _step(step, registry)
        if step["needs_review"]:
            doubt = "; ".join(filter(None, [f"not confirmed at Gate B (confidence {step['confidence']})", doubt]))
        write(f"{step['step']}. {step['action']} {step['element_id'] or ''}".strip(), code, doubt)
        for check in checks:
            if check["after_step"] == step["step"]:
                code, doubt = _check(check, registry)
                what = f"check after {step['step']}: {check['type']} {check['element_id'] or check['expected']}"
                write(what, code, doubt)

    code = "\n".join(body)
    first = registry.screens.get(steps[0]["screen"])
    if not start_url and first and "://" in (first.url or ""):  # a path alone is not enough to start from
        start_url = first.url
    if start_url:
        start = f"process.env.START_URL ?? {js(start_url)}"
    else:
        start = 'env("START_URL")'
        notes.insert(0, "the address of the app is not known: set START_URL, or start the run with --url")
    names = environment(steps)
    head = 'import { expect, test } from "@playwright/test";\n\n'
    if names or not start_url:
        head += _ENV
    if "page.mouse." in code:  # positions only mean something at the size of the recording
        head += f"test.use({{ viewport: {{ width: {viewport[0]}, height: {viewport[1]} }} }});\n\n"
    head += f"test({js(title)}, async ({{ page }}) => {{\n"
    head += "".join(f'  const env_{name} = env("{name}");\n' for name in names)
    return f"{head}  await page.goto({start});\n{code}\n}});\n", notes


def environment(steps: list[dict]) -> list[str]:
    """Names of the {{PLACEHOLDERS}} in the typed texts. The test reads them from the environment."""
    return sorted({name for step in steps for name in _PLACEHOLDER.findall(step["typed_text"] or "")})


def _step(step: dict, registry: Registry) -> tuple[str | None, str | None]:
    action, text = step["action"], _text(step["typed_text"] or "")
    if action in ("scroll", "none"):
        return None, None  # Playwright scrolls to whatever the next step needs
    locator, doubt = _locate(step["locator"], registry.elements.get(step["element_id"]), registry)
    if locator:
        return locator + _ON_LOCATOR[action].replace("{text}", text), doubt
    if action == "press_enter":
        return 'page.keyboard.press("Enter")', None
    if action in _ON_POINT and step["point"]:
        at = ", ".join(map(str, step["point"]))
        return _ON_POINT[action].replace("{at}", at).replace("{text}", text), "uses a screen position; add a locator"
    return None, "nothing to act on; write this step by hand"


def _check(check: dict, registry: Registry) -> tuple[str | None, str | None]:
    kind, expected = check["type"], check["expected"] or ""
    if kind == "url_matches":
        return f"expect(page).toHaveURL(/{escape(expected)}/)", None
    element = registry.elements[check["element_id"]]
    locator, doubt = _locate(None, element, registry, one=kind != "count_equals")
    if locator is None:
        return None, "the element has no locator and no text; write this check by hand"
    if element.role == "combobox" and kind.startswith("text_"):
        locator += '.locator("option:checked")'  # the value of a <select> is not the text people see
    if element.role == "textbox" and kind.startswith("text_"):
        value = js(expected) if kind == "text_equals" else f"/{escape(expected)}/"
        return f"expect({locator}).toHaveValue({value})", doubt
    code = _EXPECT[kind].replace("{number}", expected.strip()).replace("{text}", js(expected))
    return f"expect({locator}){code}", doubt


def _locate(
    own: str | None, element: Element | None, registry: Registry, *, one: bool = True
) -> tuple[str | None, str | None]:
    """The best locator there is, and what is doubtful about it."""
    given = own or (element.locator if element else None)
    if given:
        return f"page.{given}", None if is_strong(given) else "this locator breaks when the text or layout changes"
    if element is None:
        return None, None
    neighbors = registry.on_screen(element.screen)
    guess = guess_locator(element, neighbors, one=one)
    if guess is None:
        return None, None
    twins = len(lookalikes(element, neighbors)) if one else 1
    return f"page.{guess}", "locator guessed from the visible text" + (f", {twins} look the same" if twins > 1 else "")


def _text(text: str) -> str:
    """A string expression; {{NAME}} becomes a value from the environment."""
    parts = _PLACEHOLDER.split(text)
    return " + ".join(f"env_{part}" if i % 2 else js(part) for i, part in enumerate(parts) if part) or '""'
