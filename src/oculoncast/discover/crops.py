from __future__ import annotations

from pathlib import Path

from PIL import Image

Region = tuple[float, float, float, float]


def crop_candidate(frame_path: Path, bbox: Region, out_path: Path) -> None:
    """Crop a normalized [x0, y0, x1, y1] bbox out of `frame_path` and save to
    `out_path`. Coordinates are clamped to the image bounds since model output
    is approximate and can drift slightly outside [0, 1]."""
    with Image.open(frame_path) as image:
        width, height = image.size
        x0, y0, x1, y1 = bbox
        left = max(0, min(width, round(x0 * width)))
        top = max(0, min(height, round(y0 * height)))
        right = max(left + 1, min(width, round(x1 * width)))
        bottom = max(top + 1, min(height, round(y1 * height)))

        out_path.parent.mkdir(parents=True, exist_ok=True)
        image.crop((left, top, right, bottom)).save(out_path)
