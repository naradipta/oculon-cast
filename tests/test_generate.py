"""Stage 8: what ends up in the test file."""

from __future__ import annotations

import pytest

from oculoncast.generate import generate
from oculoncast.ground import EMPTY_STEP
from oculoncast.registry import Element, Registry, Screen


@pytest.fixture
def make(tmp_path):
    registry = Registry(tmp_path)

    def build(*steps, checks=(), start_url="http://app.test/"):
        steps = [{**EMPTY_STEP, "needs_review": False, "screen": "home", **s, "step": i} for i, s in enumerate(steps, 1)]
        checks = [{"after_step": 1, "expected": None, "element_id": None, **c} for c in checks]
        return generate(steps, checks, registry, title="demo", start_url=start_url, viewport=(1440, 900))

    def element(element_id, **fields):
        registry.elements[element_id] = Element(element_id, **{"screen": "home", **fields})

    build.element, build.registry = element, registry
    return build


def tap(element_id=None, **more):
    return {"action": "tap", "element_id": element_id, **more}


def test_a_real_locator_is_used_as_it_is_and_needs_no_review(make):
    make.element("btn", locator="getByTestId('go')")
    code, notes = make(tap("btn"))
    assert "await page.getByTestId('go').click();" in code
    assert notes == [] and "REVIEW" not in code


def test_a_locator_that_breaks_easily_is_marked(make):
    make.element("btn", locator="locator('div > button:nth-child(2)')")
    code, [note] = make(tap("btn"))
    assert "REVIEW: this locator breaks" in code and note.startswith("1. tap btn")


@pytest.mark.parametrize(
    "fields,expected",
    [
        ({"role": "button", "visible_text": "Pay (now)"}, r"getByText(/^\s*Pay\s+\(now\)\s*$/i).filter({ visible: true }).click()"),
        ({"role": "checkbox", "visible_text": "Agree"}, r'getByRole("checkbox", { name: /^\s*Agree\s*$/i })'),
        ({"role": "image", "visible_text": "Logo"}, r'getByRole("img", { name: /^\s*Logo\s*$/i })'),
        ({"role": "textbox", "visible_text": "Password"}, r"getByLabel(/^\s*Password\s*$/i).or(page.getByPlaceholder(/^\s*Password\s*$/i))"),
        ({"role": "badge", "visible_text": "New"}, r"getByText(/^\s*New\s*$/i)"),
        ({"role": "combobox", "visible_text": "Name"}, r'locator("select", { has: page.locator("option", { hasText: /^\s*Name\s*$/i }) })'),
        ({"role": "link", "visible_text": "Cart 0", "dynamic_content": True}, r"/^\s*Cart\s+[\d.,]+\s*$/i"),
        ({"role": "text", "visible_text": "Rp1.150.000", "dynamic_content": True}, r"/^\s*Rp[\d.,]+\s*$/i"),
        ({"role": "link", "visible_text": "Cart"}, r"/^\s*Cart(\s*\d+)?\s*$/i"),  # the counter was listed by itself
        ({"role": "text", "visible_text": "a/b"}, r"/^\s*a\/b\s*$/i"),
    ],
)
def test_without_a_locator_role_and_text_are_used(make, fields, expected):
    make.element("it", **fields)
    code, notes = make(tap("it"))
    assert expected in code and len(notes) == 1


def test_lookalikes_are_told_apart_by_their_order(make):
    for name in ("a", "b", "c"):
        make.element(f"btn_{name}", role="button", visible_text="Add")
    make.element("btn_other", role="button", visible_text="Add", screen="elsewhere")
    code, _ = make(tap("btn_b"))
    assert ".nth(1).click()" in code and "3 look the same" in code


def test_the_role_only_matters_when_something_else_has_the_same_text(make):
    """What looks like a button may be a link, and a title may be plain text."""
    make.element("hdr", role="heading", visible_text="Sign in")
    assert r"getByText(/^\s*Sign" in make(tap("hdr"))[0]
    make.element("btn", role="button", visible_text="SIGN IN")
    assert r'getByRole("heading", { name: /^\s*Sign' in make(tap("hdr"))[0]
    assert r'getByRole("button", { name: /^\s*SIGN' in make(tap("btn"))[0]


def test_a_position_is_the_last_resort_and_fixes_the_window_size(make):
    code, notes = make(tap(point=[10, 20]), {"action": "type", "typed_text": "hi", "point": [1, 2]})
    assert len(notes) == 2
    assert "page.mouse.click(10, 20)" in code and 'page.keyboard.type("hi")' in code
    assert "viewport: { width: 1440, height: 900 }" in code


def test_a_symbol_is_not_a_text_to_search_for(make):
    make.element("btn", role="checkbox", visible_text="❯")  # often an icon, or drawn by CSS
    assert "page.mouse.click(10, 20)" in make(tap("btn", point=[10, 20]))[0]


