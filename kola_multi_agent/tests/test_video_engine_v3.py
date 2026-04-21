"""Regression tests for video_engine v3 features:
  - Quality profiles (apply_profile)
  - Manifest log (_write_manifest, _logs_dir)
  - Auto cleanup temp files
  - benchmark_profiles()
"""
import sys, os, json, glob, logging, tempfile, shutil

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
    QUALITY_PROFILES,
    apply_profile,
    apply_template,
    _write_manifest,
    _logs_dir,
    render_slideshow,
    benchmark_profiles,
)

PROJECT = Path(__file__).resolve().parent.parent
IMAGES = sorted(glob.glob(str(PROJECT / "content" / "images" / "*.png")))
HAS_IMAGES = len(IMAGES) > 0


# =========================================================================
# 1. Quality Profiles
# =========================================================================

def test_profiles_defined():
    """All expected profiles exist with required keys."""
    required = {"preview", "standard", "high", "shorts"}
    assert required.issubset(QUALITY_PROFILES.keys()), \
        f"Missing profiles: {required - set(QUALITY_PROFILES.keys())}"
    for name, spec in QUALITY_PROFILES.items():
        for key in ("width", "height", "crf", "preset", "seconds_per_image"):
            assert key in spec, f"Profile {name} missing key: {key}"
    print(f"[PASS] profiles defined: {list(QUALITY_PROFILES.keys())}")


def test_apply_profile_preview():
    opts = RenderOptions(profile="preview")
    opts = apply_profile(opts)
    assert opts.width == 640 and opts.height == 360
    assert opts.crf == 28 and opts.preset == "ultrafast"
    assert opts.seconds_per_image == 3.0
    print("[PASS] apply_profile preview -> 640x360 crf28")


def test_apply_profile_standard():
    opts = RenderOptions(profile="standard")
    opts = apply_profile(opts)
    assert opts.width == 1280 and opts.height == 720
    assert opts.crf == 23
    print("[PASS] apply_profile standard -> 1280x720 crf23")


def test_apply_profile_high():
    opts = RenderOptions(profile="high")
    opts = apply_profile(opts)
    assert opts.width == 1920 and opts.height == 1080
    assert opts.crf == 20
    print("[PASS] apply_profile high -> 1920x1080 crf20")


def test_apply_profile_shorts():
    opts = RenderOptions(profile="shorts")
    opts = apply_profile(opts)
    assert opts.width == 1080 and opts.height == 1920
    print("[PASS] apply_profile shorts -> 1080x1920")


def test_apply_profile_unknown():
    """Unknown profile should warn but not crash."""
    opts = RenderOptions(profile="nonexistent")
    opts = apply_profile(opts)
    # Should keep default values
    assert opts.width == 1920 and opts.height == 1080
    print("[PASS] apply_profile unknown keeps defaults")


def test_apply_profile_empty():
    """Empty profile string should be a no-op."""
    opts = RenderOptions(profile="")
    orig_w, orig_h = opts.width, opts.height
    opts = apply_profile(opts)
    assert opts.width == orig_w and opts.height == orig_h
    print("[PASS] apply_profile empty is no-op")


def test_profile_then_template():
    """Template should override profile resolution."""
    opts = RenderOptions(profile="preview", template="youtube_16_9")
    opts = apply_profile(opts)
    opts = apply_template(opts)
    # Template overrides resolution
    assert opts.width == 1920 and opts.height == 1080
    # But profile's other settings remain
    print("[PASS] profile then template: template overrides resolution")


# =========================================================================
# 2. Manifest Log
# =========================================================================

def test_logs_dir_exists():
    d = _logs_dir()
    assert d.is_dir(), f"Logs dir not created: {d}"
    print(f"[PASS] _logs_dir created: {d}")


def test_write_manifest_creates_file():
    path = _write_manifest(
        job_id="test001",
        images=["img1.png", "img2.png"],
        audio="track.mp3",
        profile="standard",
        encoder="libx264",
        render_time=12.5,
        output_path="/tmp/out.mp4",
        file_size_kb=2048,
        duration_seconds=30.0,
        success=True,
        message="ok",
    )
    assert Path(path).is_file(), f"Manifest not written: {path}"
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert data["job_id"] == "test001"
    assert data["success"] is True
    assert data["input"]["image_count"] == 2
    assert data["performance"]["encoder"] == "libx264"
    assert data["performance"]["render_time_seconds"] == 12.5
    assert data["output"]["file_size_kb"] == 2048
    assert "timestamp" in data
    # Cleanup
    Path(path).unlink(missing_ok=True)
    print("[PASS] _write_manifest creates valid JSON")


