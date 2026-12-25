"""The order of the stages. Everything a stage needs is in the run folder, so a run can stop anywhere."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

from .checks import VALIDATIONS, read_validations, transition_checks, write_gate_c
from .discover import discover
from .generate import generate
from .ground import ground
from .labels import LABELS, import_labels, write_gate_a
from .labels import PAGE as LABELS_PAGE
from .llm import Claude
from .registry import Registry
from .report import report
from .review import ACTIONS_FILE, read_review, write_gate_b
from .review import PAGE as REVIEW_PAGE
from .runstate import OcastError, RunState, archive, read_json, write_json
from .segment import run_segment

PROPOSED = "actions.proposed.json"  # what the AI said, never edited
REVIEWED = "actions.reviewed.json"  # what a person made of it; `ocast eval` compares the two


@dataclass
class Run:
    dir: Path
    state: RunState
    registry: Registry
    claude: Claude
    accept_proposed: bool = False

    @property
    def spec(self) -> Path:
        return self.dir / "output" / f"{Path(self.state.input_video).stem}.spec.ts"

    def read(self, name: str):
        return read_json(self.dir / name)

    def write(self, name: str, payload) -> None:
        write_json(self.dir / name, payload)


def _segment(run: Run) -> str:
    run_segment(run.dir, run.state)
    return "segmented"


def _discover(run: Run) -> str:
    draft = discover(run.dir, run.read("windows.json")["windows"], run.registry, run.claude)
    run.write("screens.json", draft)
    write_gate_a(run.dir, draft)
    if draft["screens"] or draft["widgets"]:
        return "awaiting_labels"
    return _import_labels(run)  # nothing new to name


def _import_labels(run: Run) -> str:
    draft = run.read("screens.json")
    run.write("states.json", import_labels(run.dir, run.registry, draft, accept_proposed=run.accept_proposed))
    return "labeled"


def _ground(run: Run) -> str:
    steps = ground(run.dir, run.read("windows.json"), run.read("states.json"), run.registry, run.claude)
    run.write(PROPOSED, steps)
    write_gate_b(run.dir, steps, run.registry)
    run.state.counts["flagged"] = sum(step["needs_review"] for step in steps)
    return "awaiting_review"


def _import_review(run: Run) -> str:
    states = run.read("states.json")
    steps = read_review(run.dir, run.registry, run.read(PROPOSED), states[-1])
    before = run.read(REVIEWED) if (run.dir / REVIEWED).exists() else []
    archive(run.dir / REVIEWED)
    run.write(REVIEWED, steps)
    write_gate_c(run.dir, steps, transition_checks(steps, states, run.registry), before)
    return "awaiting_validation"


def _import_validations(run: Run) -> str:
    steps, states = run.read(REVIEWED), run.read("states.json")
    asked = read_validations(run.dir, steps, states, run.registry, run.claude)
    checks = {}  # by content, because a person may ask for what is checked already
    for check in transition_checks(steps, states, run.registry) + asked:
        checks.setdefault(tuple(check[key] for key in ("after_step", "type", "element_id", "expected")), check)
    run.write("assertions.json", list(checks.values()))
    return "validated"


def _generate(run: Run) -> str:
    steps, checks, title = run.read(REVIEWED), run.read("assertions.json"), Path(run.state.input_video).stem
    with Image.open(run.dir / steps[0]["frame_before"]) as frame:
        viewport = frame.size
    code, notes = generate(
        steps, checks, run.registry, title=title, start_url=run.state.start_url, viewport=viewport
    )  # fmt: skip
    spec = run.spec
    spec.parent.mkdir(exist_ok=True)
    if spec.exists() and spec.read_text(encoding="utf-8") != code:
        archive(spec)  # someone may have written the missing lines into it
    spec.write_text(code, encoding="utf-8")
    (run.dir / "report.md").write_text(report(run.state, spec.name, steps, checks, notes), encoding="utf-8")
    return "done"


# What to do next, by the stage a run is in. A step returns the stage it leaves the run in.
STAGES: dict[str, Callable[[Run], str]] = {
    "uploaded": _segment,
    "segmented": _discover,
    "awaiting_labels": _import_labels,
    "labeled": _ground,
    "awaiting_review": _import_review,
    "awaiting_validation": _import_validations,
    "validated": _generate,
}
GATES = {
    "awaiting_labels": f"Name the widgets in {LABELS_PAGE}, save the file as {LABELS}.",
    "awaiting_review": f"Check the steps in {REVIEW_PAGE}, save the file as {ACTIONS_FILE}.",
    "awaiting_validation": f"Write what must be true in {VALIDATIONS}. Leave it as it is to add nothing.",
}
RERUN = {
    "segment": "uploaded",
    "discover": "segmented",
    "ground": "labeled",
    "review": "awaiting_review",
    "assert": "awaiting_validation",
    "generate": "validated",
}


def advance(run: Run, *, through_gate: bool = False) -> None:
    """Work until a person is needed or the run is done. `through_gate` says the person is finished."""
    while step := STAGES.get(run.state.stage):
        if run.state.stage in GATES and not through_gate:
            return
        through_gate = False
        try:
            run.state.stage = step(run)
            run.state.error = None
        except OcastError as exc:
            run.state.error = str(exc)
            raise
        finally:
            run.state.save(run.dir)  # also keeps the usage of a stage that failed


def rewind(run: Run, name: str) -> None:
    """Go back to just before a stage that has run already."""
    order = [*STAGES, "done"]
    if order.index(RERUN[name]) > order.index(run.state.stage):
        raise OcastError(f"{run.state.run_id} is at {run.state.stage} and has not reached {name} yet")
    run.state.stage = RERUN[name]
