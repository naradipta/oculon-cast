from __future__ import annotations

# Anthropic model routing. Never hardcode model IDs anywhere else.
MODEL_CLASSIFY = "claude-haiku-4-5"
MODEL_DISCOVER = "claude-sonnet-4-6"
MODEL_GROUND = "claude-sonnet-4-6"
MODEL_ESCALATE = "claude-sonnet-4-6"
MODEL_ASSERTIONS = "claude-sonnet-4-6"

# Grounding canvas. One coordinate space for the whole pipeline.
# Do not change without updating FrameGeometry and re-running the eval harness.
CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 800

# Confidence thresholds.
CONFIDENCE_ESCALATE = 0.75  # below this, grounding escalates to candidate crops
CONFIDENCE_AUTO_COLLAPSE = 0.90  # above this, Gate B review auto-collapses the step

# Segmentation.
SEGMENT_SAMPLE_FPS = 10  # frames/sec sampled from source video for the change signal
SEGMENT_CHANGE_THRESHOLD = 0.02  # normalized [0,1] per-frame delta to count as "changed"
SEGMENT_MIN_GAP_FRAMES = 3  # consecutive unchanged frames required to close/settle a window
SEGMENT_CONTINUOUS_MIN_FRAMES = 6  # windows spanning at least this many frames are "continuous"

# Widget discovery.
DEFAULT_REGION_TOLERANCE = 0.05  # normalized expected_region tolerance for a newly discovered widget
DISCOVER_MAX_RETRIES = 3  # retry attempts for a discovery tool-use call before failing loud

# Anthropic pricing, USD per million tokens. Cached input is billed at ~10% of
# the input rate (prompt caching). Source: ARCHITECTURE.md cost model.
MODEL_PRICING: dict[str, dict[str, float]] = {
    MODEL_CLASSIFY: {"input": 1.0, "cached_input": 0.1, "output": 5.0},
    MODEL_DISCOVER: {"input": 3.0, "cached_input": 0.3, "output": 15.0},
    MODEL_GROUND: {"input": 3.0, "cached_input": 0.3, "output": 15.0},
    MODEL_ESCALATE: {"input": 3.0, "cached_input": 0.3, "output": 15.0},
    MODEL_ASSERTIONS: {"input": 3.0, "cached_input": 0.3, "output": 15.0},
}
