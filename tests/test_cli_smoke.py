from __future__ import annotations

import json
import subprocess
from pathlib import Path

from oculoncast.cli import main


class _FakeUsage:
    def __init__(self):
        self.input_tokens = 1200
        self.output_tokens = 80
        self.cache_read_input_tokens = 0


class _FakeContentBlock:
    def __init__(self, input_payload):
        self.type = "tool_use"
        self.name = "enumerate_ui_elements"
        self.input = input_payload


class _FakeResponse:
    def __init__(self, input_payload):
        self.content = [_FakeContentBlock(input_payload)]
        self.stop_reason = "tool_use"
        self.usage = _FakeUsage()


class _FakeMessages:
    def __init__(self):
        self._counter = 0

    def create(self, **kwargs):
        self._counter += 1
        payload = {
            "screen": f"screen_{self._counter}",
            "elements": [
                {
                    "element_id": f"cand_{self._counter}",
                    "role": "button",
                    "visible_text": "Click",
                    "bbox": [0.1, 0.1, 0.4, 0.3],
                    "dynamic_content_guess": False,
                }
            ],
        }
        return _FakeResponse(payload)


class _FakeAnthropic:
    def __init__(self, *args, **kwargs):
        self.messages = _FakeMessages()


def _make_video(path: Path) -> None:
    """Two solid-color one-second halves concatenated -> one scene change at fps=10."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=red:s=320x240:d=1:r=10",
        "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1:r=10",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def test_run_creates_run_directory(tmp_path, monkeypatch):
    monkeypatch.setattr("oculoncast.discover.client.Anthropic", _FakeAnthropic)
    video = tmp_path / "sample.mp4"
    _make_video(video)

    monkeypatch.chdir(tmp_path)

    result = main(["run", str(video), "--app", "demo", "--platform", "web"])

    assert result == 0
    runs_dir = Path("runs")
    created_run_dirs = list(runs_dir.iterdir())
    assert len(created_run_dirs) == 1
    run_dir = created_run_dirs[0]

    run_json = run_dir / "run.json"
    payload = json.loads(run_json.read_text(encoding="utf-8"))
    assert payload["app"] == "demo"
    assert payload["platform"] == "web"
    assert payload["stage"] == "awaiting_labels"
    assert (run_dir / "input" / video.name).exists()

    windows_json = run_dir / "windows.json"
    assert windows_json.exists()
    windows_payload = json.loads(windows_json.read_text(encoding="utf-8"))
    assert windows_payload["total_frames"] == payload["counts"]["frames"]
    assert len(windows_payload["windows"]) == payload["counts"]["windows"]
    assert payload["counts"]["windows"] >= 1

    assert (run_dir / "gate_a" / "widgets.html").exists()
    assert list((run_dir / "gate_a" / "crops").glob("*.png"))


def test_run_then_resume_completes_gate_a_and_second_run_skips_discovery(tmp_path, monkeypatch):
    monkeypatch.setattr("oculoncast.discover.client.Anthropic", _FakeAnthropic)
    video = tmp_path / "sample.mp4"
    _make_video(video)
    monkeypatch.chdir(tmp_path)

    result = main(["run", str(video), "--app", "demo", "--platform", "web"])
    assert result == 0

    run_dir = next(Path("runs").iterdir())
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert state["stage"] == "awaiting_labels"

    crop_files = sorted((run_dir / "gate_a" / "crops").glob("*.png"))
    assert crop_files
    crop_source = f"gate_a/crops/{crop_files[0].name}"

    labeled = [
        {
            "crop_source": crop_source,
            "element_id": "btn_checkout",
            "screen": "cart",
            "role": "button",
            "visible_text": "Checkout",
            "dynamic_content": False,
            "selector_strategy": "testid",
            "locator_playwright": "getByTestId('checkout-btn')",
            "locator_appium": None,
            "expected_region": [0.1, 0.1, 0.4, 0.3],
            "region_tolerance": 0.05,
        }
    ]
    (run_dir / "gate_a" / "widgets.labeled.json").write_text(json.dumps(labeled))

    result = main(["resume", state["run_id"]])
    assert result == 0

    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert state["stage"] == "labels_imported"

    manifest_path = Path("registry") / "demo" / "elements_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest) == 1
    assert manifest[0]["element_id"] == "btn_checkout"
    assert manifest[0]["needs_review"] is False
    assert (Path("registry") / "demo" / "crops" / "btn_checkout.png").exists()

    # a second video for the same app should skip discovery -- registry already covers it
    video2 = tmp_path / "sample2.mp4"
    _make_video(video2)
    result = main(["run", str(video2), "--app", "demo", "--platform", "web"])
    assert result == 0

    run_dirs = [d for d in Path("runs").iterdir() if d != run_dir]
    assert len(run_dirs) == 1
    run_dir2 = run_dirs[0]
    state2 = json.loads((run_dir2 / "run.json").read_text(encoding="utf-8"))
    assert state2["stage"] == "segmented"
    assert not (run_dir2 / "gate_a").exists()


def test_resume_reports_waiting_when_labels_not_dropped_yet(tmp_path, monkeypatch):
    monkeypatch.setattr("oculoncast.discover.client.Anthropic", _FakeAnthropic)
    video = tmp_path / "sample.mp4"
    _make_video(video)
    monkeypatch.chdir(tmp_path)

    main(["run", str(video), "--app", "demo", "--platform", "web"])
    run_dir = next(Path("runs").iterdir())
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))

    result = main(["resume", state["run_id"]])

    assert result == 0
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert state["stage"] == "awaiting_labels"


def test_run_errors_on_invalid_video(tmp_path, monkeypatch):
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"not a real video")

    monkeypatch.chdir(tmp_path)

    result = main(["run", str(video), "--app", "demo", "--platform", "web"])

    assert result == 2
    run_dir = next(Path("runs").iterdir())
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert state["stage"] == "failed"
