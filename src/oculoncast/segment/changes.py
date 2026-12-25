"""What changed between consecutive frames.

The signal is a count of changed pixels, not an average over the frame. One
typed character changes a few pixels out of a million: an average hides it,
a count does not.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .. import config
from ..geometry import Region

_WIDTH, _HEIGHT = config.SEGMENT_THUMB_WIDTH, config.SEGMENT_THUMB_HEIGHT
_STRIP = 64  # samples across the direction of movement
_MIN_SHIFT = 2  # pixels
_MIN_DIFFERENCE = 1.0  # mean grayscale difference


@dataclass(frozen=True)
class FrameChange:
    pixels: int  # changed thumbnail pixels
    region: Region | None  # normalized [x0, y0, x1, y1] of the native frame

    @property
    def is_change(self) -> bool:
        return self.pixels >= config.SEGMENT_MIN_CHANGED_PIXELS


def measure_changes(frames: list[Path]) -> list[FrameChange]:
    """`changes[k]` compares frame k with frame k + 1."""
    changes = []
    previous = _thumbnail(frames[0]) if frames else None
    for path in frames[1:]:
        current = _thumbnail(path)
        changes.append(_compare(previous, current))
        previous = current
    return changes


def _thumbnail(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("L").resize((_WIDTH, _HEIGHT), Image.Resampling.BOX)


def _compare(before: Image.Image, after: Image.Image) -> FrameChange:
    delta = ImageChops.difference(before, after)
    mask = delta.point(lambda value: 255 if value >= config.SEGMENT_PIXEL_DELTA else 0)
    box = mask.getbbox()
    if box is None:
        return FrameChange(0, None)
    region = (box[0] / _WIDTH, box[1] / _HEIGHT, box[2] / _WIDTH, box[3] / _HEIGHT)
    return FrameChange(mask.histogram()[255], region)


def scroll_direction(before: Path, after: Path) -> str | None:
    """Direction the user scrolled between two frames, or None if nothing slid.

    A scroll moves existing content, so the changed area matches a shifted copy
    of itself. New content (navigation, a dialog) matches no shift. Only the
    changed area counts: sticky headers and margins stay put and would hide it.
    """
    with Image.open(before) as a, Image.open(after) as b:
        a, b = a.convert("L"), b.convert("L")
    vertical, down_or_up = _best_shift(_rows(a), _rows(b)), ("down", "up")
    horizontal, left_or_right = _best_shift(_columns(a), _columns(b)), ("left", "right")
    (score, shift), names = min((vertical, down_or_up), (horizontal, left_or_right))
    if score > config.SEGMENT_SCROLL_MAX_MISMATCH:
        return None
    return names[0] if shift < 0 else names[1]


def _rows(image: Image.Image) -> Image.Image:
    """Full vertical detail, because a shift is only visible at pixel precision."""
    return image.resize((_STRIP, image.height), Image.Resampling.BOX)


def _columns(image: Image.Image) -> Image.Image:
    """The same strip for horizontal movement: columns become rows."""
    return image.resize((image.width, _STRIP), Image.Resampling.BOX).transpose(Image.Transpose.TRANSPOSE)


def _best_shift(a: Image.Image, b: Image.Image) -> tuple[float, int]:
    """(mismatch, shift) of the vertical shift of `a` that explains `b` best.

    Mismatch is relative to not shifting at all: 0 explains everything, 1 nothing.
    """
    changed = ImageChops.difference(a, b).point(lambda value: 255 if value >= config.SEGMENT_PIXEL_DELTA else 0)
    box = changed.getbbox()
    if box is None:
        return 1.0, 0
    a, b = a.crop(box), b.crop(box)
    width, height = a.size

    best = (1.0, 0)
    for shift in range(-(height // 2), height // 2 + 1):
        if abs(shift) < _MIN_SHIFT:
            continue
        top, bottom = max(shift, 0), height + min(shift, 0)
        target = b.crop((0, top, width, bottom))
        unshifted = _difference(a.crop((0, top, width, bottom)), target)
        if unshifted < _MIN_DIFFERENCE:
            continue  # nothing moved in this part, so a match proves nothing
        shifted = _difference(a.crop((0, top - shift, width, bottom - shift)), target)
        best = min(best, (shifted / unshifted, shift))
    return best


def _difference(a: Image.Image, b: Image.Image) -> float:
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]
