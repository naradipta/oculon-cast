from __future__ import annotations

from pathlib import Path

from PIL import Image

from oculoncast.discover.gate_a import GateARow, write_widgets_html


def _make_row(tmp_path: Path, index: int) -> GateARow:
    crop_path = tmp_path / f"cand_{index:04d}.png"
    Image.new("RGB", (20, 20), color=(10, 20, 30)).save(crop_path)
    return GateARow(
        crop_source=f"gate_a/crops/cand_{index:04d}.png",
        crop_abs_path=crop_path,
        element_id=f"btn_{index}",
        screen="cart",
        role="button",
        visible_text="Checkout",
        dynamic_content_guess=False,
        expected_region=(0.1, 0.1, 0.5, 0.5),
    )


def test_write_widgets_html_renders_one_row_per_candidate(tmp_path: Path):
    rows = [_make_row(tmp_path, 0), _make_row(tmp_path, 1)]
    out_path = tmp_path / "widgets.html"

    write_widgets_html(rows, out_path)

    content = out_path.read_text(encoding="utf-8")
    assert content.count("data-crop-source=") == 2
    assert "data:image/png;base64," in content
    assert 'value="btn_0"' in content
    assert 'value="btn_1"' in content


def test_write_widgets_html_is_standalone_no_external_resources(tmp_path: Path):
    rows = [_make_row(tmp_path, 0)]
    out_path = tmp_path / "widgets.html"

    write_widgets_html(rows, out_path)

    content = out_path.read_text(encoding="utf-8")
    assert "<script src=" not in content
    assert "<link href=" not in content


def test_write_widgets_html_creates_parent_directory(tmp_path: Path):
    rows = [_make_row(tmp_path, 0)]
    out_path = tmp_path / "gate_a" / "widgets.html"

    write_widgets_html(rows, out_path)

    assert out_path.exists()
