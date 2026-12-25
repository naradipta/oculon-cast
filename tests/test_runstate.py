from __future__ import annotations

import json

import pytest

from oculoncast.runstate import RunState, archive, create_run, list_runs, slugify


def make_run(tmp_path, name="Checkout Flow.mp4", **kwargs):
    video = tmp_path / name
    video.write_bytes(b"video")
    return video, *create_run(app="myshop", platform="web", video=video, workspace=tmp_path, **kwargs)


def test_the_original_recording_is_left_where_it_was(tmp_path):
    video, run_dir, state = make_run(tmp_path)
    assert video.read_bytes() == b"video"
    assert (run_dir / state.input_video).read_bytes() == b"video"


def test_run_id_is_named_after_the_recording(tmp_path):
    _, run_dir, state = make_run(tmp_path)
    assert state.run_id.endswith("_checkout-flow")
    assert run_dir.name == state.run_id


def test_two_runs_in_the_same_second_get_different_folders(tmp_path):
    _, first, _ = make_run(tmp_path)
    _, second, _ = make_run(tmp_path)
    assert first != second
    assert list_runs(tmp_path) == sorted([first, second])


def test_app_names_cannot_escape_the_registry_folder(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"")
    with pytest.raises(ValueError, match="app name"):
        create_run(app="../../etc", platform="web", video=video, workspace=tmp_path)


def test_failure_keeps_the_stage_so_it_can_be_retried(tmp_path):
    _, run_dir, state = make_run(tmp_path)
    state.stage = "segmented"
    state.fail(run_dir, "discover", "network down")
    loaded = RunState.load(run_dir)
    assert loaded.stage == "segmented"
    assert loaded.error == {"stage": "discover", "message": "network down"}


def test_finishing_a_stage_clears_the_error(tmp_path):
    _, run_dir, state = make_run(tmp_path)
    state.fail(run_dir, "segment", "boom")
    state.finish(run_dir, "segment", "segmented")
    loaded = RunState.load(run_dir)
    assert loaded.error is None
    assert loaded.stage == "segmented"
    assert loaded.stages_completed == ["upload", "segment"]


def test_saving_updates_the_timestamp(tmp_path):
    _, run_dir, state = make_run(tmp_path)
    state.updated_at = "2000-01-01T00:00:00Z"
    state.save(run_dir)
    assert json.loads((run_dir / "run.json").read_text())["updated_at"] > "2020"


def test_archive_never_overwrites_an_earlier_archive(tmp_path):
    path = tmp_path / "actions.json"
    for content in ("one", "two"):
        path.write_text(content)
        archive(path)
    assert not path.exists()
    assert (tmp_path / "actions.1.json").read_text() == "one"
    assert (tmp_path / "actions.2.json").read_text() == "two"


def test_archive_of_a_missing_file_does_nothing(tmp_path):
    assert archive(tmp_path / "missing.json") is None


@pytest.mark.parametrize("raw,expected", [("Checkout Flow", "checkout-flow"), ("a__b", "a-b"), ("***", "run")])
def test_slugify(raw, expected):
    assert slugify(raw) == expected
