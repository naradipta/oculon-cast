from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import config
from .change_signal import FrameDiff
from .direction import estimate_shift_direction

Region = tuple[float, float, float, float]


@dataclass
class Window:
    index: int
    frame_range: tuple[int, int]
    type: str  # "discrete" | "continuous"
    frame_before: int
    frame_after: int
    change_magnitude: float
    diff_region: Region | None = None
    direction: str | None = None

    def to_dict(self, frames_dir_name: str = "frames") -> dict:
        payload: dict = {
            "index": self.index,
            "frame_range": list(self.frame_range),
            "type": self.type,
            "frame_before": f"{frames_dir_name}/{self.frame_before:06d}.png",
            "frame_after": f"{frames_dir_name}/{self.frame_after:06d}.png",
            "change_magnitude": round(self.change_magnitude, 4),
        }
        if self.diff_region is not None:
            payload["diff_region"] = [round(v, 4) for v in self.diff_region]
        if self.direction is not None:
            payload["direction"] = self.direction
        return payload


def build_windows(
    diffs: list[FrameDiff],
    total_frames: int,
    *,
    change_threshold: float = config.SEGMENT_CHANGE_THRESHOLD,
    min_gap_frames: int = config.SEGMENT_MIN_GAP_FRAMES,
    continuous_min_frames: int = config.SEGMENT_CONTINUOUS_MIN_FRAMES,
    frame_paths: list[Path] | None = None,
) -> list[Window]:
    """Cluster consecutive changed frames into action windows.

    `diffs[k]` is the delta between frame k and frame k+1, so a cluster of changed
    indices [start, end] brackets to frame_before=start-1, frame_after=end+1 -- the
    stable frames immediately outside the action. A cluster only closes after
    `min_gap_frames` consecutive unchanged frames, so brief noise inside a gesture
    doesn't split it into several fake windows.
    """
    windows: list[Window] = []

    cluster_start: int | None = None
    last_changed: int | None = None
    unchanged_run = 0
    cluster_magnitude = 0.0
    cluster_regions: list[Region] = []

    def close_cluster() -> None:
        nonlocal cluster_start, last_changed, cluster_magnitude, cluster_regions
        assert cluster_start is not None and last_changed is not None

        frame_before = cluster_start - 1
        frame_after = min(last_changed + 1, total_frames - 1)
        span = last_changed - cluster_start + 1
        window_type = "continuous" if span >= continuous_min_frames else "discrete"

        window = Window(
            index=len(windows),
            frame_range=(cluster_start, last_changed),
            type=window_type,
            frame_before=frame_before,
            frame_after=frame_after,
            change_magnitude=cluster_magnitude,
        )
        if window_type == "discrete":
            window.diff_region = _union_region(cluster_regions)
        elif frame_paths is not None:
            window.direction = estimate_shift_direction(frame_paths[frame_before], frame_paths[frame_after])

        windows.append(window)
        cluster_start = None
        last_changed = None
        cluster_magnitude = 0.0
        cluster_regions = []

    for k in range(1, total_frames):
        diff = diffs[k - 1]
        changed = diff.magnitude >= change_threshold

        if changed:
            if cluster_start is None:
                cluster_start = k
            last_changed = k
            unchanged_run = 0
            cluster_magnitude = max(cluster_magnitude, diff.magnitude)
            if diff.region is not None:
                cluster_regions.append(diff.region)
        elif cluster_start is not None:
            unchanged_run += 1
            if unchanged_run >= min_gap_frames:
                close_cluster()

    if cluster_start is not None:
        close_cluster()

    return windows


def _union_region(regions: list[Region]) -> Region | None:
    if not regions:
        return None
    x0 = min(r[0] for r in regions)
    y0 = min(r[1] for r in regions)
    x1 = max(r[2] for r in regions)
    y1 = max(r[3] for r in regions)
    return (x0, y0, x1, y1)
