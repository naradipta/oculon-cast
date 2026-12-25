"""Stage 3 and Gate A."""

from __future__ import annotations

import json

import pytest
from PIL import Image

from conftest import NO_ANSWER
from kopi import screen, seen, widget
from oculoncast.discover import discover
from oculoncast.labels import LABELS, import_labels, write_gate_a
from oculoncast.registry import Element, Registry, Screen
from oculoncast.runstate import OcastError

BUTTON = widget("btn_pay", "button", "Pay", (100, 100, 200, 140))


@pytest.fixture
def survey(tmp_path, make_frame, make_claude):
    """Run discovery over windows of the given types with scripted answers."""
    registry = Registry(tmp_path / "registry")

    def run(types, answers, size=(1280, 800)):
        windows = [
            {"type": kind, "frame_before": f"f{i}.png", "frame_after": f"f{i + 1}.png"} for i, kind in enumerate(types)
        ]
        for i in range(len(types) + 1):
            make_frame(f"f{i}.png", size=size, color=(i, 0, 0))
        claude, fake = make_claude(answers)
        return discover(tmp_path, windows, registry, claude), fake

    run.registry = registry
    return run


def test_only_unknown_screens_go_to_the_stronger_model(survey):
    draft, fake = survey(["discrete", "discrete"], [screen("cart", BUTTON), seen("cart"), seen("cart")])
    assert [question["model"].split("-")[1] for question in fake.questions] == ["sonnet", "haiku", "haiku"]
    assert [state["screen"] for state in draft["states"]] == ["cart"] * 3
    assert [w["element_id"] for w in draft["widgets"]] == ["btn_pay"]


def test_a_low_confidence_match_counts_as_unknown(survey):
    survey.registry.screens["cart"] = Screen("cart")
    unsure = {**seen("cart"), "confidence": 0.3}
    draft, _ = survey(["discrete"], [unsure, screen("checkout", BUTTON), seen("checkout")])
    assert draft["states"][0]["screen"] == "checkout"


def test_a_dialog_is_an_overlay_of_its_screen(survey):
    dialog = screen("cart", widget("btn_yes", "button", "Yes", (1, 1, 50, 50)), overlay="Modal Confirm")
    draft, _ = survey(["discrete"], [screen("cart", BUTTON), seen("cart", "NEW"), dialog])
    assert draft["states"][1] | {"error": None} == {
        "frame": "f1.png", "screen": "cart", "overlay": "modal_confirm", "scrolled": False, "error": None,
    }  # fmt: skip
    assert [(w["element_id"], w["overlay"]) for w in draft["widgets"]] == [("btn_pay", None), ("btn_yes", "modal_confirm")]
    assert len(draft["screens"]) == 1


def test_scrolling_a_new_screen_finds_the_rest_of_it(survey):
    more = screen("cart", BUTTON, widget("btn_terms", "link", "Terms", (5, 700, 60, 720)))
    draft, _ = survey(["continuous", "discrete"], [screen("cart", BUTTON), seen("cart"), more, seen("cart")])
    pay, terms = draft["widgets"]  # the sticky button is not listed twice
    assert (pay["element_id"], terms["element_id"]) == ("btn_pay", "btn_terms")
    assert terms["expected_region"] is None  # its place on the screen depends on the scroll position
    assert [state["scrolled"] for state in draft["states"]] == [False, True, True]


def test_the_same_name_on_two_screens_stays_two_widgets(survey):
    draft, _ = survey(["discrete"], [screen("cart", BUTTON), seen("UNKNOWN"), screen("bill", BUTTON)])
    assert [w["element_id"] for w in draft["widgets"]] == ["btn_pay", "bill_btn_pay"]


def test_a_frame_that_cannot_be_read_does_not_stop_the_run(survey):
    draft, _ = survey(["discrete"], [NO_ANSWER, NO_ANSWER, screen("cart", BUTTON)])
    assert draft["states"][0]["screen"] == "UNKNOWN"
    assert "no answer" in draft["states"][0]["error"]
    assert draft["states"][1]["screen"] == "cart"


def test_a_page_that_was_still_loading_is_listed_again(survey):
    """The fields are there before their labels. The next still frame has both."""
    box = (100, 100, 300, 140)
    empty, full = (screen("login", widget(*field, box)) for field in (("txt_1", "textbox", None), ("txt_email", "textbox", "Email")))
    draft, fake = survey(["discrete", "discrete"], [empty, seen("login"), full, seen("login")])
    assert [(w["element_id"], w["frame"]) for w in draft["widgets"]] == [("txt_email", "f1.png")]
    assert [s["frame"] for s in draft["screens"]] == ["f1.png"]
    assert [s["screen"] for s in draft["states"]] == ["login"] * 3


