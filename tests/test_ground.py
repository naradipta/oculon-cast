"""Stage 5, Gate B and the accuracy score."""

from __future__ import annotations

import json

import pytest

from conftest import NO_ANSWER
from kopi import did
from oculoncast.evaluate import score
from oculoncast.ground import ground
from oculoncast.registry import Element, Registry
from oculoncast.review import ACTIONS_FILE, read_review, write_gate_b
from oculoncast.runstate import OcastError

PAY = (150, 120)
FINAL = {"screen": "done", "overlay": None, "frame": "last.png"}  # what the app shows at the end


@pytest.fixture
def registry(tmp_path, make_frame):
    registry = Registry(tmp_path / "registry")
    for element_id, x in (("btn_pay", 0.1), ("btn_cancel", 0.5)):
        make_frame(f"registry/{element_id}.png", size=(40, 20))
        registry.elements[element_id] = Element(
            element_id, "cart", expected_region=[x, 0.1, x + 0.1, 0.2], reference_image=f"{element_id}.png"
        )
    registry.elements["txt_password"] = Element("txt_password", "cart", role="textbox")
    return registry


@pytest.fixture
def act(tmp_path, make_frame, make_claude, registry):
    """Ground windows of the given types with scripted answers."""

    def run(answers, types=("discrete",), screens=None, scrolled=False, size=(1280, 800)):
        screens = screens or ["cart"] * (len(types) + 1)
        windows = []
        for i, kind in enumerate(types):
            make_frame(f"f{i}.png", size=size), make_frame(f"f{i + 1}.png", size=size)
            windows.append({"index": i, "type": kind, "direction": "down", "frame_range": [10 * i + 5, 10 * i + 7],
                            "frame_before": f"f{i}.png", "frame_after": f"f{i + 1}.png", "diff_region": [0, 0, 1, 1]})  # fmt: skip
        states = [dict(zip(("screen", "overlay"), name.partition("+")[::2]), scrolled=scrolled) for name in screens]
        for state in states:
            state["overlay"] = state["overlay"] or None
        claude, fake = make_claude(answers)
        return ground(tmp_path, {"fps": 10, "windows": windows}, states, registry, claude), fake

    return run


def test_a_confident_answer_needs_one_call(act):
    [step], fake = act([did("tap", "btn_pay", PAY)])
    assert (step["action"], step["element_id"], step["point"]) == ("tap", "btn_pay", [150, 120])
    assert not step["needs_review"] and not step["escalated"]
    assert len(fake.questions) == 1


def test_points_are_in_pixels_of_the_recording(act):
    [step], _ = act([did("tap", "btn_pay", PAY)], size=(2560, 1600))
    assert step["point"] == [300, 240]


def test_scrolling_needs_no_ai(act):
    [step], fake = act([], types=["continuous"])
    assert (step["action"], step["needs_review"], fake.questions) == ("scroll", False, [])


def test_movement_that_ends_on_another_screen_is_not_assumed_to_be_a_scroll(act):
    [step], _ = act([did("tap", "btn_pay", PAY)], types=["continuous"], screens=["cart", "done"])
    assert step["action"] == "tap"


@pytest.mark.parametrize(
    "first",
    [did("tap", "btn_pay", PAY, confidence=0.5), did("tap", "btn_pay", (700, 700))],
    ids=["low confidence", "point outside the element"],
)
def test_a_doubtful_answer_gets_a_second_look_with_close_ups(act, first):
    [step], fake = act([{**first, "alternatives": ["btn_cancel"]}, did("tap", "btn_cancel", (700, 120))])
    assert (step["element_id"], step["escalated"], step["needs_review"]) == ("btn_cancel", True, False)
    assert [block["type"] for block in fake.questions[1]["content"]].count("image") == 4


def test_a_drawer_that_slides_in_is_not_a_scroll(act):
    for screens in (["cart", "cart+menu"], ["UNKNOWN", "UNKNOWN"]):
        [step], _ = act([did("tap", "btn_pay", PAY)], types=["continuous"], screens=screens)
        assert (step["action"], step["element_id"]) == ("tap", "btn_pay")


def test_a_second_look_that_fails_keeps_the_first_answer(act):
    [step], _ = act([did("tap", "btn_pay", PAY, confidence=0.7), NO_ANSWER, NO_ANSWER])
    assert (step["action"], step["element_id"], step["needs_review"]) == ("tap", "btn_pay", True)


def test_still_doubtful_goes_to_a_person(act):
    [step], _ = act([did("tap", "btn_pay", (700, 700))] * 2)
    assert step["escalated"] and step["needs_review"]


def test_a_unique_text_counts_more_than_a_position_that_moved(act, registry):
    """A list that grows pushes down what is below it. Only among lookalikes the position decides."""
    for element in registry.elements.values():
        element.visible_text = element.element_id
    [step], fake = act([did("tap", "btn_pay", (700, 700))] * 2)
    assert step["escalated"] and not step["needs_review"]
    registry.elements["btn_cancel"].visible_text = "btn_pay"
    [step], _ = act([did("tap", "btn_pay", (701, 700))] * 2)
    assert step["needs_review"]


def test_an_element_that_is_not_listed_is_found_by_its_text(act, registry):
    """Some appear only later, such as Remove after Add. The person confirms the locator."""
    new = did("tap", None, PAY, role="button", visible_text="Remove")
    [step], _ = act([new])
    assert step["locator"] == r"getByText(/^\s*Remove\s*$/i).filter({ visible: true })" and step["needs_review"]
    registry.elements["btn_pay"].visible_text, registry.elements["btn_pay"].role = "Remove", "button"
    [step], _ = act([{**new, "x": 151}])
    assert step["locator"] is None  # one of two, but nobody knows which


