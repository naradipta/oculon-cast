from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

REQUIRED_FIELDS = ("crop_source", "element_id", "screen", "selector_strategy", "expected_region")

# Priority order (CLAUDE.md): data-testid -> stable id -> role+name -> exact text
# -> CSS fallback. Anything at "text" or below is flagged needs_review.
_STRATEGIES_NEEDING_REVIEW = {"text", "css_fallback", "none"}


class ManifestValidationError(ValueError):
    pass


@dataclass
class ImportResult:
    added: int
    skipped_duplicate: int
    total_labeled: int


def import_labeled_widgets(run_dir: Path, registry_dir: Path) -> ImportResult:
    """Read gate_a/widgets.labeled.json, validate it, copy each kept crop into
    the app registry, and append new entries to registry/{app}/elements_manifest.json.

    Existing entries are never overwritten -- a human may have hand-edited them
    since a previous import, and Gate B corrections downstream depend on
    manifest stability.
    """
    labeled_path = run_dir / "gate_a" / "widgets.labeled.json"
    rows = json.loads(labeled_path.read_text(encoding="utf-8"))

    manifest_path = registry_dir / "elements_manifest.json"
    existing: list[dict] = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    existing_ids = {entry["element_id"] for entry in existing}

    crops_dir = registry_dir / "crops"
    added = 0
    skipped = 0

    for row in rows:
        _validate_row(row)
        element_id = row["element_id"]
        if element_id in existing_ids:
            skipped += 1
            continue

        crop_source = run_dir / row["crop_source"]
        crops_dir.mkdir(parents=True, exist_ok=True)
        crop_dest = crops_dir / f"{element_id}.png"
        shutil.copyfile(crop_source, crop_dest)

        selector_strategy = row["selector_strategy"]
        existing.append(
            {
                "element_id": element_id,
                "screen": row["screen"],
                "reference_image": f"crops/{element_id}.png",
                "expected_region": [round(float(v), 4) for v in row["expected_region"]],
                "region_tolerance": row.get("region_tolerance", 0.05),
                "dynamic_content": bool(row.get("dynamic_content", False)),
                "locator": {
                    "playwright": row.get("locator_playwright") or None,
                    "appium": row.get("locator_appium") or None,
                },
                "selector_strategy": selector_strategy,
                "needs_review": selector_strategy in _STRATEGIES_NEEDING_REVIEW,
            }
        )
        existing_ids.add(element_id)
        added += 1

    registry_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")

    return ImportResult(added=added, skipped_duplicate=skipped, total_labeled=len(rows))


def _validate_row(row: dict) -> None:
    missing = [field for field in REQUIRED_FIELDS if row.get(field) in (None, "", [])]
    if missing:
        raise ManifestValidationError(f"labeled widget row missing required field(s): {missing} ({row!r})")
    if len(row["expected_region"]) != 4:
        raise ManifestValidationError(f"expected_region must have 4 values: {row!r}")


__all__ = ["import_labeled_widgets", "ImportResult", "ManifestValidationError"]
