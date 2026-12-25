from __future__ import annotations

from pathlib import Path


def select_candidate_frames(windows: list[dict], run_dir: Path) -> list[Path]:
    """Pick a small set of frames likely to represent distinct screens.

    v1 heuristic (no perceptual hashing -- that's a deferred, pre-baseline
    optimization per ROADMAP.md): take the settled `frame_after` of every
    window, plus the `frame_before` of the very first window (the screen the
    recording opens on, otherwise never sampled). A revisited screen gets
    re-discovered rather than deduped; Gate A merges duplicates by element_id.
    """
    if not windows:
        return []

    ordered = sorted(windows, key=lambda w: w["index"])
    paths: list[Path] = [run_dir / ordered[0]["frame_before"]]
    paths.extend(run_dir / w["frame_after"] for w in ordered)

    seen: set[Path] = set()
    deduped: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(path)
    return deduped
