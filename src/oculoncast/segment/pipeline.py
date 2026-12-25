from __future__ import annotations

from pathlib import Path

from .. import config
from ..runstate import OcastError, RunState, write_json
from .changes import measure_changes
from .extract import extract_frames
from .windows import build_windows


def run_segment(run_dir: Path, state: RunState) -> None:
    frames = extract_frames(run_dir / state.input_video, run_dir / "frames", fps=config.SEGMENT_SAMPLE_FPS)
    windows = [window.to_dict() for window in build_windows(frames, measure_changes(frames))]
    if not windows:
        raise OcastError("nothing changes in this recording, so there is no action to find")
    write_json(
        run_dir / "windows.json",
        {"fps": config.SEGMENT_SAMPLE_FPS, "total_frames": len(frames), "windows": windows},
    )

    # Only the frames around each action are read again. The rest can be
    # gigabytes, and a rerun extracts them from the video anyway.
    used = {window[key] for window in windows for key in ("frame_before", "frame_after")}
    for frame in frames:
        if f"frames/{frame.name}" not in used:
            frame.unlink()

    state.counts["frames"] = len(frames)
    state.counts["windows"] = len(windows)
