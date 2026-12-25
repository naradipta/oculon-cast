from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from oculoncast.runstate import OcastError, create_run, read_json
from oculoncast.segment import (
    FfmpegNotFoundError,
    FrameExtractionError,
    build_windows,
    extract_frames,
    measure_changes,
    run_segment,
    scroll_direction,
    settled_frames,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def film(tmp_path):
    """Build a film from drawing functions, one per frame, and return its windows."""

    def build(*drawings):
        paths = []
        for index, draw in enumerate(drawings):
            image = Image.new("RGB", (1280, 800), "white")
            if draw:
                draw(ImageDraw.Draw(image))
            paths.append(tmp_path / f"{index:06d}.png")
            image.save(paths[-1])
        return build_windows(paths, measure_changes(paths))

    return build


def box(x0, y0, x1, y1, color="black"):
    return lambda d: d.rectangle((x0, y0, x1, y1), fill=color)


def lines(offset):
    """A page of uneven text lines, scrolled by `offset` pixels."""

    def draw(d):
        for row in range(60):
            y = row * 47 + (row * row * 13) % 29 - offset
            d.rectangle((80, y, 200 + (row * 137) % 900, y + 14), fill="black")

    return draw


BLANK = None
PAGE = box(0, 0, 1279, 799, "navy")


def test_a_still_recording_has_no_windows(film):
    assert film(*[BLANK] * 6) == []


def test_a_tap_is_bracketed_by_the_still_frames_around_it(film):
    [window] = film(*[BLANK] * 4, *[PAGE] * 6)
    assert (window.frame_before, window.frame_after) == (3, 4)
    assert window.type == "discrete"
    assert window.diff_region == (0, 0, 1, 1)


def test_ticking_a_small_checkbox_is_seen(film):
    [window] = film(*[BLANK] * 4, *[box(400, 300, 416, 316)] * 5)
    x0, y0, x1, y1 = window.diff_region
    assert x0 <= 400 / 1280 and x1 >= 416 / 1280 and y0 <= 300 / 800 and y1 >= 316 / 800


def test_typing_is_one_discrete_window(film):
    typed = [box(400, 300, 400 + 9 * n, 312) for n in range(1, 13)]
    [window] = film(*[BLANK] * 4, *typed, *[typed[-1]] * 5)
    assert window.type == "discrete"
    assert (window.frame_before, window.frame_after) == (3, 15)


def test_a_blinking_caret_is_not_an_action(film):
    caret = box(400, 300, 401, 318)
    assert film(*([BLANK] * 5 + [caret] * 5) * 3) == []


def test_one_digit_that_changes_is_an_action(film):
    """A quantity from 1 to 2 is as narrow as a caret on the thumbnail."""
    [window] = film(*[BLANK] * 4, *[box(600, 400, 607, 411)] * 5)
    assert window.frame_range == (4, 4)


def test_a_scroll_is_one_continuous_window_with_a_direction(film):
    scroll = [lines(60 * n) for n in range(1, 11)]
    [window] = film(*[lines(0)] * 4, *scroll, *[scroll[-1]] * 5)
    assert window.type == "continuous"
    assert window.direction == "down"


def test_a_slow_page_load_is_not_a_scroll(film):
    loading = [box(0, 0, 1279, 80 * n, "teal") for n in range(1, 11)]
    [window] = film(*[BLANK] * 4, *loading, *[loading[-1]] * 5)
    assert window.type == "discrete"
    assert window.direction is None


def test_a_moving_mouse_pointer_is_not_a_scroll(film):
    moves = [box(300 + 40 * n, 300, 316 + 40 * n, 324) for n in range(10)]
    [window] = film(*[moves[0]] * 4, *moves, *[moves[-1]] * 5)
    assert window.type == "discrete"


def test_a_short_pause_does_not_split_a_gesture(film):
    a, b = box(0, 0, 300, 300), box(0, 0, 600, 600)
    assert len(film(*[BLANK] * 4, a, a, a, *[b] * 5)) == 1


def test_two_taps_stay_apart(film):
    a, b = box(0, 0, 300, 300), box(0, 0, 600, 600)
    first, second = film(*[BLANK] * 4, *[a] * 6, *[b] * 6)
    assert [first.index, second.index] == [0, 1]
    assert first.frame_after <= second.frame_before


def test_something_that_never_stops_moving_does_not_hide_the_actions(film):
    """A turning logo keeps the screen from ever being still."""

    def with_logo(n, *others):
        def draw(d):
            for other in others:
                other(d)
            d.pieslice((80, 100, 130, 150), 36 * n, 36 * n + 180, fill="teal")

        return draw

    a, b = box(300, 300, 500, 340), box(300, 500, 700, 540)
    first, second = film(*(with_logo(n, *([a] if n >= 15 else []), *([b] if n >= 30 else [])) for n in range(45)))
    assert (first.frame_range, second.frame_range) == ((15, 15), (30, 30))
    assert first.diff_region[0] > 0.2  # the logo is no part of the change


def test_a_long_scroll_is_still_an_action(film):
    [window] = film(*[lines(0)] * 4, *[lines(30 * n) for n in range(1, 41)], *[lines(1200)] * 5)
    assert (window.type, window.frame_range) == ("continuous", (4, 43))


def test_a_recording_that_ends_mid_gesture_stays_in_range(film):
    [window] = film(*[BLANK] * 3, box(0, 0, 300, 300), box(0, 0, 600, 600))
    assert window.frame_after == 4


@pytest.mark.parametrize("before,after,expected", [(0, 90, "down"), (400, 310, "up"), (0, 0, None)])
def test_scroll_direction(film, tmp_path, before, after, expected):
    film(lines(before), lines(after))
    assert scroll_direction(tmp_path / "000000.png", tmp_path / "000001.png") == expected


def test_settled_frames_are_the_screens_between_actions():
    windows = [
        {"frame_before": "frames/3.png", "frame_after": "frames/5.png"},
        {"frame_before": "frames/9.png", "frame_after": "frames/12.png"},
    ]
    assert settled_frames(windows) == ["frames/3.png", "frames/5.png", "frames/12.png"]


def test_a_missing_ffmpeg_is_explained(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(FfmpegNotFoundError):
        extract_frames(FIXTURES / "kopi.mp4", tmp_path / "frames", fps=10)


def test_a_broken_video_is_an_error(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    with pytest.raises(FrameExtractionError):
        extract_frames(broken, tmp_path / "frames", fps=10)


@pytest.fixture(scope="module", params=["kopi.mp4", "kopi-cursor.mp4"])
def recording(request, tmp_path_factory):
    """A real browser recording of 11 known actions, without and with a mouse pointer."""
    root = tmp_path_factory.mktemp("recording")
    run_dir, state = create_run(app="kopi", video=FIXTURES / request.param, workspace=root)
    run_segment(run_dir, state)
    return run_dir, state, read_json(run_dir / "windows.json")


def test_a_recording_without_any_action_is_an_error(tmp_path):
    video = tmp_path / "still.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=320x200:d=1", str(video)], check=True)
    run_dir, state = create_run(app="kopi", video=video, workspace=tmp_path)
    with pytest.raises(OcastError, match="no action"):
        run_segment(run_dir, state)


def test_every_action_in_a_real_recording_gets_a_window(recording):
    _, _, payload = recording
    windows = payload["windows"]
    # 11 actions, plus the page that loads 0.9 s after the sign-in tap
    assert len(windows) == 12
    assert [w["index"] for w in windows if w["type"] == "continuous"] == [7]
    assert windows[7]["direction"] == "down"


def test_only_the_frames_that_are_used_stay_on_disk(recording):
    run_dir, state, payload = recording
    used = {w[key] for w in payload["windows"] for key in ("frame_before", "frame_after")}
    assert {f"frames/{p.name}" for p in (run_dir / "frames").iterdir()} == used
    assert state.counts == {"frames": payload["total_frames"], "windows": 12}
