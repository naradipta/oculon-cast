from __future__ import annotations

from .client import ScreenDiscovery, WidgetCandidate, discover_widgets
from .crops import crop_candidate
from .gate_a import GateARow, write_widgets_html
from .manifest import ImportResult, ManifestValidationError, import_labeled_widgets
from .pipeline import run_discover
from .screens import select_candidate_frames

__all__ = [
    "ScreenDiscovery",
    "WidgetCandidate",
    "discover_widgets",
    "crop_candidate",
    "GateARow",
    "write_widgets_html",
    "ImportResult",
    "ManifestValidationError",
    "import_labeled_widgets",
    "run_discover",
    "select_candidate_frames",
]