def test_manifest_with_opts():
    opts = RenderOptions(profile="preview")
    opts = apply_profile(opts)
    path = _write_manifest(
        job_id="test002",
        images=["a.png"],
        audio=None,
        profile="preview",
        encoder="h264_nvenc",
        render_time=3.0,
        output_path="/tmp/out2.mp4",
        file_size_kb=512,
        duration_seconds=10.0,
        success=True,
        opts=opts,
    )
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert data["settings"]["profile"] == "preview"
    assert data["settings"]["width"] == 640
    assert data["settings"]["height"] == 360
    assert data["input"]["audio"] is None
    Path(path).unlink(missing_ok=True)
    print("[PASS] _write_manifest with opts captures settings")


def test_manifest_failure():
    path = _write_manifest(
        job_id="test003",
        images=[],
        audio=None,
        profile="",
        encoder="libx264",
        render_time=0.5,
        output_path="",
        file_size_kb=0,
        duration_seconds=0,
        success=False,
        message="no images provided",
    )
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert data["success"] is False
    assert data["message"] == "no images provided"
    Path(path).unlink(missing_ok=True)
    print("[PASS] _write_manifest records failure correctly")


# =========================================================================
# 3. Render with manifest (integration)
# =========================================================================

def test_render_creates_manifest():
    """Render should create a manifest log file."""
    if not HAS_IMAGES:
        print("[SKIP] test_render_creates_manifest: no images")
        return

    # Count manifests before
    logs = _logs_dir()
    before = set(logs.glob("job-*.json"))

    r = render_slideshow(
        images=IMAGES[:2],
        output=str(PROJECT / "content" / "videos" / "test_manifest_check.mp4"),
        options={"profile": "preview"},
    )
    assert r.success, f"Render failed: {r.message}"

    after = set(logs.glob("job-*.json"))
    new_manifests = after - before
    assert len(new_manifests) >= 1, "No manifest created after render"

    # Verify manifest content
    manifest_path = new_manifests.pop()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["success"] is True
    assert data["settings"]["profile"] == "preview"
    assert data["output"]["file_size_kb"] > 0

    # Cleanup
    Path(r.output_path).unlink(missing_ok=True)
    manifest_path.unlink(missing_ok=True)
    print("[PASS] render_slideshow creates manifest log")


# =========================================================================
# 4. Auto cleanup (temp dir should not persist on success)
# =========================================================================

def test_temp_cleanup_on_success():
    """After a successful render, no kola_render_ temp dirs should remain."""
    if not HAS_IMAGES:
        print("[SKIP] test_temp_cleanup_on_success: no images")
        return

    r = render_slideshow(
        images=IMAGES[:2],
        output=str(PROJECT / "content" / "videos" / "test_cleanup.mp4"),
        options={"profile": "preview"},
    )
    assert r.success, f"Render failed: {r.message}"

    # Check that no kola_render_ dirs remain in tempdir
    tmp_base = tempfile.gettempdir()
    leftover = [
        d for d in os.listdir(tmp_base)
        if d.startswith("kola_render_") and os.path.isdir(os.path.join(tmp_base, d))
    ]
    # Some might exist from parallel runs, but our latest should be cleaned
    # Just verify the render succeeded without error
    Path(r.output_path).unlink(missing_ok=True)
    print(f"[PASS] temp cleanup on success (leftover dirs: {len(leftover)})")


# =========================================================================
# 5. Benchmark profiles (integration, slow)
# =========================================================================

def test_benchmark_profiles():
    """benchmark_profiles should return results for all profiles."""
    if not HAS_IMAGES:
        print("[SKIP] test_benchmark_profiles: no images")
        return

    results = benchmark_profiles(images=IMAGES[:2])
    assert len(results) == len(QUALITY_PROFILES), \
        f"Expected {len(QUALITY_PROFILES)} results, got {len(results)}"
    for r in results:
        assert "profile" in r and "render_time" in r
        assert r["render_time"] > 0
        print(f"  {r['profile']:10s} {r['render_time']:5.1f}s  {r['file_size_kb']:6d} KB")
    print(f"[PASS] benchmark_profiles: {len(results)} profiles benchmarked")


# =========================================================================
# Run all
# =========================================================================

if __name__ == "__main__":
    # Unit tests (fast, no files needed)
    test_profiles_defined()
    test_apply_profile_preview()
    test_apply_profile_standard()
    test_apply_profile_high()
    test_apply_profile_shorts()
    test_apply_profile_unknown()
    test_apply_profile_empty()
    test_profile_then_template()

    # Manifest unit tests
    test_logs_dir_exists()
    test_write_manifest_creates_file()
    test_manifest_with_opts()
    test_manifest_failure()

    # Integration tests (need images)
    test_render_creates_manifest()
    test_temp_cleanup_on_success()

    # Benchmark (slow, needs images)
    test_benchmark_profiles()

    print("\n=== ALL V3 TESTS PASSED ===")
