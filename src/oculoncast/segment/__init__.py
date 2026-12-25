"""Stage 2: recording -> action windows. Signal processing only, no AI."""

from .changes import FrameChange, measure_changes, scroll_direction
from .extract import FfmpegNotFoundError, FrameExtractionError, extract_frames
from .pipeline import run_segment
from .windows import Window, build_windows, settled_frames

__all__ = [
    "FfmpegNotFoundError",
    "FrameChange",
    "FrameExtractionError",
    "Window",
    "build_windows",
    "extract_frames",
    "measure_changes",
    "run_segment",
    "scroll_direction",
    "settled_frames",
]
