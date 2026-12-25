"""Stage 7 and Gate C: what must be true after a step.

A recording only shows actions. Without checks the generated test would pass
on a broken app.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit

from . import config
from .geometry import prepare_frame
from .llm import Claude, ResponseError, nullable, object_schema, text_block
from .locators import guess_locator
from .registry import Element, Registry, listing
from .runstate import OcastError

VALIDATIONS = "gate_c/validations.txt"
TYPES = ("visible", "not_visible", "enabled", "text_equals", "text_contains", "count_equals", "url_matches")
_WITH_VALUE = ("text_equals", "text_contains", "count_equals", "url_matches")
_LINE = re.compile(r"@step\s+(\d+)\s+(\S.*)")

SYSTEM = """\
You turn one sentence about an app into checks for an automated test. You get the sentence,
the step it follows, and a screenshot of the app after that step.

- checks: one or more of
  visible, not_visible, enabled: about element_id. expected is null.
  text_equals, text_contains: the text of element_id is, or contains, expected.
  count_equals: how often element_id is on the page. expected is a whole number.
  url_matches: the address contains expected. element_id is null.
- element_id: the exact id from the list below. Never invent an id.
- expected: the value from the sentence, written the way the screenshot formats that kind
  of value (150000 becomes 150.000 if the app writes prices like that). If the screenshot
  shows a different value, keep the one from the sentence: the person says what is right.
- question: null, unless the sentence fits no listed element or could mean several. Then
  leave checks empty and ask what you need to know in one sentence.
- candidates: the ids closest to what is meant, when you ask a question.

Elements:
"""

SCHEMA = object_schema(
    checks={
        "type": "array",
        "items": object_schema(
            type={"type": "string", "enum": list(TYPES)},
            element_id=nullable("string", "Id from the list"),
            expected=nullable("string", "Value to compare with"),
        ),
    },
    question=nullable("string", "What is unclear"),
    candidates={"type": "array", "items": {"type": "string"}},
)


def outcomes(steps: list[dict], states: list[dict]) -> dict[int, dict]:
    """Per step, what the app shows once it is done: the starting point of the next real step.

    The window's own last frame is not enough, because a slow response arrives later.
    """
    real = [step for step in steps if step["action"] != "none"]
    following = [{**step, "frame": step["frame_before"]} for step in real[1:]] + states[-1:]
    return {step["step"]: {k: then[k] for k in ("screen", "overlay", "frame")} for step, then in zip(real, following)}


def transition_checks(steps: list[dict], states: list[dict], registry: Registry) -> list[dict]:
    """A step that opens a screen or an overlay must do so again. No AI needed."""
    checks = []
    for number, then in outcomes(steps, states).items():
        before = steps[number - 1]
        if then["overlay"] and then["overlay"] != before["overlay"]:
            check = _landmark(registry, then["screen"], then["overlay"])
        elif then["screen"] != before["screen"]:
            screen = registry.screens.get(then["screen"])
            path = _lasting_path(screen.url or "") if screen else ""
            check = {"type": "url_matches", "element_id": None, "expected": path} if path.strip("/") else None
            check = check or _landmark(registry, then["screen"], None)
        else:
            continue
        if check:
            checks.append({"after_step": number, "source": "auto", **check})
    return checks


def _lasting_path(url: str) -> str:
    """The path of an address, which may lack its https://. Empty if it has a number: that may be a new id each time."""
    path = urlsplit(url if "://" in url or url.startswith("/") else f"//{url}").path
    return "" if re.search(r"\d", path) else path


def _landmark(registry: Registry, screen: str, overlay: str | None) -> dict | None:
    """The element that says best where we are: a heading, else something the test can find, best a text.

    What other places show too comes last: it proves nothing. Never a picture: logos are everywhere.
    """
    elsewhere = {e.visible_text for e in registry.elements.values() if (e.screen, e.overlay) != (screen, overlay)}
    here = [e for e in registry.on_screen(screen) if e.overlay == overlay]

    def rank(element: Element) -> tuple[bool, ...]:
        heading, lost = element.role == "heading", not (element.locator or guess_locator(element, here))
        return not heading and element.visible_text in elsewhere, lost, not heading, element.role != "text"

    fixed = [e for e in here if not e.dynamic_content and e.role != "image"]
    return {"type": "visible", "element_id": min(fixed, key=rank).element_id, "expected": None} if fixed else None


