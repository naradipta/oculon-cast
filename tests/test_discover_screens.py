from __future__ import annotations

from pathlib import Path

from oculoncast.discover.screens import select_candidate_frames


def _window(index, frame_before, frame_after):
    return {
        "index": index,
        "frame_range": [0, 0],
        "type": "discrete",
        "frame_before": f"frames/{frame_before:06d}.png",
        "frame_after": f"frames/{frame_after:06d}.png",
        "change_magnitude": 0.5,
    }


def test_no_windows_produces_no_frames(tmp_path: Path):
    assert select_candidate_frames([], tmp_path) == []


def test_picks_first_frame_before_and_every_frame_after(tmp_path: Path):
    windows = [_window(0, 4, 6), _window(1, 10, 15)]

    frames = select_candidate_frames(windows, tmp_path)

    assert frames == [
        tmp_path / "frames/000004.png",
        tmp_path / "frames/000006.png",
        tmp_path / "frames/000015.png",
    ]


def test_deduplicates_repeated_frame_paths(tmp_path: Path):
    # frame_after of window 0 happens to equal frame_before of window 0 (edge case)
    windows = [_window(0, 4, 4)]

    frames = select_candidate_frames(windows, tmp_path)

    assert frames == [tmp_path / "frames/000004.png"]


def test_windows_processed_in_index_order_regardless_of_input_order(tmp_path: Path):
    windows = [_window(1, 10, 15), _window(0, 4, 6)]

    frames = select_candidate_frames(windows, tmp_path)

    assert frames[0] == tmp_path / "frames/000004.png"
