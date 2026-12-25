"""Every model ID and threshold in one place. Never hardcode these elsewhere."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelRoute:
    model: str
    effort: str


# --- Model routing ---------------------------------------------------------
CLASSIFY = ModelRoute("claude-haiku-5-5", effort="low")
DISCOVER = ModelRoute("claude-sonnet-5-6", effort="medium")
GROUND = ModelRoute("claude-sonnet-5-6", effort="medium")
ESCALATE = ModelRoute("claude-sonnet-5-6", effort="high")
CHECKS = ModelRoute("claude-sonnet-5-6", effort="medium")

PLAN_LIMIT_STOP = 0.97  # stop here if paid credits would take over at the limit
CLAUDE_TIMEOUT = 300  # seconds for one answer; most take 3 to 20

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
SEGMENT_RESTLESS_DELTA = 8  # like SEGMENT_PIXEL_DELTA, but low enough to follow a faint movement
SEGMENT_RESTLESS_SHARE = 0.4  # part of the frames in which an animation changes
SEGMENT_RESTLESS_SECONDS = 3  # and for how long at least
SEGMENT_RESTLESS_MAX_AREA = 0.25  # part of the frame; more than this is a scroll or a video
SEGMENT_SPECK_AREA = 60 / (1280 * 800)  # part of the frame; a caret is 1x18 pixels, a digit 8x12
SEGMENT_SCROLL_MIN_FRAMES = 2  # frame pairs that must agree on a scroll direction
SEGMENT_SCROLL_MIN_AREA = 0.05  # part of the frame that must change for a scroll
SEGMENT_SCROLL_MAX_MISMATCH = 0.25  # real scrolls measure 0.02-0.07, navigation 0.5 and up

# --- Grounding -------------------------------------------------------------
REGION_TOLERANCE = 0.05  # how far outside its known region an element may be touched
