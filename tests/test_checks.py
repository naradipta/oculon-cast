"""Stage 7 and Gate C."""

from __future__ import annotations

import pytest

from kopi import check
from oculoncast.checks import VALIDATIONS, outcomes, read_validations, transition_checks, write_gate_c
from oculoncast.registry import Element, Registry, Screen
from oculoncast.runstate import OcastError


def step(number, screen, action="tap", overlay=None):
    return {"step": number, "action": action, "element_id": "btn_go", "locator": None, "screen": screen,
            "overlay": overlay, "frame_before": f"f{number - 1}.png"}  # fmt: skip


def state(screen, overlay=None, frame="last.png"):
    return {"screen": screen, "overlay": overlay, "frame": frame, "scrolled": False}


@pytest.fixture
def registry(tmp_path):
    registry = Registry(tmp_path / "registry")
    for name in ("login", "home", "cart"):
        registry.screens[name] = Screen(name)
    for element in (
        Element("btn_go", "login", role="button"),
        Element("lbl_hello", "home", role="text", dynamic_content=True),
        Element("lnk_help", "home", role="link"),
        Element("hdr_home", "home", role="heading"),
        Element("lbl_saved", "home", role="text", overlay="toast"),
    ):
        registry.elements[element.element_id] = element
    return registry


def test_a_logo_that_is_everywhere_does_not_prove_where_we_are(registry):
    for name, screen, text in (("a", "login", "Kopi"), ("b", "done", "Kopi"), ("lbl_thanks", "done", "Order placed")):
        registry.elements[name] = Element(name, screen, role="text", visible_text=text)
    [found] = transition_checks([step(1, "login")], [state("done")], registry)
    assert found["element_id"] == "lbl_thanks"


def test_a_picture_or_logo_proves_nothing(registry):
    registry.elements = {
        "img_logo": Element("img_logo", "done", role="image", visible_text="Kopi"),
        "btn_back": Element("btn_back", "done", role="button", visible_text="Back"),
    }
    [check] = transition_checks([step(1, "home")], [state("home"), state("done")], registry)
    assert check["element_id"] == "btn_back"


def test_a_check_is_about_something_the_test_can_find(registry):
    registry.elements = {
        "btn_minus": Element("btn_minus", "done", role="button", visible_text="−"),
        "btn_buy": Element("btn_buy", "done", role="button", visible_text="Buy"),
    }
    [check] = transition_checks([step(1, "home")], [state("home"), state("done")], registry)
    assert check["element_id"] == "btn_buy"


def test_what_is_on_every_screen_is_worse_than_a_check_to_write_by_hand(registry):
    registry.elements = {
        "lbl_banner": Element("lbl_banner", "home", role="text", visible_text="Sale"),
        "done_lbl_banner": Element("done_lbl_banner", "done", role="text", visible_text="Sale"),
        "btn_minus": Element("btn_minus", "done", role="button", visible_text="−"),
    }
    [check] = transition_checks([step(1, "home")], [state("home"), state("done")], registry)
    assert check["element_id"] == "btn_minus"


def test_a_new_screen_is_checked_by_its_heading(registry):
    [found] = transition_checks([step(1, "login")], [state("login"), state("home")], registry)
    assert (found["after_step"], found["type"], found["element_id"]) == (1, "visible", "hdr_home")


def test_a_known_address_is_the_better_check(registry):
    registry.screens["home"].url = "https://shop.test/home?x=1"
    [found] = transition_checks([step(1, "login")], [state("home")], registry)
    assert (found["type"], found["expected"]) == ("url_matches", "/home")


@pytest.mark.parametrize("url", ["https://shop.test/", "shop.test", "localhost:8000", "https://shop.test/orders/8731"])
def test_an_address_that_proves_nothing_or_changes_every_time_is_not_used(registry, url):
    registry.screens["home"].url = url
    [found] = transition_checks([step(1, "login")], [state("home")], registry)
    assert found["type"] == "visible"


@pytest.mark.parametrize("url", ["shop.test/cart", "localhost:8000/cart", "/cart"])
def test_an_address_may_be_short(registry, url):
    registry.screens["home"].url = url
    [found] = transition_checks([step(1, "login")], [state("home")], registry)
    assert (found["type"], found["expected"]) == ("url_matches", "/cart")


