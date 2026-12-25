from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..runstate import OcastError


class FfmpegNotFoundError(OcastError):
    pass


class FrameExtractionError(OcastError):
    pass


def extract_frames(video: Path, out_dir: Path, fps: int) -> list[Path]:
    """Sample `video` at a fixed rate into numbered PNGs. Replaces earlier frames."""
    if shutil.which("ffmpeg") is None:
        raise FfmpegNotFoundError("ffmpeg is not on PATH; it is required to read recordings")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    command = ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", f"fps={fps}"]
    command += ["-start_number", "0", str(out_dir / "%06d.png")]
    result = subprocess.run(command, capture_output=True, text=True)
    frames = sorted(out_dir.glob("*.png"))
    if result.returncode != 0 or not frames:
        raise FrameExtractionError(f"ffmpeg could not read {video.name}: {result.stderr.strip()[-1000:]}")
    return frames
