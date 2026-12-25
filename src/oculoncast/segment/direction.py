from __future__ import annotations

from pathlib import Path

from PIL import Image

_THUMB_WIDTH = 64
_THUMB_HEIGHT = 40
_MAX_SHIFT = 16  # px in thumbnail space (~25% of frame extent)
_MIN_SHIFT_PX = 2  # below this, no dominant direction is reported


def estimate_shift_direction(before_path: Path, after_path: Path) -> str | None:
    """Best-effort scroll/swipe direction via 1D brightness-profile cross-correlation.

    Pure signal processing, not a learned model: averages brightness per row/column into
    two 1D profiles, then finds the integer shift that best aligns before -> after. The
    sign of the dominant axis' shift gives the direction content moved on screen.
    """
    before = _thumbnail(before_path)
    after = _thumbnail(after_path)

    row_before, col_before = _profiles(before)
    row_after, col_after = _profiles(after)

    vertical_shift = _best_shift(row_before, row_after)
    horizontal_shift = _best_shift(col_before, col_after)

    if abs(vertical_shift) >= abs(horizontal_shift):
        if abs(vertical_shift) < _MIN_SHIFT_PX:
            return None
        # content moved up (toward row 0) => user scrolled down through the document
        return "down" if vertical_shift < 0 else "up"

    if abs(horizontal_shift) < _MIN_SHIFT_PX:
        return None
    # content moved left (toward column 0) => a left swipe
    return "left" if horizontal_shift < 0 else "right"


def _thumbnail(path: Path) -> Image.Image:
    with Image.open(path) as img:
        return img.convert("L").resize((_THUMB_WIDTH, _THUMB_HEIGHT))


def _profiles(img: Image.Image) -> tuple[list[float], list[float]]:
    pixels = img.load()
    width, height = img.size
    rows = [sum(pixels[x, y] for x in range(width)) / width for y in range(height)]
    cols = [sum(pixels[x, y] for y in range(height)) / height for x in range(width)]
    return rows, cols


def _best_shift(before: list[float], after: list[float]) -> int:
    n = len(before)
    if _variance(before) < 1.0 or _variance(after) < 1.0:
        # flat profile: no texture on this axis, so any shift "matches" equally --
        # report no shift rather than let ties pick an arbitrary direction
        return 0

    best_shift = 0
    best_score = float("inf")
    for shift in range(-_MAX_SHIFT, _MAX_SHIFT + 1):
        score = 0.0
        overlap = 0
        for i in range(n):
            j = i + shift
            if 0 <= j < n:
                score += (before[i] - after[j]) ** 2
                overlap += 1
        if overlap < n // 2:
            continue
        score /= overlap
        if score < best_score:
            best_score = score
            best_shift = shift
    return best_shift


def _variance(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)