def test_a_page_that_was_still_loading_may_look_new_once_it_is_done(survey):
    """The cheap model does not recognize it, the stronger one does. The names come from the finished page."""
    box = (100, 100, 300, 140)
    empty, full = (screen("login", widget(*field, box)) for field in (("txt_1", "textbox", None), ("txt_email", "textbox", "Email")))
    full = {**full, "screen_description": "The login page"}
    draft, fake = survey(["discrete", "discrete"], [empty, seen("UNKNOWN"), full, seen("login")])
    assert "Listed already" not in fake.questions[2]["content"][-1]["text"]
    assert [w["element_id"] for w in draft["widgets"]] == ["txt_email"]
    assert [(s["frame"], s["description"]) for s in draft["screens"]] == [("f1.png", "The login page")]


def test_a_new_screen_after_a_half_loaded_one_replaces_nothing(survey):
    empty = screen("login", widget("txt_1", "textbox", None, (100, 100, 300, 140)))
    draft, _ = survey(["discrete"], [empty, seen("UNKNOWN"), screen("home", BUTTON)])
    assert [w["element_id"] for w in draft["widgets"]] == ["txt_1", "btn_pay"]


def test_a_field_without_a_label_is_listed_again_only_once(survey):
    empty = screen("login", widget("txt_1", "textbox", None, (100, 100, 300, 140)))
    draft, _ = survey(["discrete", "discrete"], [empty, seen("login"), NO_ANSWER, NO_ANSWER, seen("login")])
    assert [w["element_id"] for w in draft["widgets"]] == ["txt_1"]
    draft, _ = survey(["discrete", "discrete"], [empty, seen("login"), empty, seen("login")])
    assert [w["element_id"] for w in draft["widgets"]] == ["txt_1"]


def test_a_screen_that_looks_different_later_is_not_listed_twice(survey):
    """The page jumped to the search field, and the cheap model no longer recognizes it."""
    box = (100, 200, 300, 240)
    top = screen("home", BUTTON, widget("txt_search", "textbox", "Search", box))
    lower = screen("home", widget("txt_search", "textbox", "hammer", box), widget("btn_go", "button", "Go", (5, 5, 50, 50)))
    draft, fake = survey(
        ["discrete"] * 3, [top, seen("UNKNOWN"), {**lower, "screen_description": "A list of tools"}, seen("home"), seen("home")]
    )
    assert "Listed already on home: btn_pay, txt_search" in fake.questions[2]["content"][-1]["text"]
    assert [w["element_id"] for w in draft["widgets"]] == ["btn_pay", "txt_search", "btn_go"]
    assert "The home page Or: A list of tools" in fake.questions[3]["system"]  # so it is recognized from now on
    assert draft["screens"][0]["description"] == "The home page Or: A list of tools"


def test_failing_to_list_more_widgets_does_not_forget_the_screen(survey):
    draft, _ = survey(["continuous"], [screen("cart", BUTTON), seen("cart"), NO_ANSWER, NO_ANSWER])
    assert draft["states"][1]["screen"] == "cart" and "no answer" in draft["states"][1]["error"]


def test_regions_are_on_the_canvas_for_a_phone_recording(survey, tmp_path):
    answers = [screen("cart", widget("btn", "button", "Go", (550, 200, 730, 600))), seen("cart")]
    draft, _ = survey(["discrete"], answers, size=(1080, 2400))
    assert draft["widgets"][0]["expected_region"] == [0.4297, 0.25, 0.5703, 0.75]
    assert Image.open(tmp_path / draft["widgets"][0]["crop"]).size == (540, 1200)


# --- Gate A ------------------------------------------------------------------


@pytest.fixture
def labeling(survey, tmp_path):
    """A discovered draft, ready to be labeled. `save` writes labels with changes applied."""
    draft, _ = survey(["discrete"], [screen("cart", BUTTON), seen("cart")])
    write_gate_a(tmp_path, draft)

    def save(screens=None, **changes):
        labels = {
            "screens": [{**s, **(screens or {})} for s in draft["screens"]],
            "widgets": [{**w, **changes} for w in draft["widgets"]],
        }
        (tmp_path / LABELS).write_text(json.dumps(labels))

    save.draft, save.registry = draft, survey.registry
    return save


