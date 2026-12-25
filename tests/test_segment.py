from __future__ import annotations

from pathlib import Path

from PIL import Image

from oculoncast.segment.change_signal import FrameDiff, compute_change_signal
from oculoncast.segment.direction import estimate_shift_direction
from oculoncast.segment.windows import build_windows


def _diff(magnitude: float, region: tuple[float, float, float, float] | None = (0.0, 0.0, 1.0, 1.0)) -> FrameDiff:
    return FrameDiff(magnitude=magnitude, region=region)


def test_no_change_produces_no_windows():
    diffs = [_diff(0.0) for _ in range(10)]
    windows = build_windows(diffs, total_frames=11)
    assert windows == []


def test_single_tap_is_one_discrete_window():
    # frames 0-4 stable, frame 5 changes, frames 6-9 stable again
    diffs = [_diff(0.0)] * 4 + [_diff(0.5)] + [_diff(0.0)] * 5
    windows = build_windows(diffs, total_frames=11)

    assert len(windows) == 1
    w = windows[0]
    assert w.type == "discrete"
    assert w.frame_range == (5, 5)
    assert w.frame_before == 4
    assert w.frame_after == 6
    assert w.diff_region == (0.0, 0.0, 1.0, 1.0)
    assert w.direction is None


def test_scroll_collapses_to_one_continuous_window():
    # a long run of changed frames = one scroll, not N fake taps
    diffs = [_diff(0.0)] * 3 + [_diff(0.4)] * 20 + [_diff(0.0)] * 5
    windows = build_windows(diffs, total_frames=29)

    assert len(windows) == 1
    w = windows[0]
    assert w.type == "continuous"
    assert w.frame_range == (4, 23)
    assert w.diff_region is None


def test_brief_noise_gap_does_not_split_one_gesture():
    # a single unchanged frame inside a gesture (below min_gap_frames=3) must not
    # fracture it into two windows
    diffs = [_diff(0.0)] * 3 + [_diff(0.5)] * 3 + [_diff(0.0)] + [_diff(0.5)] * 3 + [_diff(0.0)] * 5
    windows = build_windows(diffs, total_frames=16)

    assert len(windows) == 1


def test_two_separate_taps_stay_separate():
    diffs = (
        [_diff(0.0)] * 3
        + [_diff(0.5)] * 2
        + [_diff(0.0)] * 5  # gap well above min_gap_frames=3
        + [_diff(0.5)] * 2
        + [_diff(0.0)] * 3
    )
    windows = build_windows(diffs, total_frames=len(diffs) + 1)

    assert len(windows) == 2
    assert windows[0].index == 0
    assert windows[1].index == 1


def test_no_visual_change_action_is_not_silently_dropped_by_dedup():
    # a tap with zero pixel diff (disabled button) simply produces no window --
    # this test documents that build_windows never fabricates one from nothing,
    # the caller (action log) is responsible for not assuming 1:1 frame:action.
    diffs = [_diff(0.0) for _ in range(10)]
    windows = build_windows(diffs, total_frames=11)
    assert windows == []


def test_window_never_ends_past_last_frame_when_video_ends_mid_gesture():
    diffs = [_diff(0.0)] * 3 + [_diff(0.5)] * 5
    windows = build_windows(diffs, total_frames=9)  # last frame (8) still "changed"

    assert len(windows) == 1
    assert windows[0].frame_after == 8


def test_to_dict_matches_schema_shape():
    diffs = [_diff(0.0)] * 4 + [_diff(0.5)] + [_diff(0.0)] * 5
    windows = build_windows(diffs, total_frames=11)
    payload = windows[0].to_dict()

    assert payload["frame_before"] == "frames/000004.png"
    assert payload["frame_after"] == "frames/000006.png"
    assert payload["frame_range"] == [5, 5]
    assert "direction" not in payload
    assert payload["diff_region"] == [0.0, 0.0, 1.0, 1.0]


def test_compute_change_signal_flags_a_real_pixel_change(tmp_path: Path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    Image.new("RGB", (40, 40), color=(0, 0, 0)).save(a)
    Image.new("RGB", (40, 40), color=(255, 255, 255)).save(b)

    diffs = compute_change_signal([a, b])

    assert len(diffs) == 1
    assert diffs[0].magnitude > 0.9
    assert diffs[0].region == (0.0, 0.0, 1.0, 1.0)


def test_compute_change_signal_identical_frames_have_zero_magnitude(tmp_path: Path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    Image.new("RGB", (40, 40), color=(10, 20, 30)).save(a)
    Image.new("RGB", (40, 40), color=(10, 20, 30)).save(b)

    diffs = compute_change_signal([a, b])

    assert diffs[0].magnitude == 0.0
    assert diffs[0].region is None


def test_estimate_shift_direction_detects_vertical_scroll(tmp_path: Path):
    width, height = 64, 64
    before = Image.new("L", (width, height), color=0)
    for y in range(0, height, 8):
        for x in range(width):
            before.putpixel((x, y), 255)

    # shift the striped pattern down by 8px -- simulates content moving down,
    # i.e. the user scrolling up through the document
    after = Image.new("L", (width, height), color=0)
    for y in range(0, height, 8):
        for x in range(width):
            shifted = y + 8
            if shifted < height:
                after.putpixel((x, shifted), 255)

    before_path = tmp_path / "before.png"
    after_path = tmp_path / "after.png"
    before.save(before_path)
    after.save(after_path)

    direction = estimate_shift_direction(before_path, after_path)
    assert direction == "up"
