"""The run folder is the state machine: everything needed to continue is on disk."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_APP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


class OcastError(RuntimeError):
    """A problem the user can fix. Shown as a message, without a traceback."""


def _no_usage() -> dict[str, Any]:
    return {"questions": {}, "input_tokens": 0, "output_tokens": 0}


@dataclass
class RunState:
    run_id: str
    app: str
    input_video: str
    start_url: str | None = None
    stage: str = "uploaded"  # the last thing that finished, or the gate that is waiting
    error: str | None = None  # why the next stage failed; `resume` tries it again
    created_at: str = field(default_factory=lambda: utc_now())
    updated_at: str = field(default_factory=lambda: utc_now())
    usage: dict[str, Any] = field(default_factory=_no_usage)
    counts: dict[str, int] = field(default_factory=dict)

    def save(self, run_dir: Path) -> None:
        self.updated_at = utc_now()
        write_json(run_dir / "run.json", asdict(self))

    @classmethod
    def load(cls, run_dir: Path) -> RunState:
        try:
            return cls(**read_json(run_dir / "run.json"))
        except (ValueError, TypeError) as exc:
            raise OcastError(f"{run_dir.name}: run.json is damaged or from another version ({exc})") from exc

    def add_usage(self, stage: str, usage: dict[str, Any]) -> None:
        """Nothing is billed, but every question counts toward the limits of the Claude plan."""
        self.usage["questions"][stage] = self.usage["questions"].get(stage, 0) + 1
        self.usage["input_tokens"] += sum(
            usage[kind] for kind in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        self.usage["output_tokens"] += usage["output_tokens"]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    """Write through a temporary file so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def archive(path: Path) -> Path | None:
    """Move a human-edited file aside as name.1.ext, name.2.ext, ... Never overwrites."""
    if not path.exists():
        return None
    number = 1
    while (target := path.with_name(f"{path.stem}.{number}{path.suffix}")).exists():
        number += 1
    path.rename(target)
    return target


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "run"


def check_app_name(app: str) -> str:
    if not _APP_NAME.fullmatch(app):
        raise OcastError(f"invalid app name {app!r}: use letters, digits, '-' and '_'")
    return app


def create_run(*, app: str, video: Path, workspace: Path, start_url: str | None = None) -> tuple[Path, RunState]:
    check_app_name(app)
    base_id = f"{datetime.now(timezone.utc):%Y-%m-%d_%H%M%S}_{slugify(video.stem)}"
    run_id, suffix = base_id, 1
    while (run_dir := workspace / "runs" / run_id).exists():
        suffix += 1
        run_id = f"{base_id}-{suffix}"

    (run_dir / "input").mkdir(parents=True)
    shutil.copy2(video, run_dir / "input" / video.name)
    state = RunState(run_id=run_id, app=app, input_video=f"input/{video.name}", start_url=start_url)
    state.save(run_dir)
    return run_dir, state


def list_runs(workspace: Path) -> list[Path]:
    return sorted(path.parent for path in (workspace / "runs").glob("*/run.json"))
