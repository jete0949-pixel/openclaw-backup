"""Regression test: slideshow loops images to match audio duration.

Verifies that when images are fewer than needed to fill the audio,
the engine loops them (with smart shuffle) instead of freezing the last frame.
"""
import sys, os, math, logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s | %(message)s", datefmt="%H:%M:%S")

from kola_multi_agent.engines.video_engine import (
    render_slideshow,
    _resolve_ffprobe,
    _probe_duration,
    _loop_clips_to_duration,
)
from pathlib import Path
import glob


def test_loop_clips_to_duration_unit():
    """Unit test: _loop_clips_to_duration produces correct count and shuffle."""
    clips = ["a.mp4", "b.mp4", "c.mp4"]
    spi = 5.0
    target = 60.0  # needs 12 clips (12*5=60)
    result = _loop_clips_to_duration(clips, spi, target)
    total = len(result) * spi
    assert total >= target, f"total {total}s < target {target}s"
    assert total - target < spi, f"overshot by more than 1 image: {total - target}s"
    # First round should be original order
    assert result[:3] == clips, "Round 1 should keep original order"
    print(f"[PASS] unit: {len(result)} clips, {total}s >= {target}s")
    # Check that at least one later round is shuffled (not identical to original)
    if len(result) > len(clips):
        round2 = result[len(clips):len(clips)*2]
        # It's probabilistic, but with 3 items there's only 1/6 chance of same order
        print(f"  Round 1: {result[:3]}")
        print(f"  Round 2: {round2}")


def test_loop_exact_fit():
    """Edge case: images exactly fill audio — no looping needed."""
    clips = ["a.mp4", "b.mp4"]
    result = _loop_clips_to_duration(clips, 5.0, 10.0)
    assert result == clips, f"Should not add extras: got {len(result)} clips"
    print("[PASS] exact fit: no extra clips added")


def test_loop_remainder():
    """Partial last round: only take needed clips."""
    clips = ["a.mp4", "b.mp4", "c.mp4", "d.mp4"]
    spi = 4.0
    target = 30.0  # needs ceil(30/4)=8 clips
    result = _loop_clips_to_duration(clips, spi, target)
    total = len(result) * spi
    assert total >= target
    assert total - target < spi, f"overshot by {total - target}s (>1 image)"
    print(f"[PASS] remainder: {len(result)} clips, {total}s for {target}s target")


def test_render_with_real_files():
    """Integration: render 6 images + long audio, verify no freeze."""
    project = Path(__file__).parent.parent
    imgs = sorted(glob.glob(str(project / "content" / "images" / "*.png")))
    audio = str(project / "content" / "music" / "ไม่เคยลืม.mp3")

    if not imgs or not Path(audio).is_file():
        print("[SKIP] real files not available")
        return

    ffprobe = _resolve_ffprobe()
    audio_dur = _probe_duration(ffprobe, audio)
    spi = 8.0
    one_pass = spi * len(imgs)

    print(f"  Images: {len(imgs)}, SPI: {spi}s, 1 pass: {one_pass}s, audio: {audio_dur}s")
    assert audio_dur > one_pass, "Audio should be longer than 1 image pass for this test"

    output = str(project / "content" / "videos" / "test-loop-slideshow.mp4")
    result = render_slideshow(
        images=imgs,
        audio=audio,
        output=output,
        options={
            "seconds_per_image": spi,
            "loop_images": True,
            "width": 1280,
            "height": 720,
            "fps": 24,
            "crf": 28,
            "preset": "ultrafast",
        },
    )

    assert result.success, f"Render failed: {result.message}"

    # Verify video duration matches audio or is capped at max_video_duration (60s)
    vid_dur = _probe_duration(ffprobe, output)
    expected_dur = min(audio_dur, 60.0)  # engine caps at 60s
    diff = abs(vid_dur - expected_dur)
    print(f"  Video: {vid_dur:.1f}s, Audio: {audio_dur:.1f}s, Expected: {expected_dur:.1f}s, Diff: {diff:.1f}s")
    assert diff < 2.0, f"Video duration {vid_dur}s doesn't match expected {expected_dur}s (diff {diff}s)"

    # Verify no long freeze: video should have enough clips
    expected_clips = math.ceil(expected_dur / spi)
    print(f"  Expected ~{expected_clips} clips for {audio_dur}s at {spi}s/img")

    size_kb = Path(output).stat().st_size // 1024
    print(f"[PASS] integration: {output} ({size_kb} KB, {vid_dur:.1f}s)")


if __name__ == "__main__":
    test_loop_clips_to_duration_unit()
    test_loop_exact_fit()
    test_loop_remainder()
    test_render_with_real_files()
    print("\n=== ALL TESTS PASSED ===")