def test_the_locator_of_a_step_wins_over_the_registry(make):
    make.element("btn", locator="getByTestId('old')")
    code, _ = make(tap("btn", locator="getByTestId('new')"))
    assert "'new'" in code and "'old'" not in code


def test_secrets_come_from_the_environment(make):
    make.element("txt", locator="getByLabel('x')")
    code, _ = make({"action": "type", "element_id": "txt", "typed_text": "id-{{USER}}{{PASSWORD}}"})
    assert 'const env_PASSWORD = env("PASSWORD");' in code
    assert '.fill("id-" + env_USER + env_PASSWORD)' in code


def test_typed_text_cannot_become_code(make):
    make.element("txt", locator="getByLabel('x')")
    code, _ = make({"action": "type", "element_id": "txt", "typed_text": '"); evil(`${1}`); ("\n'})
    assert r'.fill("\"); evil(`${1}`); (\"\n")' in code


def test_a_comment_stays_one_line(make):
    make.element("btn", locator="getByTestId('go')")
    code, _ = make(tap("btn"), checks=[{"type": "url_matches", "expected": "a\nevil()"}])
    assert "\nevil()" not in code


def test_a_window_nobody_understood_is_not_left_out_silently(make):
    make.element("btn", locator="getByTestId('go')")
    code, [note] = make(tap("btn"), {"action": "none", "needs_review": True, "confidence": 0.0})
    assert "// 2. none -- REVIEW: not confirmed at Gate B" in code and note.startswith("2. none")


def test_other_actions(make):
    make.element("it", locator="getByTestId('it')")
    code, notes = make(
        *({"action": action, "element_id": "it", "typed_text": "L"} for action in ("double_tap", "hover", "select", "press_enter")),
        {"action": "press_enter"}, {"action": "scroll"}, {"action": "none"},
    )  # fmt: skip
    for call in ("it').dblclick()", "it').hover()", """it').selectOption("L")""", """it').press("Enter")""", 'keyboard.press("Enter")'):
        assert call in code
    assert "6. scroll" in code and "7." not in code and notes == []


def test_an_unconfirmed_step_is_marked(make):
    make.element("btn", locator="getByTestId('go')")
    code, _ = make(tap("btn", needs_review=True, confidence=0.4))
    assert "REVIEW: not confirmed at Gate B (confidence 0.4)" in code


@pytest.mark.parametrize(
    "check,expected",
    [
        ({"type": "visible"}, "expect(page.getByTestId('it')).toBeVisible()"),
        ({"type": "not_visible"}, ".toBeHidden()"),
        ({"type": "enabled"}, ".toBeEnabled()"),
        ({"type": "text_equals", "expected": "A"}, '.toHaveText("A")'),
        ({"type": "text_contains", "expected": "Rp150.000"}, '.toContainText("Rp150.000")'),
        ({"type": "count_equals", "expected": "3"}, ".toHaveCount(3)"),
        ({"type": "url_matches", "element_id": None, "expected": "/a.html"}, r"expect(page).toHaveURL(/\/a\.html/)"),
        ({"type": "text_equals", "element_id": "field", "expected": "A"}, '.toHaveValue("A")'),
        ({"type": "text_contains", "element_id": "field", "expected": "A."}, r".toHaveValue(/A\./)"),
        ({"type": "text_equals", "element_id": "list", "expected": "A"}, '.locator("option:checked")).toHaveText("A")'),
    ],
)
def test_checks(make, check, expected):
    make.element("it", locator="getByTestId('it')")
    make.element("field", role="textbox", locator="getByTestId('field')")
    make.element("list", role="combobox", locator="getByTestId('list')")
    code, notes = make(tap("it"), checks=[{"element_id": "it", **check}])
    assert expected in code and notes == []


def test_a_check_that_cannot_be_written_is_reported_not_dropped(make):
    make.element("it", locator="getByTestId('it')")
    make.element("icon", role="image")
    code, [note] = make(tap("it"), checks=[{"type": "visible", "element_id": "icon"}])
    assert "write this check by hand" in note and "// check after 1: visible icon -- REVIEW" in code


def test_the_start_address(make):
    make.element("btn", locator="getByTestId('go')")
    assert 'page.goto(process.env.START_URL ?? "http://app.test/")' in make(tap("btn"))[0]
    code, notes = make(tap("btn"), start_url=None)
    assert 'page.goto(env("START_URL"))' in code and "START_URL" in notes[0]
    make.registry.screens["home"] = Screen("home", url="/home")
    assert 'page.goto(env("START_URL"))' in make(tap("btn"), start_url=None)[0]
    make.registry.screens["home"] = Screen("home", url="http://seen.test/")
    assert '"http://seen.test/"' in make(tap("btn"), start_url=None)[0]
