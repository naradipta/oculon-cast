"""The run folder is the state machine: everything needed to continue is on disk."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PLATFORMS = ("web", "mobile")
_APP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def _no_cost() -> dict[str, Any]:
    return {"total_usd": 0.0, "by_stage": {}, "tokens": {"input": 0, "cached_input": 0, "output": 0}}


@dataclass
class RunState:
    run_id: str
    app: str
    platform: str
    input_video: str
    start_url: str | None = None
    stage: str = "uploaded"  # the last thing that finished, or the gate that is waiting
    error: dict[str, str] | None = None
    created_at: str = field(default_factory=lambda: utc_now())
    updated_at: str = field(default_factory=lambda: utc_now())
    stages_completed: list[str] = field(default_factory=lambda: ["upload"])
    cost: dict[str, Any] = field(default_factory=_no_cost)
    counts: dict[str, int] = field(default_factory=dict)

    def save(self, run_dir: Path) -> None:
        self.updated_at = utc_now()
        write_json(run_dir / "run.json", asdict(self))

    @classmethod
    def load(cls, run_dir: Path) -> RunState:
        return cls(**read_json(run_dir / "run.json"))

    def finish(self, run_dir: Path, name: str, stage: str) -> None:
        if name not in self.stages_completed:
            self.stages_completed.append(name)
        self.stage = stage
        self.error = None
        self.save(run_dir)

    def fail(self, run_dir: Path, name: str, message: str) -> None:
        """Record a failure without losing the position, so `resume` retries it."""
        self.error = {"stage": name, "message": message}
        self.save(run_dir)

    def add_cost(
        self, stage: str, usd: float, *, input_tokens: int, cached_input_tokens: int, output_tokens: int
    ) -> None:
        self.cost["total_usd"] = round(self.cost["total_usd"] + usd, 6)
        by_stage = self.cost["by_stage"]
        by_stage[stage] = round(by_stage.get(stage, 0.0) + usd, 6)
        tokens = self.cost["tokens"]
        tokens["input"] += input_tokens
        tokens["cached_input"] += cached_input_tokens
        tokens["output"] += output_tokens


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
        raise ValueError(f"invalid app name {app!r}: use letters, digits, '-' and '_'")
    return app


def create_run(
    *, app: str, platform: str, video: Path, workspace: Path, start_url: str | None = None
) -> tuple[Path, RunState]:
    check_app_name(app)
    base_id = f"{datetime.now(timezone.utc):%Y-%m-%d_%H%M%S}_{slugify(video.stem)}"
    run_id, suffix = base_id, 1
    while (run_dir := workspace / "runs" / run_id).exists():
        suffix += 1
        run_id = f"{base_id}-{suffix}"

    (run_dir / "input").mkdir(parents=True)
    shutil.copy2(video, run_dir / "input" / video.name)
    state = RunState(
        run_id=run_id, app=app, platform=platform, input_video=f"input/{video.name}", start_url=start_url
    )
    state.save(run_dir)
    return run_dir, state


def list_runs(workspace: Path) -> list[Path]:
    return sorted(path.parent for path in (workspace / "runs").glob("*/run.json"))
