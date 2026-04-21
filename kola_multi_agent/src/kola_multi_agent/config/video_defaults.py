"""video_defaults — Single source of truth for video render settings.

All routes (editor_agent, planner, create-video.js) MUST use these values.
The canonical data lives in video_defaults.json (shared with JS).
"""
from __future__ import annotations

import json
from pathlib import Path

_JSON_PATH = Path(__file__).with_name("video_defaults.json")

with open(_JSON_PATH, encoding="utf-8") as _f:
    VIDEO_DEFAULTS: dict = json.load(_f)

# Convenience top-level constants for Python imports
SECONDS_PER_IMAGE: float = float(VIDEO_DEFAULTS["seconds_per_image"])
IMAGE_FADE: float = float(VIDEO_DEFAULTS["image_fade"])
VIDEO_FADE: float = float(VIDEO_DEFAULTS["video_fade"])
CRF: int = int(VIDEO_DEFAULTS["crf"])
PRESET: str = str(VIDEO_DEFAULTS["preset"])
FPS: int = int(VIDEO_DEFAULTS["fps"])
WIDTH: int = int(VIDEO_DEFAULTS["width"])
HEIGHT: int = int(VIDEO_DEFAULTS["height"])
IMAGE_ZOOM_MAX: float = float(VIDEO_DEFAULTS["image_zoom_max"])
CROSSFADE: float = float(VIDEO_DEFAULTS["crossfade"])
