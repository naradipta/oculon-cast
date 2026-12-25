from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

from oculoncast.geometry import FrameGeometry, prepare_frame


def test_matching_aspect_ratio_has_no_padding():
    geometry = FrameGeometry.for_size(2560, 1600)
    assert (geometry.pad_x, geometry.pad_y) == (0, 0)
    assert geometry.to_native(640, 400) == (1280, 800)


def test_portrait_phone_is_padded_left_and_right():
    geometry = FrameGeometry.for_size(1080, 2400)
    assert geometry.scaled_height == 800
    assert geometry.scaled_width == 360
    assert geometry.pad_x == 460
    assert geometry.pad_y == 0


@pytest.mark.parametrize("size", [(1080, 2400), (1920, 1080), (1280, 800), (750, 1334), (320, 240)])
def test_native_points_survive_the_round_trip(size):
    geometry = FrameGeometry.for_size(*size)
    for fx, fy in [(0.0, 0.0), (0.31, 0.77), (0.5, 0.5), (0.98, 0.02)]:
        x, y = fx * (size[0] - 1), fy * (size[1] - 1)
        back = geometry.to_native(*geometry.to_canvas(x, y))
        assert back == (pytest.approx(x, abs=1), pytest.approx(y, abs=1))


def test_points_in_the_padding_clamp_to_the_frame():
    geometry = FrameGeometry.for_size(1080, 2400)
    assert geometry.to_native(0, 400)[0] == 0
    assert geometry.to_native(1279, 400)[0] == 1079


def test_region_maps_to_a_native_pixel_box():
    geometry = FrameGeometry.for_size(1080, 2400)
    # the middle 180x400 canvas pixels
    box = geometry.region_to_native_box((550 / 1280, 200 / 800, 730 / 1280, 600 / 800))
    assert box == (270, 600, 810, 1800)


def test_region_box_is_never_empty():
    geometry = FrameGeometry.for_size(1280, 800)
    left, top, right, bottom = geometry.region_to_native_box((0.999, 0.999, 1.4, 1.4))
    assert right > left and bottom > top
    assert right <= 1280 and bottom <= 800


def test_prepare_frame_sends_exactly_the_canvas(make_frame):
    prepared = prepare_frame(make_frame(size=(1080, 2400), color=(255, 0, 0)))
    image = Image.open(io.BytesIO(base64.b64decode(prepared.block["source"]["data"])))
    assert image.size == (1280, 800)
    assert image.getpixel((640, 400)) == (255, 0, 0)
    assert image.getpixel((10, 400)) == (0, 0, 0)
    assert prepared.block["source"]["media_type"] == "image/png"
