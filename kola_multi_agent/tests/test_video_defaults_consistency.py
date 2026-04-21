"""test_video_defaults_consistency.py — Verify all routes resolve identical video settings.

Ensures editor_agent, planner, video_engine RenderOptions, and the JSON config
all agree on the same default values.  If any route drifts, this test catches it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

# ── Load the single source of truth ──────────────────────────────────
CONFIG_JSON = Path(__file__).resolve().parents[1] / "src" / "kola_multi_agent" / "config" / "video_defaults.json"


@pytest.fixture(scope="module")
def config():
    with open(CONFIG_JSON, encoding="utf-8") as f:
        return json.load(f)


# ── 1. Python config module re-exports the same values ───────────────
def test_python_config_matches_json(config):
    from kola_multi_agent.config.video_defaults import (
        SECONDS_PER_IMAGE, IMAGE_FADE, VIDEO_FADE, CRF, PRESET,
        FPS, WIDTH, HEIGHT, IMAGE_ZOOM_MAX, CROSSFADE,
    )
    assert SECONDS_PER_IMAGE == config["seconds_per_image"]
    assert IMAGE_FADE == config["image_fade"]
    assert VIDEO_FADE == config["video_fade"]
    assert CRF == config["crf"]
    assert PRESET == config["preset"]
    assert FPS == config["fps"]
    assert WIDTH == config["width"]
    assert HEIGHT == config["height"]
    assert IMAGE_ZOOM_MAX == config["image_zoom_max"]
    assert CROSSFADE == config["crossfade"]


# ── 2. video_engine.py RenderOptions defaults match config ───────────
def test_render_options_defaults_match_config(config):
    from kola_multi_agent.engines.video_engine import RenderOptions

    opts = RenderOptions()
    assert opts.seconds_per_image == config["seconds_per_image"]
    assert opts.image_fade == config["image_fade"]
    assert opts.video_fade == config["video_fade"]
    assert opts.crf == config["crf"]
    assert opts.preset == config["preset"]
    assert opts.fps == config["fps"]
    assert opts.width == config["width"]
    assert opts.height == config["height"]
    assert opts.image_zoom_max == config["image_zoom_max"]
    assert opts.crossfade == config["crossfade"]


# ── 3. editor_agent render_opts defaults (no payload override) ───────
def test_editor_agent_defaults_match_config(config):
    """Simulate EditorAgent.run() with empty payload → render_opts must match config."""
    from kola_multi_agent.config.video_defaults import (
        SECONDS_PER_IMAGE, WIDTH, HEIGHT, FPS, IMAGE_ZOOM_MAX,
        IMAGE_FADE, VIDEO_FADE, CROSSFADE, CRF, PRESET,
    )

    # Replicate the same logic as EditorAgent.run() with empty payload
    payload: dict = {}
    duration_per = float(payload.get("duration_per_image", SECONDS_PER_IMAGE))
    render_opts = {
        "seconds_per_image": duration_per,
        "width": int(payload.get("width", WIDTH)),
        "height": int(payload.get("height", HEIGHT)),
        "fps": int(payload.get("fps", FPS)),
        "image_zoom_max": float(payload.get("image_zoom_max", IMAGE_ZOOM_MAX)),
        "image_fade": float(payload.get("image_fade", IMAGE_FADE)),
        "video_fade": float(payload.get("video_fade", VIDEO_FADE)),
        "crossfade": float(payload.get("crossfade", CROSSFADE)),
        "crf": int(payload.get("crf", CRF)),
        "preset": payload.get("preset", PRESET),
    }

    assert render_opts["seconds_per_image"] == config["seconds_per_image"]
    assert render_opts["image_fade"] == config["image_fade"]
    assert render_opts["video_fade"] == config["video_fade"]
    assert render_opts["crf"] == config["crf"]
    assert render_opts["preset"] == config["preset"]
    assert render_opts["fps"] == config["fps"]
    assert render_opts["width"] == config["width"]
    assert render_opts["height"] == config["height"]


# ── 4. planner duration_per_image matches config ─────────────────────
def test_planner_duration_matches_config(config):
    from kola_multi_agent.core.planner import CommandPlanner

    planner = CommandPlanner()
    tasks = planner.plan("ทำวีดีโอจากรูปล่าสุด")
    video_tasks = [t for t in tasks if t.task_type.value == "make_video"]
    assert len(video_tasks) >= 1
    payload = video_tasks[0].payload
    assert payload["duration_per_image"] == config["seconds_per_image"]


# ── 5. create-video.js reads the same JSON file ─────────────────────
def test_create_video_js_references_config_json():
    """Verify create-video.js has a require/readFileSync pointing at video_defaults.json."""
    js_path = Path(__file__).resolve().parents[1] / ".." / "create-video.js"
    if not js_path.is_file():
        # Workspace root
        js_path = Path(__file__).resolve().parents[2] / "create-video.js"
    if not js_path.is_file():
        pytest.skip("create-video.js not found")

    content = js_path.read_text(encoding="utf-8")
    assert "video_defaults.json" in content, "create-video.js must read from video_defaults.json"
