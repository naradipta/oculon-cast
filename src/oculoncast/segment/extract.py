from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class FfmpegNotFoundError(RuntimeError):
    pass


class FrameExtractionError(RuntimeError):
    pass


@dataclass
class ExtractResult:
    frame_paths: list[Path]
    fps: int


def extract_frames(video_path: Path, out_dir: Path, fps: int) -> ExtractResult:
    """Sample `video_path` at a fixed fps into zero-padded PNG frames under `out_dir`.

    Re-extracting overwrites any previous frames for this run -- frames/ is owned by
    the segment stage, not a downstream stage's artifact.
    """
    if shutil.which("ffmpeg") is None:
        raise FfmpegNotFoundError("ffmpeg not found on PATH; required for segmentation")
    if not video_path.exists():
        raise FrameExtractionError(f"input video not found: {video_path}")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-vf", f"fps={fps}",
        "-start_number", "0",
        str(out_dir / "%06d.png"),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise FrameExtractionError(f"ffmpeg failed ({result.returncode}): {result.stderr[-2000:]}")

    frame_paths = sorted(out_dir.glob("*.png"))
    if not frame_paths:
        raise FrameExtractionError(f"ffmpeg produced no frames for {video_path}")

    return ExtractResult(frame_paths=frame_paths, fps=fps)
