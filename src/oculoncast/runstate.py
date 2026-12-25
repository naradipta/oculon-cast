from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class RunState:
    run_id: str
    app: str
    platform: str
    input_video: str
    stage: str = "uploaded"
    created_at: str = field(default_factory=lambda: _utc_now())
    updated_at: str = field(default_factory=lambda: _utc_now())
    stages_completed: list[str] = field(default_factory=lambda: ["upload"])
    cost: dict[str, Any] = field(default_factory=lambda: {"total_usd": 0.0, "by_stage": {}, "tokens": {"input": 0, "cached_input": 0, "output": 0}})
    counts: dict[str, int] = field(default_factory=lambda: {"frames": 0, "windows": 0, "flagged": 0})

    def save(self, run_dir: Path) -> None:
        run_dir.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        (run_dir / "run.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, run_dir: Path) -> "RunState":
        payload = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        return cls(**payload)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def create_run_state(app: str, platform: str, input_video: Path, workspace_root: Path) -> tuple[Path, RunState]:
    video_name = input_video.name
    base_run_id = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d_%H%M%S')}_{app}"
    run_id = base_run_id
    suffix = 1
    while (workspace_root / "runs" / run_id).exists():
        suffix += 1
        run_id = f"{base_run_id}-{suffix}"
    run_dir = workspace_root / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "input").mkdir(parents=True, exist_ok=True)
    input_video.replace(run_dir / "input" / video_name)

    state = RunState(
        run_id=run_id,
        app=app,
        platform=platform,
        input_video=f"input/{video_name}",
        stage="uploaded",
    )
    state.save(run_dir)
    return run_dir, state


def list_runs(workspace_root: Path) -> list[Path]:
    runs_dir = workspace_root / "runs"
    if not runs_dir.exists():
        return []
    return sorted(path for path in runs_dir.iterdir() if path.is_dir() and (path / "run.json").exists())
