from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from kola_multi_agent.agents.base import BaseAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.utils.paths import videos_dir
from kola_multi_agent.config.video_defaults import (
    SECONDS_PER_IMAGE, WIDTH, HEIGHT, FPS, IMAGE_ZOOM_MAX,
    IMAGE_FADE, VIDEO_FADE, CROSSFADE, CRF, PRESET,
)

logger = logging.getLogger(__name__)


class EditorAgent(BaseAgent):
    """Video editor agent — uses X.ตัดต่อวีดีโอ engine (ffmpeg-based)."""

    name = "editor"

    def run(self, task: Task, context: dict) -> TaskResult:
        logger.info("[TRACE][editor_agent] run() __file__=%s", __file__)
        images = context.get("images", [])
        clips_input = context.get("clips", [])
        logger.info("[TRACE][editor_agent] images=%d clips=%d audio=%s",
                    len(images), len(clips_input),
                    context.get("audio") or task.payload.get("audio") or "NONE")

        if not images and not clips_input:
            return TaskResult(
                task_type=TaskType.MAKE_VIDEO,
                success=False,
                message="no input images",
            )

        payload = task.payload or {}
        duration_per = float(payload.get("duration_per_image", SECONDS_PER_IMAGE))
        audio = payload.get("audio") or context.get("audio")

        # Auto-resolve audio from hint or auto-pick if none provided
        if not audio:
            audio_hint = payload.get("audio_hint") or ""
            if not audio_hint:
                # Try to extract hint from original prompt
                prompt = context.get("prompt", "")
                import re
                m = re.search(r"เพลง\s*(\S+)", prompt)
                if m:
                    audio_hint = m.group(1)
            if audio_hint:
                from kola_multi_agent.utils.paths import music_dir
                mdir = music_dir()
                if mdir.is_dir():
                    for mf in mdir.iterdir():
                        if mf.is_file() and mf.suffix.lower() in (".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a"):
                            if mf.stem in audio_hint or audio_hint in mf.stem:
                                audio = str(mf)
                                logger.info("auto-resolved audio from hint '%s': %s", audio_hint, mf.name)
                                break
            if not audio:
                try:
                    from kola_multi_agent.engines.video_engine import auto_pick_music
                    audio = auto_pick_music()
                    if audio:
                        logger.info("auto-picked music: %s", Path(audio).name)
                except Exception as e:
                    logger.warning("auto_pick_music failed: %s", e)

        if not audio and (payload.get("audio_hint") or ""):
            logger.warning(
                "audio_hint '%s' provided but no matching music found — proceeding without audio",
                payload.get("audio_hint"),
            )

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

        out_name = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-slideshow.mp4"
        out_path = videos_dir() / out_name
        audio_was_requested = audio is not None
        logger.info("[TRACE][editor_agent] output_path=%s", out_path)
        logger.info("[TRACE][editor_agent] audio=%s spi=%s", audio or "NONE", duration_per)
        logger.info("[TRACE][editor_agent] render_opts=%s", render_opts)

        try:
            from kola_multi_agent.engines.video_engine import (
                render_slideshow,
                render_from_clips,
            )
            logger.info("[TRACE][editor_agent] video_engine loaded from: %s",
                        render_slideshow.__module__)

            if clips_input:
                result = render_from_clips(
                    clips=clips_input,
                    audio=audio,
                    output=str(out_path),
                    options=render_opts,
                )
            else:
                result = render_slideshow(
                    images=images,
                    audio=audio,
                    output=str(out_path),
                    options=render_opts,
                )

            if result.success:
                logger.info("[OK] local video rendered: %s", result.output_path)
                return TaskResult(
                    task_type=TaskType.MAKE_VIDEO,
                    success=True,
                    data={"video": result.output_path},
                    message=result.message,
                )
            else:
                logger.error("[ERROR] render failed: %s", result.message)
                return TaskResult(
                    task_type=TaskType.MAKE_VIDEO,
                    success=False,
                    message=result.message,
                )
        except Exception as e:
            logger.error("[ERROR] render failed: %s", e)
            return self._fallback_subprocess(images, audio, str(out_path), render_opts)

    def _fallback_subprocess(
        self, images: list[str], audio: str | None, output: str, opts: dict
    ) -> TaskResult:
        """Fallback: call X.ตัดต่อวีดีโอ via subprocess if module import fails."""
        import json
        import subprocess
        import tempfile

        logger.warning("Falling back to subprocess render")

        xvideo_root = Path(r"E:\AI_System\apps\XVideoEditor\X.ตัดต่อวีดีโอ")
        ffmpeg = xvideo_root / "tools" / "ffmpeg" / "ffmpeg.exe"
        if not ffmpeg.is_file():
            return TaskResult(
                task_type=TaskType.MAKE_VIDEO,
                success=False,
                message="fallback failed: ffmpeg not found at X.ตัดต่อวีดีโอ",
            )

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                concat_list = Path(tmpdir) / "concat.txt"
                # Create simple clips from images
                clip_paths = []
                spi = opts.get("seconds_per_image", SECONDS_PER_IMAGE)
                for idx, img in enumerate(images[:30]):
                    if not Path(img).is_file():
                        continue
                    clip_out = str(Path(tmpdir) / f"clip_{idx:03d}.mp4")
                    w = opts.get("width", 1920)
                    h = opts.get("height", 1080)
                    fps_val = opts.get("fps", 30)
                    cmd = [
                        str(ffmpeg), "-y",
                        "-loop", "1", "-i", img,
                        "-t", str(spi),
                        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
                        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                        "-pix_fmt", "yuv420p", clip_out,
                    ]
                    subprocess.run(cmd, capture_output=True, timeout=120)
                    if Path(clip_out).is_file():
                        clip_paths.append(clip_out)

                if not clip_paths:
                    return TaskResult(
                        task_type=TaskType.MAKE_VIDEO, success=False,
                        message="fallback: no clips created",
                    )

                with open(concat_list, "w", encoding="utf-8") as f:
                    for cp in clip_paths:
                        f.write(f"file '{cp.replace(chr(92), '/')}'\n")

                # If audio provided, probe duration and loop clips to match
                audio_dur = 0.0
                if audio and Path(audio).is_file():
                    import subprocess as _sp2
                    ffprobe = str(ffmpeg).replace("ffmpeg.exe", "ffprobe.exe")
                    try:
                        p = _sp2.run(
                            [ffprobe, "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", audio],
                            capture_output=True, text=True, timeout=30,
                        )
                        audio_dur = float(p.stdout.strip()) if p.returncode == 0 else 0.0
                    except Exception:
                        audio_dur = 0.0

                    # Loop clips to fill audio duration
                    total_clip_dur = spi * len(clip_paths)
                    if audio_dur > 0 and total_clip_dur < audio_dur:
                        needed = int(audio_dur / spi)
                        if needed * spi < audio_dur:
                            needed += 1
                        import random as _rnd
                        original = list(clip_paths)
                        result_clips: list[str] = []
                        rnd_num = 0
                        while len(result_clips) < needed:
                            batch = list(original) if rnd_num == 0 else _rnd.sample(original, len(original))
                            result_clips.extend(batch[:needed - len(result_clips)])
                            rnd_num += 1
                        clip_paths = result_clips
                        # Rewrite concat list
                        with open(concat_list, "w", encoding="utf-8") as f:
                            for cp in clip_paths:
                                f.write(f"file '{cp.replace(chr(92), '/')}'\n")

                duration_limit = audio_dur if audio_dur > 0 else spi * len(clip_paths)
                cmd = [
                    str(ffmpeg), "-y",
                    "-f", "concat", "-safe", "0", "-i", str(concat_list),
                ]
                if audio and Path(audio).is_file():
                    cmd.extend(["-i", audio, "-map", "0:v", "-map", "1:a",
                                "-c:a", "aac", "-b:a", "192k"])
                else:
                    cmd.extend(["-map", "0:v", "-an"])
                cmd.extend([
                    "-c:v", "libx264",
                    "-preset", opts.get("preset", PRESET),
                    "-crf", str(opts.get("crf", CRF)),
                    "-pix_fmt", "yuv420p",
                    "-t", f"{duration_limit:.3f}",
                    output,
                ])
                subprocess.run(cmd, capture_output=True, timeout=300)

            out_file = Path(output)
            if not out_file.is_file() or out_file.stat().st_size <= 1024:
                return TaskResult(
                    task_type=TaskType.MAKE_VIDEO,
                    success=False,
                    message="fallback: output not created",
                )

            # Validate final MP4 container with ffprobe to avoid false-success on truncated files.
            try:
                from kola_multi_agent.engines.video_engine import _probe_duration, _resolve_ffprobe

                ffprobe = _resolve_ffprobe()
                actual_dur = _probe_duration(ffprobe, str(out_file))
            except Exception as e:
                logger.warning("fallback: ffprobe validation unavailable: %s", e)
                actual_dur = 0.0

            if actual_dur <= 1.0:
                return TaskResult(
                    task_type=TaskType.MAKE_VIDEO,
                    success=False,
                    message=f"fallback: invalid video output (duration {actual_dur:.2f}s)",
                )

            logger.info("[OK] local video rendered (fallback): %s", output)
            return TaskResult(
                task_type=TaskType.MAKE_VIDEO,
                success=True,
                data={"video": output, "duration_seconds": round(actual_dur, 2)},
                message="video created (fallback subprocess)",
            )
        except Exception as e:
            logger.error("[ERROR] fallback render failed: %s", e)
            return TaskResult(
                task_type=TaskType.MAKE_VIDEO, success=False,
                message=f"fallback render failed: {e}",
            )
