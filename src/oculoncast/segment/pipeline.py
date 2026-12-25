from __future__ import annotations

import json
from pathlib import Path

from .. import config
from ..runstate import RunState
from .change_signal import compute_change_signal
from .extract import extract_frames
from .windows import build_windows


def run_segment(run_dir: Path, state: RunState) -> RunState:
    """Stage 2: ffmpeg -> per-frame change signal -> action windows. No AI."""
    video_path = run_dir / state.input_video
    frames_dir = run_dir / "frames"

    extracted = extract_frames(video_path, frames_dir, fps=config.SEGMENT_SAMPLE_FPS)
    total_frames = len(extracted.frame_paths)

    diffs = compute_change_signal(extracted.frame_paths)
    windows = build_windows(diffs, total_frames, frame_paths=extracted.frame_paths)

    payload = {
        "fps": extracted.fps,
        "total_frames": total_frames,
        "windows": [w.to_dict() for w in windows],
    }
    (run_dir / "windows.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    state.stage = "segmented"
    if "segment" not in state.stages_completed:
        state.stages_completed.append("segment")
    state.counts["frames"] = total_frames
    state.counts["windows"] = len(windows)
    state.save(run_dir)
    return state
