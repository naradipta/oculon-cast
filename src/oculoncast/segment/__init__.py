from __future__ import annotations

from .change_signal import FrameDiff, compute_change_signal
from .extract import ExtractResult, FfmpegNotFoundError, FrameExtractionError, extract_frames
from .pipeline import run_segment
from .windows import Window, build_windows

__all__ = [
    "FrameDiff",
    "compute_change_signal",
    "ExtractResult",
    "FfmpegNotFoundError",
    "FrameExtractionError",
    "extract_frames",
    "run_segment",
    "Window",
    "build_windows",
]
