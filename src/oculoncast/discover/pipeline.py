from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import config, llm
from ..runstate import RunState
from .client import discover_widgets
from .crops import crop_candidate
from .gate_a import GateARow, write_widgets_html
from .screens import select_candidate_frames


def run_discover(
    run_dir: Path,
    state: RunState,
    registry_dir: Path,
    anthropic_client: Any,
    *,
    force: bool = False,
) -> RunState:
    """Stage 3: widget discovery. Skips entirely if the app's registry already
    has a manifest (ARCHITECTURE.md: "a second video of the same app skips
    Gate A entirely") unless `force` is set, e.g. by `ocast rerun --from discover`.
    """
    manifest_path = registry_dir / "elements_manifest.json"
    if manifest_path.exists() and not force:
        return state

    windows_payload = json.loads((run_dir / "windows.json").read_text(encoding="utf-8"))
    frames = select_candidate_frames(windows_payload["windows"], run_dir)

    state.stage = "discovering"
    state.save(run_dir)

    crops_dir = run_dir / "gate_a" / "crops"
    rows: list[GateARow] = []
    cand_index = 0
    for frame_path in frames:
        discovery = discover_widgets(anthropic_client, config.MODEL_DISCOVER, frame_path)
        llm.record_call_cost(state, "discover", config.MODEL_DISCOVER, discovery.usage)

        for candidate in discovery.candidates:
            crop_name = f"cand_{cand_index:04d}.png"
            crop_path = crops_dir / crop_name
            crop_candidate(frame_path, candidate.bbox, crop_path)

            rows.append(
                GateARow(
                    crop_source=f"gate_a/crops/{crop_name}",
                    crop_abs_path=crop_path,
                    element_id=candidate.element_id,
                    screen=candidate.screen,
                    role=candidate.role,
                    visible_text=candidate.visible_text,
                    dynamic_content_guess=candidate.dynamic_content_guess,
                    expected_region=candidate.bbox,
                )
            )
            cand_index += 1

    write_widgets_html(rows, run_dir / "gate_a" / "widgets.html")

    state.stage = "awaiting_labels"
    if "discover" not in state.stages_completed:
        state.stages_completed.append("discover")
    state.save(run_dir)
    return state


__all__ = ["run_discover"]
