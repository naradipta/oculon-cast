"""Every model ID, price and threshold in one place. Never hardcode these elsewhere."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelRoute:
    model: str
    effort: str
    max_tokens: int  # thinking counts toward this, so leave room


# --- Model routing ---------------------------------------------------------
CLASSIFY = ModelRoute("claude-haiku-5-5", effort="low", max_tokens=2_048)
DISCOVER = ModelRoute("claude-sonnet-5-6", effort="medium", max_tokens=16_000)
DESCRIBE = ModelRoute("claude-sonnet-5-6", effort="low", max_tokens=16_000)
GROUND = ModelRoute("claude-sonnet-5-6", effort="medium", max_tokens=8_000)
ESCALATE = ModelRoute("claude-sonnet-5-6", effort="high", max_tokens=16_000)
ASSERTIONS = ModelRoute("claude-sonnet-5-6", effort="medium", max_tokens=16_000)

# Models whose safety classifiers can decline a request and that support
# server-side fallback to an earlier model in the same call.
REFUSAL_FALLBACK_MODELS = frozenset({"claude-sonnet-5-6"})
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"

API_MAX_RETRIES = 4  # handled by the SDK, with backoff


@dataclass(frozen=True)
class Price:
    """USD per million tokens. Cache writes are the 5-minute tier (1.25x input)."""

    input: float
    output: float
    cache_read: float
    cache_write: float


MODEL_PRICING: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-6": Price(2.0, 10.0, 0.10, 2.50),
    "claude-sonnet-5-5": Price(2.0, 10.0, 0.10, 2.50),
    "claude-sonnet-5": Price(2.0, 10.0, 0.20, 2.50),
}

# --- Coordinates -----------------------------------------------------------
# One coordinate space for the whole pipeline. 1280x800 is inside the size
# limits of every current vision model, so the API never resizes it.
CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 800

# --- Confidence ------------------------------------------------------------
CONFIDENCE_CLASSIFY = 0.60  # below this a frame counts as an unknown screen
CONFIDENCE_ESCALATE = 0.75  # below this grounding looks at reference crops
CONFIDENCE_AUTO_COLLAPSE = 0.90  # at or above this Gate B collapses the step
MAX_ESCALATION_CANDIDATES = 3

# --- Segmentation ----------------------------------------------------------
SEGMENT_SAMPLE_FPS = 10
SEGMENT_THUMB_WIDTH = 320
SEGMENT_THUMB_HEIGHT = 200
SEGMENT_PIXEL_DELTA = 20  # 0-255 grayscale delta that counts as a changed pixel
SEGMENT_MIN_CHANGED_PIXELS = 3  # of 320x200, small enough to see one typed character
SEGMENT_SETTLE_FRAMES = 3  # unchanged frames needed to close a window
SEGMENT_CARET_MAX_WIDTH = 2  # a change no wider than this is a blinking caret
SEGMENT_SCROLL_MIN_FRAMES = 2  # frame pairs that must agree on a scroll direction
SEGMENT_SCROLL_MIN_AREA = 0.05  # part of the frame that must change for a scroll
SEGMENT_SCROLL_MAX_MISMATCH = 0.25  # real scrolls measure 0.02-0.07, navigation 0.5 and up

# --- Registry --------------------------------------------------------------
DEFAULT_REGION_TOLERANCE = 0.05
