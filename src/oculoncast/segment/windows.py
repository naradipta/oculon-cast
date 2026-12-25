"""Cluster changes into action windows. One window is one candidate action."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .. import config
from ..geometry import Region
from .changes import FrameChange, scroll_direction


@dataclass(frozen=True)
class Window:
    index: int
    frame_range: tuple[int, int]  # first and last frame that differ from the one before
    type: str  # "discrete" (tap, type) or "continuous" (scroll, swipe)
    direction: str | None
    diff_region: Region

    @property
    def frame_before(self) -> int:
        return self.frame_range[0] - 1

    @property
    def frame_after(self) -> int:
        return self.frame_range[1]

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "frame_range": list(self.frame_range),
            "type": self.type,
            "direction": self.direction,
            "frame_before": f"frames/{self.frame_before:06d}.png",
            "frame_after": f"frames/{self.frame_after:06d}.png",
            "diff_region": [round(value, 4) for value in self.diff_region],
        }


def build_windows(frames: list[Path], changes: list[FrameChange]) -> list[Window]:
    """Group changes separated by fewer than SEGMENT_SETTLE_FRAMES still frames.

    `frame_after` is the last frame that changed: nothing moved after it, so it
    already shows the settled result.
    """
    clusters: list[list[int]] = []
    for index, change in enumerate(changes, start=1):
        if not change.is_change:
            continue
        if clusters and index - clusters[-1][-1] <= config.SEGMENT_SETTLE_FRAMES:
            clusters[-1].append(index)
        else:
            clusters.append([index])

    windows: list[Window] = []
    for cluster in clusters:
        region = _union([changes[index - 1].region for index in cluster])
        if _is_caret(region):
            continue
        direction = _dominant_scroll(frames, changes, cluster)
        windows.append(
            Window(
                index=len(windows),
                frame_range=(cluster[0], cluster[-1]),
                type="continuous" if direction else "discrete",
                direction=direction,
                diff_region=region,
            )
        )
    return windows


def settled_frames(windows: list[dict]) -> list[str]:
    """The still screens around the actions.

    Frame k is the screen window k acts on; frame k + 1 is what it led to.
    """
    return [windows[0]["frame_before"], *(window["frame_after"] for window in windows)] if windows else []


def _dominant_scroll(frames: list[Path], changes: list[FrameChange], cluster: list[int]) -> str | None:
    """Compare neighbouring frames, because a long scroll leaves no overlap end to end.

    Small changes do not count: typed characters and a moving mouse pointer
    also match a shifted copy of themselves. Pairs without a direction do not
    vote, because a scroll eases out in sub-pixel steps.
    """
    large = [index for index in cluster if _area(changes[index - 1].region) >= config.SEGMENT_SCROLL_MIN_AREA]
    if len(large) < config.SEGMENT_SCROLL_MIN_FRAMES:
        return None
    votes = Counter(scroll_direction(frames[index - 1], frames[index]) for index in large)
    votes.pop(None, None)
    if not votes:
        return None
    direction, count = votes.most_common(1)[0]
    enough = count >= config.SEGMENT_SCROLL_MIN_FRAMES and count * 2 > votes.total()
    return direction if enough else None


def _area(region: Region) -> float:
    return (region[2] - region[0]) * (region[3] - region[1])


def _is_caret(region: Region) -> bool:
    return round((region[2] - region[0]) * config.SEGMENT_THUMB_WIDTH) <= config.SEGMENT_CARET_MAX_WIDTH


def _union(regions: list[Region]) -> Region:
    x0, y0, x1, y1 = zip(*regions)
    return min(x0), min(y0), max(x1), max(y1)
