"""Full Pipeline Test — run_pipeline() end-to-end.

ทดสอบครบทุกสเต็บ:
1. โคล่าเขียน prompt → ไปสร้างภาพ AI บน perchance (beautiful-generate.js)
2. รอ generate เสร็จ → ดาวน์โหลดภาพจริงจาก embed iframes (download-all-images.js)
3. สร้างวิดีโอ slideshow + เพลง (video_engine)
4. ส่งแจ้งเตือน Telegram (telegram_adapter)

Usage:
    python run_full_pipeline_test.py
"""
import logging
import sys
import os
import time

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("pipeline_test")


def main():
    from pathlib import Path

    content_images = Path(__file__).parent / "content" / "images"

    # ── Clean old images ──
    if content_images.exists():
        for f in list(content_images.glob("ai-image-*")) + list(content_images.glob("*-fallback-*")):
            f.unlink()
            logger.info("  removed old: %s", f.name)

    # ── Run full pipeline: สร้างภาพ → ทำวิดีโอ → ส่ง Telegram ──
    logger.info("=" * 60)
    logger.info("FULL PIPELINE: สร้างภาพ AI + ทำวิดีโอ + ส่ง Telegram")
    logger.info("=" * 60)

    from kola_multi_agent.orchestrator import run_pipeline

    # Use first available music file
    music_dir = Path(__file__).parent / "content" / "music"
    audio_file = None
    if music_dir.exists():
        for ext in ("*.mp3", "*.wav", "*.m4a"):
            found = list(music_dir.glob(ext))
            if found:
                audio_file = str(found[0])
                logger.info("Using audio: %s", Path(audio_file).name)
                break

    result = run_pipeline(
        "สร้างภาพ AI สาวสวยในชุดกิโมโน ริมสวนญี่ปุ่น 6 รูป แล้วทำวิดีโอ แล้วส่ง Telegram",
        phase=2,
        telegram_target="7418073962",
        audio=audio_file,
    )

    # Print summary
    print("\n" + result.summary())

    # Detailed results
    print("\n--- Details ---")
    print(f"Success: {result.success}")
    print(f"Status: {result.status}")
    print(f"Images: {result.images_created}")
    for p in result.image_paths:
        if Path(p).exists():
            sz = round(Path(p).stat().st_size / 1024)
            print(f"  {Path(p).name} ({sz} KB)")
    print(f"Video: {result.video_path}")
    if result.video_path and Path(result.video_path).exists():
        vsz = round(Path(result.video_path).stat().st_size / 1024)
        print(f"  Video size: {vsz} KB")
    print(f"Telegram sent: {result.telegram_sent}")
    print(f"Total time: {result.total_time:.1f}s")
    if result.errors:
        print(f"Errors: {result.errors}")


if __name__ == "__main__":
    main()
