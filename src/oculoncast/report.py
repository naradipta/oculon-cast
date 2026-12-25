"""Stage 9: what was made, what needs a look, and how much of the Claude plan it took."""

from __future__ import annotations

from .generate import environment
from .runstate import RunState


def report(state: RunState, spec: str, steps: list[dict], checks: list[dict], notes: list[str]) -> str:
    done = [step for step in steps if step["action"] != "none"]
    variables = "".join(f"{name}=... " for name in environment(steps))
    usage = state.usage
    lines = [
        f"# {state.run_id}",
        "",
        f"{len(done)} steps and {len(checks)} checks in `{spec}`.",
        "",
        "Run it in a project with Playwright Test:",
        "",
        f"    {variables}npx playwright test {spec}",
        "",
    ]
    if not checks:
        lines += ["**This test checks nothing.** It passes as long as every element can be operated,",
                  "even if the app shows wrong results. Add lines to gate_c/validations.txt.", ""]  # fmt: skip
    lines += [f"## To review ({len(notes)})", "", *(f"- {note}" for note in notes)]
    if any("locator" in note for note in notes):
        lines += ["", f"Put real locators in registry/{state.app}/registry.json, then run",
                  f"`ocast rerun {state.run_id} --from generate`. That asks Claude nothing."]  # fmt: skip
    lines += [
        "",
        f"## Questions to Claude: {sum(usage['questions'].values())}",
        "",
        "Free, but they count toward the limits of your Claude plan.",
        "",
        *(f"- {stage}: {count}" for stage, count in usage["questions"].items()),
        f"- tokens: {usage['input_tokens']} in, {usage['output_tokens']} out",
        "",
    ]
    return "\n".join(lines)
