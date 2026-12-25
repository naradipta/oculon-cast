from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from .evaluate import score, summary
from .llm import Claude
from .locators import is_strong
from .pipeline import GATES, PROPOSED, RERUN, REVIEWED, Run, advance, rewind
from .registry import Registry
from .runstate import OcastError, RunState, check_app_name, create_run, list_runs, read_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ocast", description="Turn a screen recording into a Playwright test.")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="start with a new recording")
    run.add_argument("video", type=Path)
    run.add_argument("--app", required=True, help="recordings of the same app share one registry")
    run.add_argument("--url", help="address the test starts at")

    resume = commands.add_parser("resume", help="continue after a gate or a failure")
    resume.add_argument("run_id")
    resume.add_argument("--accept-proposed", action="store_true", help="keep the proposed widget names at Gate A")

    rerun = commands.add_parser("rerun", help="repeat a run from one stage on")
    rerun.add_argument("run_id")
    rerun.add_argument("--from", dest="stage", required=True, choices=RERUN)

    commands.add_parser("status", help="where a run is").add_argument("run_id")
    commands.add_parser("list", help="all runs")

    registry = commands.add_parser("registry", help="the named screens and widgets").add_subparsers(required=True)
    registry.add_parser("show").add_argument("--app", required=True)

    evaluate = commands.add_parser("eval", help="how often the AI was right, from the steps reviewed at Gate B")
    evaluate.add_argument("run_id", nargs="*", help="default: every reviewed run")
    return parser


def main(argv: list[str] | None = None, *, send=None, workspace: Path | None = None) -> int:
    args, workspace = build_parser().parse_args(argv), workspace or Path.cwd()
    try:
        _dispatch(args, send, workspace)
    except OcastError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


def _dispatch(args: argparse.Namespace, send, workspace: Path) -> None:
    if args.command == "list":
        for run_dir in list_runs(workspace):
            try:
                state = RunState.load(run_dir)
                print(f"{state.run_id}  {state.stage}  {state.app}")
            except OcastError as exc:
                print(exc)
    elif args.command == "registry":
        _show_registry(Registry.load(workspace / "registry" / check_app_name(args.app)))
    elif args.command == "eval":
        _evaluate(workspace, args.run_id)
    elif args.command == "run":
        if not args.video.is_file():
            raise OcastError(f"video not found: {args.video}")
        run_dir, _ = create_run(app=args.app, video=args.video, workspace=workspace, start_url=args.url)
        run = _open(workspace, run_dir.name, send)
        print(f"Run {run.state.run_id}")
        _advance(run)
    else:
        run = _open(workspace, args.run_id, send)
        if args.command == "status":
            _show(run)
            return
        if args.command == "rerun":
            rewind(run, args.stage)
        run.accept_proposed = getattr(args, "accept_proposed", False)
        _advance(run, through_gate=True)


def _open(workspace: Path, run_id: str, send) -> Run:
    run_dir = workspace / "runs" / run_id
    if not (run_dir / "run.json").is_file():
        raise OcastError(f"run not found: {run_id}. `ocast list` shows all runs")
    state = RunState.load(run_dir)
    claude = Claude(state, run_dir / "cache", send)
    return Run(run_dir, state, Registry.load(workspace / "registry" / state.app), claude)


def _advance(run: Run, *, through_gate: bool = False) -> None:
    advance(run, through_gate=through_gate)
    _show(run)


def _show(run: Run) -> None:
    state = run.state
    print(f"Stage: {state.stage}  ({sum(state.usage['questions'].values())} questions to Claude so far)")
    if state.error:
        print(f"Last error: {state.error}")
    if state.stage in GATES:
        print(f"{GATES[state.stage]}\nThen: ocast resume {state.run_id}\nFolder: {run.dir}")
    elif state.stage == "done":
        print(f"Test:   {run.spec}\nReport: {run.dir / 'report.md'}")


def _show_registry(registry: Registry) -> None:
    for screen in registry.screens.values():
        print(f"{screen.screen}  {screen.url or ''}")
        for element in registry.on_screen(screen.screen):
            mark = " " if element.locator and is_strong(element.locator) else "!"
            print(f"  {mark} {element.element_id}  {element.locator or '(no locator)'}")
    print(f"{len(registry.screens)} screens, {len(registry.elements)} elements. ! = no locator, or one that breaks easily")


def _evaluate(workspace: Path, run_ids: list[str]) -> None:
    folders = [workspace / "runs" / run_id for run_id in run_ids] or list_runs(workspace)
    reviewed = [folder for folder in folders if (folder / REVIEWED).is_file()]
    if not reviewed:
        raise OcastError("no reviewed runs to measure. Finish Gate B of a run first")
    total: Counter = Counter()
    for folder in reviewed:
        total.update(score(read_json(folder / PROPOSED), read_json(folder / REVIEWED)))
    print(f"{len(reviewed)} reviewed runs\n{summary(total)}")


if __name__ == "__main__":
    raise SystemExit(main())
