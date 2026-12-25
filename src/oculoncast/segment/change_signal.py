from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops

_THUMB_WIDTH = 128
_THUMB_HEIGHT = 80  # matches the 1280x800 canvas aspect ratio, downsampled for cheap diffing
_DIFF_THRESHOLD = 24  # 0-255 per-pixel grayscale delta counted as "changed" for the bbox


@dataclass
class FrameDiff:
    magnitude: float  # mean abs diff over the frame, normalized to [0, 1]
    region: tuple[float, float, float, float] | None  # normalized [x0, y0, x1, y1]; None if nothing crossed the threshold


def compute_change_signal(frame_paths: list[Path]) -> list[FrameDiff]:
    """diffs[k] describes the delta between frame k and frame k+1, so len(diffs) == len(frame_paths) - 1."""
    if len(frame_paths) < 2:
        return []

    diffs: list[FrameDiff] = []
    prev_thumb = _thumbnail(frame_paths[0])
    for path in frame_paths[1:]:
        curr_thumb = _thumbnail(path)
        diffs.append(_diff(prev_thumb, curr_thumb))
        prev_thumb = curr_thumb
    return diffs


def _thumbnail(path: Path) -> Image.Image:
    with Image.open(path) as img:
        return img.convert("L").resize((_THUMB_WIDTH, _THUMB_HEIGHT))


def _diff(prev: Image.Image, curr: Image.Image) -> FrameDiff:
    delta = ImageChops.difference(prev, curr)

    histogram = delta.histogram()
    total_pixels = _THUMB_WIDTH * _THUMB_HEIGHT
    weighted_sum = sum(value * count for value, count in enumerate(histogram))
    magnitude = weighted_sum / (total_pixels * 255)

    mask = delta.point(lambda value: 255 if value >= _DIFF_THRESHOLD else 0)
    bbox = mask.getbbox()
    if bbox is None:
        return FrameDiff(magnitude=magnitude, region=None)

    x0, y0, x1, y1 = bbox
    region = (x0 / _THUMB_WIDTH, y0 / _THUMB_HEIGHT, x1 / _THUMB_WIDTH, y1 / _THUMB_HEIGHT)
    return FrameDiff(magnitude=magnitude, region=region)
