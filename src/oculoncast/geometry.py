"""The 1280x800 canvas: letterboxing in, exact coordinates out."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .config import CANVAS_HEIGHT, CANVAS_WIDTH

Region = tuple[float, float, float, float]  # normalized canvas [x0, y0, x1, y1]
Box = tuple[int, int, int, int]  # pixels [left, top, right, bottom]


@dataclass(frozen=True)
class FrameGeometry:
    native_width: int
    native_height: int
    scaled_width: int
    scaled_height: int
    pad_x: int
    pad_y: int

    @classmethod
    def for_size(cls, width: int, height: int) -> FrameGeometry:
        scale = min(CANVAS_WIDTH / width, CANVAS_HEIGHT / height)
        scaled_width = max(1, round(width * scale))
        scaled_height = max(1, round(height * scale))
        return cls(
            native_width=width,
            native_height=height,
            scaled_width=scaled_width,
            scaled_height=scaled_height,
            pad_x=(CANVAS_WIDTH - scaled_width) // 2,
            pad_y=(CANVAS_HEIGHT - scaled_height) // 2,
        )

    def to_canvas(self, x: float, y: float) -> tuple[float, float]:
        return (
            x * self.scaled_width / self.native_width + self.pad_x,
            y * self.scaled_height / self.native_height + self.pad_y,
        )

    def to_native(self, x: float, y: float) -> tuple[int, int]:
        native_x = round((x - self.pad_x) * self.native_width / self.scaled_width)
        native_y = round((y - self.pad_y) * self.native_height / self.scaled_height)
        return (
            min(max(native_x, 0), self.native_width - 1),
            min(max(native_y, 0), self.native_height - 1),
        )

    def region_to_native_box(self, region: Region) -> Box:
        """Native pixel box for a canvas region, clamped and never empty."""

        def edge(value: float, canvas: int, pad: int, native: int, scaled: int) -> int:
            return min(max(round((value * canvas - pad) * native / scaled), 0), native)

        x0, x1 = (edge(v, CANVAS_WIDTH, self.pad_x, self.native_width, self.scaled_width) for v in region[::2])
        y0, y1 = (edge(v, CANVAS_HEIGHT, self.pad_y, self.native_height, self.scaled_height) for v in region[1::2])
        left, top = min(x0, self.native_width - 1), min(y0, self.native_height - 1)
        return left, top, max(x1, left + 1), max(y1, top + 1)


@dataclass(frozen=True)
class PreparedFrame:
    geometry: FrameGeometry
    block: dict  # Messages API image block


def image_block(image: Image.Image) -> dict:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    data = base64.standard_b64encode(buffer.getvalue()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}


def letterbox(image: Image.Image) -> tuple[Image.Image, FrameGeometry]:
    geometry = FrameGeometry.for_size(*image.size)
    scaled = image.convert("RGB").resize((geometry.scaled_width, geometry.scaled_height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT))
    canvas.paste(scaled, (geometry.pad_x, geometry.pad_y))
    return canvas, geometry


def prepare_frame(path: Path) -> PreparedFrame:
    with Image.open(path) as image:
        canvas, geometry = letterbox(image)
    return PreparedFrame(geometry=geometry, block=image_block(canvas))


def crop_region(frame: Path, region: Region, out: Path) -> None:
    """Cut a canvas region out of the native-resolution frame."""
    with Image.open(frame) as image:
        box = FrameGeometry.for_size(*image.size).region_to_native_box(region)
        out.parent.mkdir(parents=True, exist_ok=True)
        image.crop(box).save(out)