def test_positions_are_not_judged_on_a_scrolled_page(act):
    [step], fake = act([did("tap", "btn_pay", (700, 700))], scrolled=True)
    assert not step["needs_review"] and len(fake.questions) == 1


def test_an_invented_id_is_asked_again(act):
    [step], fake = act([did("tap", "btn_ghost", PAY), did("tap", "btn_pay", PAY)])
    assert step["element_id"] == "btn_pay" and len(fake.questions) == 2


def test_an_unreadable_window_is_flagged_and_the_run_goes_on(act):
    steps, _ = act([NO_ANSWER, NO_ANSWER, did("tap", "btn_pay", PAY)], types=["discrete"] * 2)
    assert [(s["action"], s["needs_review"]) for s in steps] == [("none", True), ("tap", False)]
    assert "Not analyzed" in steps[0]["reasoning"]


def test_hidden_text_becomes_a_placeholder(act):
    [step], _ = act([did("type", "txt_password", PAY, masked=True)])
    assert step["typed_text"] == "{{PASSWORD}}"


def test_the_model_is_told_what_happened_just_before(act):
    _, fake = act([did("tap", "btn_pay", PAY), did("none", None, (0, 0))], types=["discrete"] * 2)
    question = fake.questions[1]["content"][-1]["text"]
    assert "0.8 s earlier: tap btn_pay" in question


# --- Gate B ------------------------------------------------------------------


@pytest.fixture
def reviewing(act, registry, tmp_path):
    steps, _ = act([did("tap", "btn_pay", PAY), did("tap", "btn_cancel", (700, 120))], types=["discrete"] * 2)
    write_gate_b(tmp_path, steps, registry)

    def review(rows):
        (tmp_path / ACTIONS_FILE).write_text(json.dumps(rows))
        return read_review(tmp_path, registry, steps, FINAL)

    review.steps = steps
    return review


def test_an_untouched_review_changes_nothing(reviewing, tmp_path, registry):
    assert read_review(tmp_path, registry, reviewing.steps, FINAL) == reviewing.steps


def test_an_inserted_step_happens_where_the_next_one_starts(reviewing):
    first, second = reviewing.steps
    steps = reviewing([first, {"action": "tap", "locator": "page.getByRole('button')"}, second])
    assert [s["step"] for s in steps] == [1, 2, 3]
    assert (steps[1]["screen"], steps[1]["frame_before"], steps[1]["window"]) == ("cart", "f1.png", None)
    assert steps[1]["locator"] == "getByRole('button')"


def test_everything_wrong_is_reported_at_once(reviewing):
    first, second = reviewing.steps
    with pytest.raises(OcastError) as error:
        reviewing([
            {**first, "action": "smash"}, {**second, "element_id": "btn_ghost"},
            {"action": "tap"}, {**first, "action": "type"}, {**first, "locator": "alert(1)"},
        ])  # fmt: skip
    for problem in ("step 1: unknown action", "step 2: 'btn_ghost'", "step 3: tap needs", "step 4: type needs", "step 5: locator"):
        assert problem in str(error.value)


@pytest.mark.parametrize("content", ["{", "{}", "[]", "[{}]", "[1]"])
def test_a_broken_file_is_explained(reviewing, tmp_path, registry, content):
    (tmp_path / ACTIONS_FILE).write_text(content)
    with pytest.raises(OcastError, match="not a list of steps"):
        read_review(tmp_path, registry, reviewing.steps, FINAL)


def test_a_step_added_at_the_end_happens_on_the_last_screen(reviewing):
    steps = reviewing([*reviewing.steps, {"action": "tap", "locator": "getByRole('link')"}])
    assert (steps[-1]["screen"], steps[-1]["frame_before"]) == ("done", "last.png")


def test_the_position_of_a_wrong_guess_is_forgotten(reviewing):
    first, second = reviewing.steps
    corrected, same = reviewing([{**first, "element_id": "btn_cancel"}, second])
    assert corrected["point"] is None and same["point"] == second["point"]


def test_naming_an_unlisted_element_drops_the_guessed_locator(act, registry, tmp_path):
    steps, _ = act([did("tap", None, PAY, visible_text="Remove")])
    write_gate_b(tmp_path, [{**steps[0], "element_id": "btn_cancel"}], registry)
    [step] = read_review(tmp_path, registry, steps, FINAL)
    assert (step["element_id"], step["locator"], step["point"]) == ("btn_cancel", None, [150, 120])


def test_text_without_quotes_is_explained(reviewing):
    with pytest.raises(OcastError, match="typed_text must be text"):
        reviewing([{**reviewing.steps[0], "action": "type", "typed_text": 12345}])


# --- score -------------------------------------------------------------------


def test_score_counts_what_the_person_changed():
    def step(window, action="tap", element_id="a", confidence=0.95, needs_review=False):
        return {"window": window, "action": action, "element_id": element_id, "confidence": confidence,
                "needs_review": needs_review}  # fmt: skip

    proposed = [step(0), step(1), step(2, confidence=0.6), step(3), step(4, "scroll", None), step(5, "none", None), step(6)]
    reviewed = [
        step(0),
        step(1, element_id="b"),  # wrong element, and the AI was sure
        step(2, "type"),  # wrong action
        step(4, "scroll", None),  # window 3 was deleted: nothing happened there
        step(5, "none", None),
        step(6, needs_review=True),  # nobody looked at it, so it proves nothing
        step(None),  # added by the person
    ]
    assert score(proposed, reviewed) == {
        "steps": 5, "action": 3, "targets": 3, "element": 2, "confident": 4, "confident_wrong": 2, "missed": 1, "unconfirmed": 1,
    }  # fmt: skip
