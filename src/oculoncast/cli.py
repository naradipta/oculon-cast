from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import llm
from .discover import ManifestValidationError, import_labeled_widgets, run_discover
from .discover.client import build_client
from .runstate import create_run_state, list_runs, RunState
from .segment import FfmpegNotFoundError, FrameExtractionError, run_segment


def _registry_dir(workspace_root: Path, app: str) -> Path:
    return workspace_root / "registry" / app


def _run_discover_stage(
    run_dir: Path, state: RunState, workspace_root: Path, *, force: bool = False
) -> tuple[RunState, int]:
    registry_dir = _registry_dir(workspace_root, state.app)
    manifest_exists = (registry_dir / "elements_manifest.json").exists()

    if manifest_exists and not force:
        print(f"Registry already covers app '{state.app}'; skipping widget discovery.")
        print(f"Stage: {state.stage}")
        return state, 0

    try:
        client = build_client()
        state = run_discover(run_dir, state, registry_dir, client, force=force)
    except llm.ToolCallError as exc:
        state.stage = "failed"
        state.save(run_dir)
        print(f"error: discover stage failed: {exc}", file=sys.stderr)
        return state, 2

    if state.stage == "awaiting_labels":
        print(f"Discovered widget candidates -> {run_dir / 'gate_a' / 'widgets.html'}")
        print(
            f"Label widgets in a browser, drop widgets.labeled.json into {run_dir / 'gate_a'}, "
            f"then run: ocast resume {state.run_id}"
        )
    print(f"Stage: {state.stage}")
    return state, 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ocast")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Start a new run")
    run_parser.add_argument("video", help="Path to video file to ingest")
    run_parser.add_argument("--app", required=True, help="App name")
    run_parser.add_argument("--platform", required=True, choices=["web", "mobile"], help="Target platform")

    status_parser = subparsers.add_parser("status", help="Show current stage for a run")
    status_parser.add_argument("run_id", help="Run identifier")

    resume_parser = subparsers.add_parser("resume", help="Resume a run from disk")
    resume_parser.add_argument("run_id", help="Run identifier")

    list_parser = subparsers.add_parser("list", help="List runs")

    registry_show = subparsers.add_parser("registry", help="Registry commands")
    registry_sub = registry_show.add_subparsers(dest="registry_command", required=True)
    registry_show_parser = registry_sub.add_parser("show", help="Inspect a compiled registry")
    registry_show_parser.add_argument("--app", required=True, help="App name")

    rerun_parser = subparsers.add_parser("rerun", help="Re-run a stage")
    rerun_parser.add_argument("run_id", help="Run identifier")
    rerun_parser.add_argument(
        "--from",
        dest="stage",
        required=True,
        choices=["segment", "discover", "ground", "assert", "generate"],
        help="Stage to rerun",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    workspace_root = Path.cwd()

    if args.command == "run":
        video_path = Path(args.video)
        if not video_path.exists():
            print(f"error: video not found: {video_path}", file=sys.stderr)
            return 2

        run_dir, state = create_run_state(app=args.app, platform=args.platform, input_video=video_path, workspace_root=workspace_root)
        print(f"Created run {state.run_id} in {run_dir}")

        try:
            state = run_segment(run_dir, state)
        except (FfmpegNotFoundError, FrameExtractionError) as exc:
            state.stage = "failed"
            state.save(run_dir)
            print(f"error: segment stage failed: {exc}", file=sys.stderr)
            return 2

        print(f"Segmented: {state.counts['frames']} frames, {state.counts['windows']} windows")

        state, code = _run_discover_stage(run_dir, state, workspace_root)
        return code

    if args.command == "status":
        run_dir = workspace_root / "runs" / args.run_id
        if not (run_dir / "run.json").exists():
            print(f"error: run not found: {args.run_id}", file=sys.stderr)
            return 2
        state = RunState.load(run_dir)
        print(f"{state.run_id}: stage={state.stage}")
        return 0

    if args.command == "resume":
        run_dir = workspace_root / "runs" / args.run_id
        if not (run_dir / "run.json").exists():
            print(f"error: run not found: {args.run_id}", file=sys.stderr)
            return 2
        state = RunState.load(run_dir)

        if state.stage == "awaiting_labels":
            labeled_path = run_dir / "gate_a" / "widgets.labeled.json"
            if not labeled_path.exists():
                print(
                    f"Still waiting on Gate A: label widgets at {run_dir / 'gate_a' / 'widgets.html'} "
                    f"and drop widgets.labeled.json back into {run_dir / 'gate_a'}."
                )
                return 0

            registry_dir = _registry_dir(workspace_root, state.app)
            try:
                result = import_labeled_widgets(run_dir, registry_dir)
            except ManifestValidationError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2

            state.stage = "labels_imported"
            if "gate_a" not in state.stages_completed:
                state.stages_completed.append("gate_a")
            state.save(run_dir)
            print(
                f"Imported {result.added} new widgets ({result.skipped_duplicate} already in registry) "
                f"-> {registry_dir / 'elements_manifest.json'}"
            )
            print(f"Stage: {state.stage}")
            return 0

        print(f"Resuming {state.run_id} from stage {state.stage}")
        return 0

    if args.command == "list":
        runs = list_runs(workspace_root)
        if not runs:
            print("No runs found.")
            return 0
        for run_dir in runs:
            state = RunState.load(run_dir)
            print(f"{state.run_id}  {state.stage}  {state.app}  {state.platform}")
        return 0

    if args.command == "registry":
        print(f"registry show for app={args.app}")
        return 0

    if args.command == "rerun":
        run_dir = workspace_root / "runs" / args.run_id
        if not (run_dir / "run.json").exists():
            print(f"error: run not found: {args.run_id}", file=sys.stderr)
            return 2
        state = RunState.load(run_dir)

        if args.stage == "segment":
            try:
                state = run_segment(run_dir, state)
            except (FfmpegNotFoundError, FrameExtractionError) as exc:
                state.stage = "failed"
                state.save(run_dir)
                print(f"error: segment stage failed: {exc}", file=sys.stderr)
                return 2
            print(f"Segmented: {state.counts['frames']} frames, {state.counts['windows']} windows")
            print(f"Stage: {state.stage}")
            return 0

        if args.stage == "discover":
            state, code = _run_discover_stage(run_dir, state, workspace_root, force=True)
            return code

        print(f"error: unsupported --from stage: {args.stage}", file=sys.stderr)
        return 2

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
