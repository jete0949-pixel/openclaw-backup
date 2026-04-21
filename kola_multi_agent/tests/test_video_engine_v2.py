"""Regression tests for video_engine v2 features:
  - Title overlay
  - Output templates (youtube_16_9, shorts_9_16, square_1_1)
  - Auto music picker
  - Batch render
  - Loop system (from previous iteration)
"""
import sys, os, math, logging, glob

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

from pathlib import Path
from kola_multi_agent.engines.video_engine import (
    RenderOptions,
    RenderResult,
    BatchResult,
    OUTPUT_TEMPLATES,
    apply_template,
    _build_title_clip,
    _resolve_ffmpeg,
    _resolve_ffprobe,
    _probe_duration,
    _loop_clips_to_duration,
    auto_pick_music,
    list_music,
    batch_render,
    render_slideshow,
)

PROJECT = Path(__file__).resolve().parent.parent
IMAGES = sorted(glob.glob(str(PROJECT / "content" / "images" / "*.png")))
MUSIC_DIR = PROJECT / "content" / "music"
VIDEOS_DIR = PROJECT / "content" / "videos"

HAS_IMAGES = len(IMAGES) > 0
HAS_MUSIC = MUSIC_DIR.is_dir() and any(MUSIC_DIR.iterdir())


# =========================================================================
# 1. Output templates
# =========================================================================

def test_templates_known():
    for name, spec in OUTPUT_TEMPLATES.items():
        assert "width" in spec and "height" in spec and "fps" in spec, \
            f"Template {name} missing keys"
    print(f"[PASS] templates: {list(OUTPUT_TEMPLATES.keys())}")


def test_apply_template_youtube():
    opts = RenderOptions(template="youtube_16_9", width=100, height=100)
    opts = apply_template(opts)
    assert opts.width == 1920 and opts.height == 1080 and opts.fps == 30
    print("[PASS] apply_template youtube_16_9 -> 1920x1080")


def test_apply_template_shorts():
    opts = RenderOptions(template="shorts_9_16")
    opts = apply_template(opts)
    assert opts.width == 1080 and opts.height == 1920
    print("[PASS] apply_template shorts_9_16 -> 1080x1920")


def test_apply_template_square():
    opts = RenderOptions(template="square_1_1")
    opts = apply_template(opts)
    assert opts.width == 1080 and opts.height == 1080
    print("[PASS] apply_template square_1_1 -> 1080x1080")


def test_apply_template_unknown():
    opts = RenderOptions(template="nonexistent")
    opts = apply_template(opts)
    assert opts.width == 1920  # unchanged default
    print("[PASS] apply_template unknown -> no change")


# =========================================================================
# 2. Title overlay
# =========================================================================

def test_build_title_clip():
    """Create a title clip and verify it's a valid video."""
    import tempfile
    ffmpeg = _resolve_ffmpeg()
    ffprobe = _resolve_ffprobe()
    opts = RenderOptions(
        title_text="Hello World",
        title_duration=3.0,
        title_font_size=48,
        title_position="center",
        width=640, height=360, fps=24,
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "title.mp4")
        rc = _build_title_clip(ffmpeg, out, opts)
        assert rc == 0, f"_build_title_clip failed with rc={rc}"
        assert Path(out).stat().st_size > 1024, "title clip too small"
        dur = _probe_duration(ffprobe, out)
        assert 2.5 < dur < 3.5, f"title duration {dur}s != ~3s"
    print(f"[PASS] title clip: {dur:.1f}s, rc=0")


def test_title_positions():
    """Test all three positions."""
    import tempfile
    ffmpeg = _resolve_ffmpeg()
    for pos in ("center", "top", "bottom"):
        opts = RenderOptions(
            title_text=f"Pos-{pos}",
            title_duration=2.0,
            title_position=pos,
            width=640, height=360, fps=24,
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, f"title_{pos}.mp4")
            rc = _build_title_clip(ffmpeg, out, opts)
            assert rc == 0, f"title position '{pos}' failed"
    print("[PASS] title positions: center, top, bottom")


# =========================================================================
# 3. Auto music picker
# =========================================================================

def test_auto_pick_music():
    if not HAS_MUSIC:
        print("[SKIP] no music files")
        return
    pick = auto_pick_music(str(MUSIC_DIR))
    assert pick is not None
    assert Path(pick).is_file()
    print(f"[PASS] auto_pick_music: {Path(pick).name}")


def test_list_music():
    if not HAS_MUSIC:
        print("[SKIP] no music files")
        return
    tracks = list_music(str(MUSIC_DIR))
    assert len(tracks) > 0
    for t in tracks:
        assert Path(t).is_file()
    print(f"[PASS] list_music: {len(tracks)} tracks")


def test_auto_pick_empty_dir():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        pick = auto_pick_music(tmp)
        assert pick is None
    print("[PASS] auto_pick_music empty dir -> None")


# =========================================================================
# 4. Loop system (regression from previous iteration)
# =========================================================================

def test_loop_clips():
    clips = ["a.mp4", "b.mp4", "c.mp4"]
    result = _loop_clips_to_duration(clips, 5.0, 60.0)
    total = len(result) * 5.0
    assert total >= 60.0
    assert total - 60.0 < 5.0
    assert result[:3] == clips  # round 1 = original order
    print(f"[PASS] loop: {len(result)} clips for 60s target")


# =========================================================================
# 5. Integration: render with title + template
# =========================================================================

