"""How often the AI was right, measured against the steps a person reviewed. Asks Claude nothing."""

from __future__ import annotations

from . import config


def score(proposed: list[dict], reviewed: list[dict]) -> dict[str, int]:
    """Counts, so runs can be added up.

    Scrolls are left out, because pixels decide those. So are steps nobody confirmed.
    """
    truth = {step["window"]: step for step in reviewed if step["window"] is not None}
    counts = dict.fromkeys(("steps", "action", "targets", "element", "confident", "confident_wrong", "unconfirmed"), 0)
    for step in proposed:
        right = truth.get(step["window"], {"action": "none", "element_id": None})  # deleted: nothing happened
        if step["action"] == right["action"] == "scroll":
            continue
        if right.get("needs_review"):
            counts["unconfirmed"] += 1
            continue
        same_action = step["action"] == right["action"]
        same_element = step["element_id"] == right["element_id"]
        confident = step["confidence"] >= config.CONFIDENCE_AUTO_COLLAPSE
        counts["steps"] += 1
        counts["action"] += same_action
        counts["targets"] += right["element_id"] is not None
        counts["element"] += right["element_id"] is not None and same_element
        counts["confident"] += confident
        counts["confident_wrong"] += confident and not (same_action and same_element)
    counts["missed"] = sum(step["window"] is None and step["action"] != "none" for step in reviewed)
    return counts


def summary(counts: dict[str, int]) -> str:
    def share(part: str, whole: str) -> str:
        percent = f"{100 * counts[part] / counts[whole]:.0f}%" if counts[whole] else "n/a"
        return f"{percent} ({counts[part]} of {counts[whole]})"

    return "\n".join(
        (
            f"Right element:       {share('element', 'targets')}",
            f"Right action:        {share('action', 'steps')}",
            f"Sure but wrong:      {share('confident_wrong', 'confident')}  <- Gate B folds these away",
            f"Not seen by the AI:  {counts['missed']}",
            f"Not counted:         {counts['unconfirmed']} steps nobody confirmed at Gate B",
        )
    )
