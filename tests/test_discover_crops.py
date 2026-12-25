from __future__ import annotations

from pathlib import Path

from PIL import Image

from oculoncast.discover.crops import crop_candidate


def test_crop_candidate_extracts_normalized_bbox(tmp_path: Path):
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (100, 200), color=(0, 0, 0)).save(frame_path)
    out_path = tmp_path / "crop.png"

    crop_candidate(frame_path, (0.1, 0.2, 0.5, 0.6), out_path)

    with Image.open(out_path) as cropped:
        assert cropped.size == (40, 80)  # (0.5-0.1)*100, (0.6-0.2)*200


def test_crop_candidate_clamps_bbox_outside_image_bounds(tmp_path: Path):
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (100, 100), color=(0, 0, 0)).save(frame_path)
    out_path = tmp_path / "crop.png"

    crop_candidate(frame_path, (0.9, 0.9, 1.2, 1.2), out_path)

    with Image.open(out_path) as cropped:
        assert cropped.size == (10, 10)


def test_crop_candidate_creates_parent_directory(tmp_path: Path):
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (50, 50), color=(0, 0, 0)).save(frame_path)
    out_path = tmp_path / "nested" / "crop.png"

    crop_candidate(frame_path, (0.0, 0.0, 1.0, 1.0), out_path)

    assert out_path.exists()