def test_render_with_title():
    """Render a slideshow with title card using proven defaults."""
    if not HAS_IMAGES:
        print("[SKIP] no images")
        return
    out = str(VIDEOS_DIR / "test-title-overlay.mp4")
    result = render_slideshow(
        images=IMAGES[:3],
        output=out,
        options={
            "title_text": "Test Title Overlay",
            "title_duration": 3.0,
            "title_font_size": 48,
            # uses defaults: 8s/image, 1920x1080, crf 20, fast
        },
    )
    assert result.success, f"render failed: {result.message}"
    ffprobe = _resolve_ffprobe()
    dur = _probe_duration(ffprobe, out)
    # 3s title + 3 images × 8s = 27s
    assert 26.0 < dur < 28.0, f"duration {dur}s not ~27s"
    print(f"[PASS] render with title: {dur:.1f}s, {Path(out).stat().st_size // 1024} KB")


def test_render_with_template_square():
    """Render square 1:1 video with proven quality."""
    if not HAS_IMAGES:
        print("[SKIP] no images")
        return
    out = str(VIDEOS_DIR / "test-square.mp4")
    result = render_slideshow(
        images=IMAGES[:2],
        output=out,
        options={
            "template": "square_1_1",
            # uses defaults: 8s/image, crf 20, fast
        },
    )
    assert result.success, f"render failed: {result.message}"
    ffprobe = _resolve_ffprobe()
    from kola_multi_agent.engines.video_engine import _run
    rc, info = _run([
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0", out,
    ], timeout=10)
    assert rc == 0
    w, h = info.strip().split(",")
    assert int(w) == 1080 and int(h) == 1080, f"Not square: {w}x{h}"
    print(f"[PASS] square template: {w}x{h}, {Path(out).stat().st_size // 1024} KB")


def test_render_with_template_shorts():
    """Render 9:16 vertical video with proven quality."""
    if not HAS_IMAGES:
        print("[SKIP] no images")
        return
    out = str(VIDEOS_DIR / "test-shorts.mp4")
    result = render_slideshow(
        images=IMAGES[:2],
        output=out,
        options={
            "template": "shorts_9_16",
            # uses defaults: 8s/image, crf 20, fast
        },
    )
    assert result.success, f"render failed: {result.message}"
    ffprobe = _resolve_ffprobe()
    from kola_multi_agent.engines.video_engine import _run
    rc, info = _run([
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0", out,
    ], timeout=10)
    assert rc == 0
    w, h = info.strip().split(",")
    assert int(w) == 1080 and int(h) == 1920, f"Not 9:16: {w}x{h}"
    print(f"[PASS] shorts template: {w}x{h}, {Path(out).stat().st_size // 1024} KB")


# =========================================================================
# 6. Integration: title + loop + audio
# =========================================================================

def test_render_title_loop_audio():
    """Render with title + loop + audio — the full combo with proven quality."""
    if not HAS_IMAGES or not HAS_MUSIC:
        print("[SKIP] no images or music")
        return

    audio = list_music(str(MUSIC_DIR))[0]
    ffprobe = _resolve_ffprobe()
    audio_dur = _probe_duration(ffprobe, audio)

    out = str(VIDEOS_DIR / "test-title-loop-audio.mp4")
    result = render_slideshow(
        images=IMAGES[:4],
        audio=audio,
        output=out,
        options={
            "title_text": "Full Combo Test",
            "title_duration": 3.0,
            "loop_images": True,
            # uses defaults: 8s/image, 1920x1080, crf 20, fast
        },
    )
    assert result.success, f"render failed: {result.message}"
    vid_dur = _probe_duration(ffprobe, out)
    expected_dur = min(audio_dur, 60.0)  # engine caps at 60s
    diff = abs(vid_dur - expected_dur)
    assert diff < 2.0, f"duration mismatch: video {vid_dur:.1f}s vs expected {expected_dur:.1f}s"
    print(f"[PASS] title+loop+audio: video={vid_dur:.1f}s expected={expected_dur:.1f}s audio={audio_dur:.1f}s "
          f"({Path(out).stat().st_size // 1024} KB)")


# =========================================================================
# 7. Batch render
# =========================================================================

def test_batch_render():
    """Batch render with 1 music file × 2 templates."""
    if not HAS_IMAGES or not HAS_MUSIC:
        print("[SKIP] no images or music")
        return

    out_dir = str(VIDEOS_DIR / "batch-test")
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    result = batch_render(
        images=IMAGES[:3],
        output_dir=out_dir,
        options={
            "loop_images": True,
            # uses defaults: 8s/image, crf 20, fast
        },
        templates=["youtube_16_9", "square_1_1"],
    )

    music_count = len(list_music(str(MUSIC_DIR)))
    expected = music_count * 2  # music × templates
    assert result.total == expected, f"Expected {expected} jobs, got {result.total}"
    assert result.success >= 1, f"All {result.total} jobs failed"
    for r in result.results:
        if r.success:
            assert Path(r.output_path).is_file()
    print(f"[PASS] batch_render: {result.success}/{result.total} succeeded")


# =========================================================================
# Run all
# =========================================================================

if __name__ == "__main__":
    # Unit tests (fast, no files needed)
    test_templates_known()
    test_apply_template_youtube()
    test_apply_template_shorts()
    test_apply_template_square()
    test_apply_template_unknown()
    test_build_title_clip()
    test_title_positions()
    test_auto_pick_empty_dir()
    test_loop_clips()

    # Tests needing real files
    test_auto_pick_music()
    test_list_music()

    # Integration renders (need images)
    test_render_with_title()
    test_render_with_template_square()
    test_render_with_template_shorts()

    # Full combo (need images + music)
    test_render_title_loop_audio()

    # Batch (need images + music)
    test_batch_render()

    print("\n=== ALL TESTS PASSED ===")
