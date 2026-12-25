"""What changed between consecutive frames.

The signal is a count of changed pixels, not an average over the frame. One
typed character changes a few pixels out of a million: an average hides it,
a count does not. Small parts of the screen that never stop changing, such as
a spinner or an animated logo, are left out: nobody acted there.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .. import config
from ..geometry import Region

_WIDTH, _HEIGHT = config.SEGMENT_THUMB_WIDTH, config.SEGMENT_THUMB_HEIGHT
_BLOCK = 8  # the thumbnail is judged in squares of this many pixels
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


STILL = FrameChange(0, None)


def measure_changes(frames: list[Path]) -> list[FrameChange]:
    """`changes[k]` compares frame k with frame k + 1."""
    masks, grids = [], []
    with ThreadPoolExecutor() as pool:
        for before, after in pairwise(pool.map(_thumbnail, frames)):
            delta = ImageChops.difference(before, after)
            masks.append(_at_least(config.SEGMENT_PIXEL_DELTA, delta))
            grids.append(_at_least(config.SEGMENT_RESTLESS_DELTA, delta).reduce(_BLOCK).tobytes())
    restless = _restless(grids)
    changes = [_measure(mask, restless[index // config.SEGMENT_SAMPLE_FPS]) for index, mask in enumerate(masks)]
    return [
        STILL if change.is_change and _is_speck(before, after, change.region) else change
        for change, (before, after) in zip(changes, pairwise(frames))
    ]


def _thumbnail(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("L").resize((_WIDTH, _HEIGHT), Image.Resampling.BOX)


def _at_least(limit: int, delta: Image.Image) -> Image.Image:
    return delta.point(lambda value: 255 if value >= limit else 0)


def _restless(grids: list[bytes]) -> list[set[int]]:
    """Per second of the recording, the few blocks that change most of the time for several seconds.

    Typing moves on and a caret blinks too slowly. A long scroll changes more than a few.
    """
    fps, length = config.SEGMENT_SAMPLE_FPS, config.SEGMENT_RESTLESS_SECONDS
    seconds = [zip(*grids[start : start + fps]) for start in range(0, len(grids), fps)]
    busy = [
        {block for block, values in enumerate(second) if sum(map(bool, values)) >= config.SEGMENT_RESTLESS_SHARE * fps}
        for second in seconds
    ]
    restless: list[set[int]] = [set() for _ in busy]
    for start in range(len(busy) - length + 1):
        always = set.intersection(*busy[start : start + length])
        if len(always) <= config.SEGMENT_RESTLESS_MAX_AREA * len(grids[0]):
            for blocks in restless[max(start - 1, 0) : start + length + 1]:  # it began and ended within a second
                blocks |= always
    return restless


def _measure(mask: Image.Image, ignored: set[int]) -> FrameChange:
    for block in ignored:
        y, x = divmod(block, _WIDTH // _BLOCK)
        mask.paste(0, (x * _BLOCK, y * _BLOCK, (x + 1) * _BLOCK, (y + 1) * _BLOCK))
    box = mask.getbbox()
    if box is None:
        return STILL
    region = (box[0] / _WIDTH, box[1] / _HEIGHT, box[2] / _WIDTH, box[3] / _HEIGHT)
    return FrameChange(mask.histogram()[255], region)


def _is_speck(before: Path, after: Path, region: Region) -> bool:
    """Too small for an action: a blinking caret, or the end of a progress line.

    Decided on the real frames, because on a thumbnail a digit is as small as a caret.
    """
    x0, y0, x1, y1 = region
    if (x1 - x0) * (y1 - y0) > 20 * config.SEGMENT_SPECK_AREA:
        return False
    with Image.open(before) as a, Image.open(after) as b:
        width, height = a.size
        box = (round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height))
        a, b = a.convert("L").crop(box), b.convert("L").crop(box)
    left, top, right, bottom = _at_least(config.SEGMENT_PIXEL_DELTA, ImageChops.difference(a, b)).getbbox() or (0,) * 4
    return (right - left) * (bottom - top) < config.SEGMENT_SPECK_AREA * width * height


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
    changed = _at_least(config.SEGMENT_PIXEL_DELTA, ImageChops.difference(a, b))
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
