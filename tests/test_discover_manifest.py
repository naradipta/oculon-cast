from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from oculoncast.discover.manifest import ManifestValidationError, import_labeled_widgets


def _write_crop(run_dir: Path, name: str) -> str:
    crop_path = run_dir / "gate_a" / "crops" / name
    crop_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (10, 10), color=(5, 5, 5)).save(crop_path)
    return f"gate_a/crops/{name}"


def _row(crop_source: str, **overrides) -> dict:
    row = {
        "crop_source": crop_source,
        "element_id": "btn_checkout",
        "screen": "cart",
        "role": "button",
        "visible_text": "Checkout",
        "dynamic_content": False,
        "selector_strategy": "testid",
        "locator_playwright": "getByTestId('checkout-btn')",
        "locator_appium": None,
        "expected_region": [0.62, 0.88, 0.98, 0.97],
        "region_tolerance": 0.05,
    }
    row.update(overrides)
    return row


def _write_labeled(run_dir: Path, rows: list[dict]) -> None:
    labeled_path = run_dir / "gate_a" / "widgets.labeled.json"
    labeled_path.parent.mkdir(parents=True, exist_ok=True)
    labeled_path.write_text(json.dumps(rows))


def test_import_adds_new_widget_and_copies_crop(tmp_path: Path):
    run_dir = tmp_path / "run"
    registry_dir = tmp_path / "registry" / "demo"
    crop_source = _write_crop(run_dir, "cand_0000.png")
    _write_labeled(run_dir, [_row(crop_source)])

    result = import_labeled_widgets(run_dir, registry_dir)

    assert result.added == 1
    assert result.skipped_duplicate == 0
    manifest = json.loads((registry_dir / "elements_manifest.json").read_text())
    assert len(manifest) == 1
    entry = manifest[0]
    assert entry["element_id"] == "btn_checkout"
    assert entry["reference_image"] == "crops/btn_checkout.png"
    assert entry["needs_review"] is False
    assert (registry_dir / "crops" / "btn_checkout.png").exists()


@pytest.mark.parametrize("strategy", ["text", "css_fallback", "none"])
def test_needs_review_true_for_weak_strategies(tmp_path: Path, strategy: str):
    run_dir = tmp_path / "run"
    registry_dir = tmp_path / "registry" / "demo"
    crop_source = _write_crop(run_dir, "cand_0000.png")
    _write_labeled(run_dir, [_row(crop_source, selector_strategy=strategy)])

    import_labeled_widgets(run_dir, registry_dir)

    manifest = json.loads((registry_dir / "elements_manifest.json").read_text())
    assert manifest[0]["needs_review"] is True


@pytest.mark.parametrize("strategy", ["testid", "stable_id", "role_name"])
def test_needs_review_false_for_strong_strategies(tmp_path: Path, strategy: str):
    run_dir = tmp_path / "run"
    registry_dir = tmp_path / "registry" / "demo"
    crop_source = _write_crop(run_dir, "cand_0000.png")
    _write_labeled(run_dir, [_row(crop_source, selector_strategy=strategy)])

    import_labeled_widgets(run_dir, registry_dir)

    manifest = json.loads((registry_dir / "elements_manifest.json").read_text())
    assert manifest[0]["needs_review"] is False


def test_import_preserves_existing_hand_edited_entry(tmp_path: Path):
    run_dir = tmp_path / "run"
    registry_dir = tmp_path / "registry" / "demo"
    registry_dir.mkdir(parents=True)
    existing_entry = {
        "element_id": "btn_checkout",
        "screen": "cart_hand_edited",
        "reference_image": "crops/btn_checkout.png",
        "expected_region": [0.0, 0.0, 1.0, 1.0],
        "region_tolerance": 0.05,
        "dynamic_content": True,
        "locator": {"playwright": None, "appium": None},
        "selector_strategy": "none",
        "needs_review": True,
    }
    (registry_dir / "elements_manifest.json").write_text(json.dumps([existing_entry]))

    crop_source = _write_crop(run_dir, "cand_0000.png")
    _write_labeled(run_dir, [_row(crop_source, screen="cart_ai_guess")])

    result = import_labeled_widgets(run_dir, registry_dir)

    assert result.added == 0
    assert result.skipped_duplicate == 1
    manifest = json.loads((registry_dir / "elements_manifest.json").read_text())
    assert len(manifest) == 1
    assert manifest[0]["screen"] == "cart_hand_edited"


def test_import_raises_on_missing_required_field(tmp_path: Path):
    run_dir = tmp_path / "run"
    registry_dir = tmp_path / "registry" / "demo"
    crop_source = _write_crop(run_dir, "cand_0000.png")
    _write_labeled(run_dir, [_row(crop_source, element_id="")])

    with pytest.raises(ManifestValidationError):
        import_labeled_widgets(run_dir, registry_dir)