def test_labels_reach_the_registry_and_the_states(labeling, tmp_path):
    labeling({"screen": "basket"}, element_id="btn_bayar", locator="page.getByTestId('pay');")
    states = import_labels(tmp_path, labeling.registry, labeling.draft)
    assert {state["screen"] for state in states} == {"basket"}
    saved = Registry.load(labeling.registry.root)
    assert list(saved.screens) == ["basket"]
    element = saved.elements["btn_bayar"]
    assert (element.screen, element.locator) == ("basket", "getByTestId('pay')")
    assert (saved.root / element.reference_image).is_file()


def test_without_labels_the_run_waits_unless_the_proposal_is_accepted(labeling, tmp_path):
    with pytest.raises(OcastError, match="no labels yet"):
        import_labels(tmp_path, labeling.registry, labeling.draft)
    import_labels(tmp_path, labeling.registry, labeling.draft, accept_proposed=True)
    assert "btn_pay" in labeling.registry.elements


@pytest.mark.parametrize(
    "changes,problem",
    [
        ({"element_id": "btn pay"}, "letters, digits"),
        ({"locator": "document.cookie"}, "must look like"),
        ({"locator": "getByText('a'); evil()"}, "must look like"),
        ({"element_id": "taken"}, "already exists"),
    ],
)
def test_bad_labels_are_explained_and_change_nothing(labeling, tmp_path, changes, problem):
    labeling.registry.elements["taken"] = Element("taken", "home")
    labeling(**changes)
    with pytest.raises(OcastError, match=problem):
        import_labels(tmp_path, labeling.registry, labeling.draft)
    assert list(labeling.registry.elements) == ["taken"]


def test_two_drafts_of_one_screen_can_get_the_same_name(survey, tmp_path):
    other = screen("basket", widget("btn_help", "button", "Help", (1, 1, 9, 9)))
    draft, _ = survey(["discrete"], [screen("cart", BUTTON), seen("UNKNOWN"), other])
    labels = {"screens": [{**s, "screen": "cart"} for s in draft["screens"]], "widgets": draft["widgets"]}
    write_gate_a(tmp_path, draft)
    (tmp_path / LABELS).write_text(json.dumps(labels))
    states = import_labels(tmp_path, survey.registry, draft)
    assert [state["screen"] for state in states] == ["cart", "cart"]
    assert [e.element_id for e in survey.registry.on_screen("cart")] == ["btn_pay", "btn_help"]


def test_a_dropped_widget_still_counts_among_its_lookalikes(survey, tmp_path):
    """The test clicks "the second Add button", so the first one must stay known."""
    add = [widget(f"btn_add_{name}", "button", "Add", (1, 9 * i, 9, 9 * i + 8)) for i, name in enumerate("abc")]
    draft, _ = survey(["discrete"], [screen("shop", *add, BUTTON), seen("shop")])
    labels = {"screens": draft["screens"], "widgets": [w for w in draft["widgets"] if w["element_id"] == "btn_add_b"]}
    write_gate_a(tmp_path, draft)
    (tmp_path / LABELS).write_text(json.dumps(labels))
    import_labels(tmp_path, survey.registry, draft)
    assert list(survey.registry.elements) == ["btn_add_a", "btn_add_b", "btn_add_c"]


def test_the_registry_may_be_edited_by_hand(labeling, tmp_path):
    import_labels(tmp_path, labeling.registry, labeling.draft, accept_proposed=True)
    path = labeling.registry.root / "registry.json"
    data = json.loads(path.read_text())
    for locator, usable in (("page.getByTestId('pay');", True), ("evil()", False)):
        data["elements"][0]["locator"] = locator
        path.write_text(json.dumps(data))
        if usable:
            assert Registry.load(labeling.registry.root).elements["btn_pay"].locator == "getByTestId('pay')"
        else:
            with pytest.raises(OcastError, match="must look like"):
                Registry.load(labeling.registry.root)


def test_a_new_discovery_sets_old_labels_aside(labeling, tmp_path):
    labeling()
    write_gate_a(tmp_path, labeling.draft)
    assert not (tmp_path / LABELS).exists()
    assert (tmp_path / "gate_a/widgets.labeled.1.json").exists()


def test_text_from_a_screenshot_cannot_break_out_of_the_page(survey, tmp_path):
    draft, _ = survey(["discrete"], [screen("cart", widget("x", "text", "</script><b>", (1, 1, 9, 9))), seen("cart")])
    write_gate_a(tmp_path, draft)
    assert "</script><b>" not in (tmp_path / "gate_a/widgets.html").read_text()