def write_gate_c(run_dir: Path, steps: list[dict], automatic: list[dict], before: Sequence[dict] = ()) -> None:
    """A text file to write in. What a person wrote earlier is kept, and follows its step.

    `before` are the steps that text was written for. They may have had other numbers.
    """
    path = run_dir / VALIDATIONS
    lines = [
        "# What must be true after a step? One line each, in your own words, for example:",
        "#   @step 3  the total is 150000",
        "#",
        "# Steps:",
        *(f"#   {s['step']:>2}  {s['action']} {s['element_id'] or s['locator'] or ''}  ({s['screen']})" for s in steps),
        "#",
        "# Checked already:",
        *(f"#   after step {c['after_step']}: {c['type']} {c['element_id'] or c['expected']}" for c in automatic),
        "",
        *(_renumbered(line, before, steps) for line in _written(path)),
        "",
    ]
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _renumbered(line: str, before: Sequence[dict], steps: list[dict]) -> str:
    match = _LINE.fullmatch(line)
    if not match or not 0 < int(match[1]) <= len(before):
        return line

    def identity(step: dict) -> tuple:  # steps added by a person have no window
        return (step["window"],) if step["window"] is not None else (step["action"], step["element_id"], step["locator"])

    old = identity(before[int(match[1]) - 1])
    number = next((step["step"] for step in steps if identity(step) == old), "?")  # `?` is asked about later
    return f"@step {number} {match[2]}"


def _written(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]


def read_validations(
    run_dir: Path, steps: list[dict], states: list[dict], registry: Registry, claude: Claude
) -> list[dict]:
    """Every line of validations.txt as checks. Asks back instead of guessing."""
    after, checks, problems = outcomes(steps, states), [], []
    for line in _written(run_dir / VALIDATIONS):
        match = _LINE.fullmatch(line)
        if not match or int(match[1]) not in after:
            problems.append(f"{line!r}: start with @step and the number of a step that does something")
            continue
        number, sentence = int(match[1]), match[2]
        try:
            answer = _ask(run_dir, steps[number - 1], after[number], sentence, registry, claude)
        except ResponseError as exc:
            problems.append(f"{sentence!r}: {exc}")
            continue
        if answer["question"]:
            hint = f" Closest: {', '.join(answer['candidates'])}." if answer["candidates"] else ""
            problems.append(f"{sentence!r}: {answer['question']}{hint}")
        checks += [{"after_step": number, "source": sentence, **check} for check in answer["checks"]]
    if problems:
        raise OcastError(f"{run_dir / VALIDATIONS} needs an answer:\n" + "\n".join(f"  - {p}" for p in problems))
    return checks


def _ask(run_dir: Path, step: dict, then: dict, sentence: str, registry: Registry, claude: Claude) -> dict:
    def parse(output: dict) -> dict:
        if bool(output["checks"]) == bool(output["question"]):
            raise ValueError("needs either checks or a question")
        for check in output["checks"]:
            if check["type"] != "url_matches" and check["element_id"] not in registry.elements:
                raise ValueError(f"unknown element {check['element_id']}")
            if check["type"] in _WITH_VALUE and not check["expected"]:
                raise ValueError(f"{check['type']} without a value")
            if check["type"] == "count_equals":
                int(check["expected"])
        return output

    action = f"{step['action']} {step['element_id'] or ''}".strip()
    question = f"After step {step['step']} ({action}) the app shows {then['screen']}.\nSentence: {sentence}"
    return claude.ask(
        stage="checks",
        route=config.CHECKS,
        system=SYSTEM + listing(list(registry.elements.values())),
        content=[prepare_frame(run_dir / then["frame"]).block, text_block(question)],
        schema=SCHEMA,
        parse=parse,
    )