def test_a_toast_or_dialog_is_checked_too(registry):
    [found] = transition_checks([step(1, "home")], [state("home", "toast")], registry)
    assert found["element_id"] == "lbl_saved"


def test_staying_or_closing_an_overlay_checks_nothing(registry):
    assert transition_checks([step(1, "home"), step(2, "home", overlay="toast")], [state("home")], registry) == [
        {"after_step": 1, "source": "auto", "type": "visible", "element_id": "lbl_saved", "expected": None}
    ]


def test_a_late_response_belongs_to_the_step_that_caused_it(registry):
    steps = [step(1, "login"), step(2, "login", action="none"), step(3, "home")]
    [found] = transition_checks(steps, [state("home")], registry)
    assert found["after_step"] == 1
    assert outcomes(steps, [state("home")])[1]["frame"] == "f2.png"  # the page that finally loaded


# --- Gate C ------------------------------------------------------------------


@pytest.fixture
def validate(tmp_path, make_frame, make_claude, registry):
    steps, states = [step(1, "login")], [state("home")]
    make_frame("last.png")
    write_gate_c(tmp_path, steps, [])

    def run(lines, answers=()):
        with (tmp_path / VALIDATIONS).open("a") as file:
            file.write(lines)
        claude, fake = make_claude(list(answers))
        return read_validations(tmp_path, steps, states, registry, claude), fake

    return run


def test_writing_nothing_adds_nothing(validate):
    checks, fake = validate("")
    assert (checks, fake.questions) == ([], [])


def test_a_sentence_becomes_a_check_with_the_screen_in_view(validate):
    checks, fake = validate("@step 1 says hello\n", [check("text_contains", "lbl_hello", "Hello")])
    assert checks == [
        {"after_step": 1, "source": "says hello", "type": "text_contains", "element_id": "lbl_hello", "expected": "Hello"}
    ]
    assert fake.questions[0]["content"][0]["type"] == "image"


def test_an_unclear_sentence_is_asked_back(validate):
    unclear = {"checks": [], "question": "Which badge?", "candidates": ["lbl_hello"]}
    with pytest.raises(OcastError, match=r"Which badge\? Closest: lbl_hello"):
        validate("@step 1 the badge is empty\n", [unclear])


@pytest.mark.parametrize(
    "answer",
    [check("visible", "btn_ghost"), check("text_equals", "lbl_hello"), check("count_equals", "lbl_hello", "many"),
     {"checks": [], "question": None, "candidates": []}],
    ids=["invented element", "no value", "not a number", "no answer"],
)  # fmt: skip
def test_a_check_that_cannot_work_is_never_accepted(validate, answer):
    with pytest.raises(OcastError, match="after 2 attempts"):
        validate("@step 1 something\n", [answer, answer])


@pytest.mark.parametrize("line", ["the total is 5", "@step 9 the total is 5"])
def test_a_line_without_a_valid_step_is_explained(validate, line):
    with pytest.raises(OcastError, match="start with @step"):
        validate(line)


def test_going_back_to_gate_b_keeps_what_was_written(tmp_path, validate):
    with (tmp_path / VALIDATIONS).open("a") as file:
        file.write("@step 1 says hello\n")
    write_gate_c(tmp_path, [step(1, "login"), step(2, "home")], [])
    text = (tmp_path / VALIDATIONS).read_text()
    assert text.count("@step 1 says hello") == 1
    assert "#    2  tap btn_go  (home)" in text


def test_a_sentence_moves_along_when_the_steps_get_new_numbers(tmp_path):
    before = [{**step(n, "login"), "window": n} for n in (1, 2, 3)]
    write_gate_c(tmp_path, before, [])
    with (tmp_path / VALIDATIONS).open("a") as file:
        file.write("@step 3 says hello\n@step 2 the box is ticked\n")
    after = [{**before[0]}, {**before[2], "step": 2}]  # step 2 was deleted
    write_gate_c(tmp_path, after, [], before)
    text = (tmp_path / VALIDATIONS).read_text()
    assert "@step 2 says hello" in text and "@step ? the box is ticked" in text
