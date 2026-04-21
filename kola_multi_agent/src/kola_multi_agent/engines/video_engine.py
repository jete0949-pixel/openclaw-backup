"""video_engine.py — Core render engine extracted from X.ตัดต่อวีดีโอ.

Provides headless (no-GUI) ffmpeg-based video rendering functions for Kola.
Uses the bundled ffmpeg from X.ตัดต่อวีดีโอ or falls back to system PATH.
Supports NVIDIA NVENC GPU encoding with automatic fallback to CPU (libx264).
"""
from __future__ import annotations

import glob
import json
import logging
import os
import random
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

logger = logging.getLogger(__name__)

# ---- Paths to X.ตัดต่อวีดีโอ bundled ffmpeg ------------------------------------

XVIDEO_ROOT = Path(r"E:\AI_System\apps\XVideoEditor\X.ตัดต่อวีดีโอ")
BUNDLED_FFMPEG = XVIDEO_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
BUNDLED_FFPROBE = XVIDEO_ROOT / "tools" / "ffmpeg" / "ffprobe.exe"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".ts", ".flv"}
AUDIO_EXTS = {".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a", ".wma"}

# ---- Output templates -------------------------------------------------------

OUTPUT_TEMPLATES: dict[str, dict] = {
    "youtube_16_9": {"width": 1920, "height": 1080, "fps": 30},
    "shorts_9_16":  {"width": 1080, "height": 1920, "fps": 30},
    "square_1_1":   {"width": 1080, "height": 1080, "fps": 30},
}

# ---- Quality profiles -------------------------------------------------------

QUALITY_PROFILES: dict[str, dict] = {
    "preview": {
        "width": 640, "height": 360, "crf": 28,
        "preset": "ultrafast", "seconds_per_image": 3.0,
    },
    "standard": {
        "width": 1280, "height": 720, "crf": 23,
        "preset": "fast", "seconds_per_image": 6.0,
    },
    "high": {
        "width": 1920, "height": 1080, "crf": 20,
        "preset": "fast", "seconds_per_image": 8.0,
    },
    "shorts": {
        "width": 1080, "height": 1920, "crf": 20,
        "preset": "fast", "seconds_per_image": 8.0,
    },
}


def _resolve_ffmpeg() -> str:
    """Return path to ffmpeg — bundled first, then system PATH."""
    if BUNDLED_FFMPEG.is_file():
        return str(BUNDLED_FFMPEG)
    system = shutil.which("ffmpeg")
    if system:
        return system
    raise FileNotFoundError(
        f"ffmpeg not found. Expected at {BUNDLED_FFMPEG} or in system PATH."
    )


def _resolve_ffprobe() -> str:
    if BUNDLED_FFPROBE.is_file():
        return str(BUNDLED_FFPROBE)
    system = shutil.which("ffprobe")
    if system:
        return system
    raise FileNotFoundError(
        f"ffprobe not found. Expected at {BUNDLED_FFPROBE} or in system PATH."
    )


# ---- Data classes -----------------------------------------------------------

@dataclass
class RenderOptions:
    """Options for render calls."""
    width: int = 1920
    height: int = 1080
    fps: int = 30
    seconds_per_image: float = 8.0
    image_zoom_max: float = 1.15
    image_fade: float = 0.4
    keep_aspect: bool = True
    crf: int = 20
    preset: str = "fast"
    video_fade: float = 0.5
    crossfade: float = 0.0
    audio_fade: float = 0.0
    loop_images: bool = True
    max_video_duration: float = 0.0  # cap video length (seconds); 0 = no cap (match audio)
    # Title overlay
    title_text: str = ""
    title_font_size: int = 64
    title_color: str = "white"
    title_bg_color: str = "black@0.5"
    title_position: str = "center"       # center | top | bottom
    title_duration: float = 4.0          # seconds to show title
    title_fade: float = 1.0              # fade in/out for title
    # Output template name (overrides width/height/fps if set)
    template: str = ""
    # Quality profile name (overrides width/height/crf/preset/seconds_per_image)
    profile: str = ""
    # Keep debug temp files on failure
    keep_debug_temp: bool = False


@dataclass
class RenderResult:
    """Result of a render operation."""
    success: bool
    output_path: str = ""
    message: str = ""
    duration_seconds: float = 0.0


# ---- Low-level helpers ------------------------------------------------------

def _run(cmd: list[str], timeout: int = 600) -> tuple[int, str]:
    """Run a command and return (return_code, combined_output)."""
    logger.debug("CMD: %s", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            logger.warning("ffmpeg rc=%d: %s", proc.returncode, out[-500:])
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        return -1, "ffmpeg timed out"
    except Exception as e:
        return -1, str(e)


# ---- GPU / NVENC detection --------------------------------------------------

# CPU preset ↔ NVENC preset mapping
_NVENC_PRESET_MAP: dict[str, str] = {
    "ultrafast": "p1",
    "superfast": "p1",
    "veryfast":  "p2",
    "faster":    "p3",
    "fast":      "p4",
    "medium":    "p5",
    "slow":      "p5",
    "slower":    "p6",
    "veryslow":  "p7",
    # Pass through native NVENC presets as-is
    "p1": "p1", "p2": "p2", "p3": "p3", "p4": "p4",
    "p5": "p5", "p6": "p6", "p7": "p7",
}

_gpu_cache: dict[str, bool | None] = {"nvenc": None, "cuda": None}


def _detect_nvenc(ffmpeg: str) -> bool:
    """Check if h264_nvenc encoder is available and working.

    Result is cached after first call.
    """
    if _gpu_cache["nvenc"] is not None:
        return _gpu_cache["nvenc"]

    try:
        rc, out = _run([
            ffmpeg, "-hide_banner", "-f", "lavfi", "-i", "nullsrc=s=256x256:d=0.1",
            "-c:v", "h264_nvenc", "-preset", "p1",
            "-f", "null", "-" if os.name != "nt" else "NUL",
        ], timeout=15)
        available = rc == 0
    except Exception:
        available = False

    _gpu_cache["nvenc"] = available
    if available:
        logger.info("[OK] NVENC enabled — NVIDIA GPU encoder detected")
    else:
        logger.info("[FALLBACK] CPU encoder used — NVENC not available")
    return available


def _detect_cuda(ffmpeg: str) -> bool:
    """Check if CUDA hardware acceleration is available.

    Result is cached after first call.
    """
    if _gpu_cache["cuda"] is not None:
        return _gpu_cache["cuda"]

    try:
        rc, out = _run([ffmpeg, "-hide_banner", "-hwaccels"], timeout=10)
        available = rc == 0 and "cuda" in out.lower()
    except Exception:
        available = False

    _gpu_cache["cuda"] = available
    if available:
        logger.info("[OK] CUDA decode enabled")
    return available


def _get_encoder_args(opts: "RenderOptions", quality: str = "final") -> list[str]:
    """Return encoder arguments — NVENC if available, else libx264.

    Args:
        opts: RenderOptions with crf/preset settings.
        quality: 'final' for output render, 'intermediate' for temp clips.

    Returns:
        List of ffmpeg args like ["-c:v", "h264_nvenc", "-preset", "p5", ...].
    """
    ffmpeg = _resolve_ffmpeg()
    use_nvenc = _detect_nvenc(ffmpeg)

    if use_nvenc:
        # Map CPU preset to NVENC preset
        nvenc_preset = _NVENC_PRESET_MAP.get(opts.preset, "p4")

        if quality == "intermediate":
            # Fast encode for temp clips — speed matters most
            return [
                "-c:v", "h264_nvenc",
                "-preset", "p1",
                "-rc", "constqp", "-qp", "28",
                "-pix_fmt", "yuv420p",
            ]
        else:
            # Final output — quality matters
            # NVENC uses -cq (constant quality) instead of -crf
            return [
                "-c:v", "h264_nvenc",
                "-preset", nvenc_preset,
                "-rc", "vbr",
                "-cq", str(opts.crf),
                "-b:v", "0",
                "-pix_fmt", "yuv420p",
            ]
    else:
        # CPU fallback
        if quality == "intermediate":
            return [
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "28",
                "-pix_fmt", "yuv420p",
            ]
        else:
            return [
                "-c:v", "libx264",
                "-preset", opts.preset,
                "-crf", str(opts.crf),
                "-pix_fmt", "yuv420p",
            ]


def _get_hwaccel_input_args() -> list[str]:
    """Return hwaccel input arguments if CUDA is available."""
    try:
        ffmpeg = _resolve_ffmpeg()
        if _detect_cuda(ffmpeg):
            return ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    except FileNotFoundError:
        pass
    return []


def gpu_status() -> dict:
    """Return current GPU acceleration status.

    Returns:
        Dict with 'nvenc', 'cuda', 'encoder', 'hwaccel' keys.
    """
    try:
        ffmpeg = _resolve_ffmpeg()
        nvenc = _detect_nvenc(ffmpeg)
        cuda = _detect_cuda(ffmpeg)
    except FileNotFoundError:
        nvenc = False
        cuda = False
    return {
        "nvenc": nvenc,
        "cuda": cuda,
        "encoder": "h264_nvenc" if nvenc else "libx264",
        "hwaccel": "cuda" if cuda else "none",
    }


def _probe_duration(ffprobe: str, media_path: str) -> float:
    """Probe media duration in seconds."""
    cmd = [
        ffprobe, "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        media_path,
    ]
    rc, out = _run(cmd, timeout=30)
    if rc == 0:
        try:
            return float(out.strip())
        except ValueError:
            pass
    return 0.0


def _preprocess_image_to_clip(
    ffmpeg: str,
    image_path: str,
    output_path: str,
    opts: RenderOptions,
) -> int:
    """Convert a still image into a video clip with Ken Burns zoom + fade.

    Extracted from X.ตัดต่อวีดีโอ `preprocess_image_to_clip`.
    """
    w, h, fps = opts.width, opts.height, opts.fps
    spi = opts.seconds_per_image
    zoom_max = max(1.0, opts.image_zoom_max)
    fade_d = min(opts.image_fade, spi / 2.0)
    frames = max(1, round(spi * fps))
    zoom_step = (zoom_max - 1.0) / frames if frames > 1 else 0

    # 4x overscale for ultra-smooth zoom
    ow, oh = w * 4, h * 4

    vf_parts = []
    if opts.keep_aspect:
        vf_parts.append(
            f"scale={ow}:{oh}:force_original_aspect_ratio=decrease,"
            f"pad={ow}:{oh}:(ow-iw)/2:(oh-ih)/2:black"
        )
    else:
        vf_parts.append(f"scale={ow}:{oh}")

    vf_parts.append(
        f"zoompan=z='min(zoom+{zoom_step:.6f},{zoom_max:.4f})'"
        f":d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":s={w}x{h}:fps={fps}"
    )

    if fade_d > 0:
        fade_out_start = max(0.0, spi - fade_d)
        vf_parts.append(f"fade=t=in:st=0:d={fade_d:.3f}")
        vf_parts.append(f"fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f}")

    vf_parts.append("format=yuv420p")
    vf = ",".join(vf_parts)

    encoder_args = _get_encoder_args(opts, quality="intermediate")
    cmd = [
        ffmpeg, "-y",
        "-loop", "1",
        "-i", image_path,
        "-t", f"{spi:.3f}",
        "-vf", vf,
        "-an",
    ] + encoder_args + [output_path]
    rc, _ = _run(cmd)
    return rc


# ---- Loop helper ------------------------------------------------------------

def _loop_clips_to_duration(
    clip_paths: list[str],
    seconds_per_image: float,
    target_duration: float,
) -> list[str]:
    """Repeat clip list (with smart shuffle) until total >= *target_duration*.

    Round 1 keeps the original order.
    Subsequent rounds shuffle clips so the loop isn't obviously repetitive.
    If the final round would overshoot, only take enough clips to just
    cover (or slightly exceed) the target duration.
    """
    needed = int(target_duration / seconds_per_image)
    # Add one extra clip so we never fall short
    if needed * seconds_per_image < target_duration:
        needed += 1

    original = list(clip_paths)
    n = len(original)
    result: list[str] = []
    round_num = 0

    while len(result) < needed:
        if round_num == 0:
            batch = list(original)
        else:
            batch = list(original)
            random.shuffle(batch)
        remaining = needed - len(result)
        result.extend(batch[:remaining])
        round_num += 1

    return result


def apply_template(opts: RenderOptions) -> RenderOptions:
    """If *opts.template* names a known template, override width/height/fps."""
    if opts.template and opts.template in OUTPUT_TEMPLATES:
        tmpl = OUTPUT_TEMPLATES[opts.template]
        opts.width = tmpl["width"]
        opts.height = tmpl["height"]
        opts.fps = tmpl["fps"]
        logger.info("[OK] applied template '%s' (%dx%d @%dfps)",
                     opts.template, opts.width, opts.height, opts.fps)
    elif opts.template:
        logger.warning("Unknown template '%s', ignoring. Known: %s",
                        opts.template, list(OUTPUT_TEMPLATES.keys()))
    return opts


def apply_profile(opts: RenderOptions) -> RenderOptions:
    """If *opts.profile* names a known quality profile, override settings.

    Profile is applied BEFORE template, so template can further override
    width/height/fps if both are set.
    """
    if opts.profile and opts.profile in QUALITY_PROFILES:
        prof = QUALITY_PROFILES[opts.profile]
        for k, v in prof.items():
            setattr(opts, k, v)
        logger.info("[OK] applied profile '%s' (%dx%d crf=%d %s %.0fs/img)",
                     opts.profile, opts.width, opts.height, opts.crf,
                     opts.preset, opts.seconds_per_image)
    elif opts.profile:
        logger.warning("Unknown profile '%s', ignoring. Known: %s",
                        opts.profile, list(QUALITY_PROFILES.keys()))
    return opts


# ---- Manifest log -----------------------------------------------------------

def _logs_dir() -> Path:
    """Return (and create) the content/logs directory."""
    try:
        from kola_multi_agent.utils.paths import project_root
        d = project_root() / "content" / "logs"
    except Exception:
        d = Path("content") / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_manifest(
    *,
    job_id: str,
    images: list[str],
    audio: str | None,
    profile: str,
    encoder: str,
    render_time: float,
    output_path: str,
    file_size_kb: int,
    duration_seconds: float,
    success: bool,
    message: str = "",
    opts: RenderOptions | None = None,
) -> str:
    """Write a JSON manifest log for a render job.

    Returns the manifest file path.
    """
    manifest = {
        "job_id": job_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "success": success,
        "message": message,
        "input": {
            "images": [os.path.basename(p) for p in images],
            "image_count": len(images),
            "audio": os.path.basename(audio) if audio else None,
        },
        "settings": {
            "profile": profile or "custom",
            "width": opts.width if opts else 0,
            "height": opts.height if opts else 0,
            "fps": opts.fps if opts else 0,
            "crf": opts.crf if opts else 0,
            "preset": opts.preset if opts else "",
            "seconds_per_image": opts.seconds_per_image if opts else 0,
            "template": opts.template if opts else "",
        },
        "output": {
            "path": output_path,
            "file_size_kb": file_size_kb,
            "duration_seconds": round(duration_seconds, 1),
        },
        "performance": {
            "encoder": encoder,
            "render_time_seconds": round(render_time, 2),
        },
    }
    log_path = _logs_dir() / f"job-{job_id}.json"
    try:
        log_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("[OK] manifest log: %s", log_path)
    except Exception as e:
        logger.warning("Failed to write manifest log: %s", e)
    return str(log_path)


def _build_title_clip(
    ffmpeg: str,
    output_path: str,
    opts: RenderOptions,
) -> int:
    """Create a short title card clip with text overlay using ffmpeg drawtext.

    Returns ffmpeg exit code (0 = success).
    """
    w, h, fps = opts.width, opts.height, opts.fps
    dur = opts.title_duration
    text = opts.title_text.replace("'", "'\\''").replace(":", "\\:")
    font_size = opts.title_font_size
    color = opts.title_color
    bg = opts.title_bg_color
    fade_d = min(opts.title_fade, dur / 2.0)

    # Position mapping
    if opts.title_position == "top":
        y_expr = f"{h // 8}"
    elif opts.title_position == "bottom":
        y_expr = f"{h - h // 8 - font_size}"
    else:
        y_expr = "(h-text_h)/2"

    x_expr = "(w-text_w)/2"

    # Resolve font — use explicit path on Windows to avoid fontconfig
    font_clause = ""
    if os.name == "nt":
        for candidate in (
            r"C\:/Windows/Fonts/arial.ttf",
            r"C\:/Windows/Fonts/segoeui.ttf",
            r"C\:/Windows/Fonts/tahoma.ttf",
        ):
            real = candidate.replace("C\\:", "C:")
            if Path(real).is_file():
                font_clause = f":fontfile='{candidate}'"
                break

    # Drawtext filter
    dt = (
        f"drawtext=text='{text}'"
        f":fontsize={font_size}:fontcolor={color}"
        f":x={x_expr}:y={y_expr}"
        f":box=1:boxcolor={bg}:boxborderw=20"
        f"{font_clause}"
    )

    vf_parts = [dt, "format=yuv420p"]
    if fade_d > 0:
        vf_parts.insert(0, f"fade=t=in:st=0:d={fade_d:.3f}")
        fade_out_start = max(0, dur - fade_d)
        vf_parts.insert(1, f"fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f}")

    vf = ",".join(vf_parts)

    encoder_args = _get_encoder_args(opts, quality="intermediate")
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi",
        "-i", f"color=c=black:s={w}x{h}:r={fps}:d={dur:.3f}",
        "-vf", vf,
        "-an",
    ] + encoder_args + [output_path]
    rc, _ = _run(cmd, timeout=60)
    return rc


# ---- Auto music picker ------------------------------------------------------

def auto_pick_music(
    music_dir: str | Path | None = None,
    strategy: str = "random",
) -> str | None:
    """Pick a music file from the music directory.

    Args:
        music_dir: Directory to scan. Defaults to content/music/.
        strategy: 'random' or 'first'.

    Returns:
        Absolute path to a music file, or None if directory is empty.
    """
    if music_dir is None:
        from kola_multi_agent.utils.paths import music_dir as _md
        music_dir = _md()
    music_dir = Path(music_dir)
    if not music_dir.is_dir():
        logger.warning("Music directory not found: %s", music_dir)
        return None

    tracks: list[Path] = []
    for f in sorted(music_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in AUDIO_EXTS:
            tracks.append(f)

    if not tracks:
        logger.warning("No music files found in %s", music_dir)
        return None

    if strategy == "first":
        pick = tracks[0]
    else:
        pick = random.choice(tracks)

    logger.info("[OK] auto picked music: %s", pick.name)
    return str(pick)


def list_music(music_dir: str | Path | None = None) -> list[str]:
    """Return sorted list of all music file paths in the music directory."""
    if music_dir is None:
        from kola_multi_agent.utils.paths import music_dir as _md
        music_dir = _md()
    music_dir = Path(music_dir)
    if not music_dir.is_dir():
        return []
    return sorted(
        str(f) for f in music_dir.iterdir()
        if f.is_file() and f.suffix.lower() in AUDIO_EXTS
    )


# ---- Batch render -----------------------------------------------------------

@dataclass
class BatchResult:
    """Result of a batch render operation."""
    total: int = 0
    success: int = 0
    failed: int = 0
    results: list[RenderResult] = field(default_factory=list)


def batch_render(
    images: list[str],
    music_files: list[str] | None = None,
    output_dir: str = "",
    options: dict | None = None,
    templates: list[str] | None = None,
) -> BatchResult:
    """Render multiple videos — one per music file × template combination.

    Args:
        images: List of image file paths.
        music_files: List of audio files. If None, auto-discovers from content/music/.
        output_dir: Directory for output videos.
        options: Base RenderOptions overrides.
        templates: List of template names. If None, renders with current options only.

    Returns:
        BatchResult with per-job results.
    """
    if not images:
        logger.error("[ERROR] batch_render: no images")
        return BatchResult()

    if music_files is None:
        music_files = list_music()
    if not music_files:
        logger.error("[ERROR] batch_render: no music files found")
        return BatchResult()

    if not output_dir:
        from kola_multi_agent.utils.paths import videos_dir
        output_dir = str(videos_dir())
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    template_list = templates or [""]
    jobs: list[tuple[str, str, str]] = []  # (audio, template, output)
    for audio in music_files:
        audio_stem = Path(audio).stem
        for tmpl in template_list:
            suffix = f"-{tmpl}" if tmpl else ""
            out_name = f"batch-{audio_stem}{suffix}.mp4"
            out_path = os.path.join(output_dir, out_name)
            jobs.append((audio, tmpl, out_path))

    batch = BatchResult(total=len(jobs))
    logger.info("[OK] batch_render: %d jobs (%d music × %d templates)",
                len(jobs), len(music_files), len(template_list))

    for idx, (audio, tmpl, out_path) in enumerate(jobs):
        logger.info("Batch job %d/%d: %s [%s]",
                     idx + 1, len(jobs), Path(audio).name, tmpl or "default")
        job_opts = dict(options or {})
        if tmpl:
            job_opts["template"] = tmpl
        result = render_slideshow(
            images=images,
            audio=audio,
            output=out_path,
            options=job_opts,
        )
        batch.results.append(result)
        if result.success:
            batch.success += 1
        else:
            batch.failed += 1
            logger.warning("Batch job %d failed: %s", idx + 1, result.message)

    logger.info("[OK] batch_render complete: %d/%d succeeded", batch.success, batch.total)
    return batch


# ---- Public API -------------------------------------------------------------

def render_slideshow(
    images: list[str],
    audio: str | None = None,
    output: str = "",
    options: dict | None = None,
) -> RenderResult:
    """Render a slideshow video from a list of image paths.

    Args:
        images: List of image file paths (png/jpg/webp).
        audio: Optional audio file path.
        output: Output mp4 path. Auto-generated if empty.
        options: Dict of RenderOptions fields to override.

    Returns:
        RenderResult with success flag and output path.
    """
    if not images:
        logger.error("[ERROR] render failed: no images provided")
        return RenderResult(success=False, message="no images provided")

    opts = RenderOptions()
    if options:
        for k, v in options.items():
            if hasattr(opts, k):
                setattr(opts, k, v)

    # Apply quality profile first, then template (template overrides resolution)
    opts = apply_profile(opts)
    opts = apply_template(opts)

    # Validate images exist
    valid_images = [p for p in images if Path(p).is_file()]
    if not valid_images:
        logger.error("[ERROR] render failed: none of the %d image paths exist", len(images))
        return RenderResult(success=False, message="all image paths are missing")

    # Validate audio if provided
    if audio and not Path(audio).is_file():
        logger.warning("Audio file not found: %s — rendering without audio", audio)
        audio = None

    try:
        ffmpeg = _resolve_ffmpeg()
        ffprobe = _resolve_ffprobe()
    except FileNotFoundError as e:
        logger.error("[ERROR] render failed: %s", e)
        return RenderResult(success=False, message=str(e))

    logger.info("Using ffmpeg: %s", ffmpeg)

    job_id = uuid.uuid4().hex[:8]
    t0 = time.perf_counter()
    tmpdir = tempfile.mkdtemp(prefix="kola_render_")
    render_ok = False

    try:
        # Step 1: Convert each image to a video clip (Ken Burns zoom + fade)
        clip_paths = []
        for idx, img_path in enumerate(valid_images):
            clip_out = os.path.join(tmpdir, f"clip_{idx:03d}.mp4")
            logger.info("Processing image %d/%d: %s", idx + 1, len(valid_images), Path(img_path).name)
            rc = _preprocess_image_to_clip(ffmpeg, img_path, clip_out, opts)
            if rc != 0:
                logger.warning("Image preprocessing failed for %s, skipping", img_path)
                continue
            clip_paths.append(clip_out)

        if not clip_paths:
            logger.error("[ERROR] render failed: all image preprocessing failed")
            return RenderResult(success=False, message="all image preprocessing failed")

        # Step 1.5: Build title card clip (kept separate until after looping)
        title_clip_path: str | None = None
        title_dur = 0.0
        if opts.title_text:
            title_clip_path = os.path.join(tmpdir, "title_card.mp4")
            logger.info("Creating title card: '%s'", opts.title_text)
            rc = _build_title_clip(ffmpeg, title_clip_path, opts)
            if rc == 0:
                title_dur = opts.title_duration
                logger.info("[OK] title card added (%.1fs)", title_dur)
            else:
                logger.warning("Title card creation failed, continuing without title")
                title_clip_path = None

        # Step 2: Determine audio duration if present
        audio_duration = 0.0
        if audio:
            audio_duration = _probe_duration(ffprobe, audio)
            if audio_duration <= 0:
                logger.warning("Could not probe audio duration, ignoring audio")
                audio = None

        # Step 2.5: Loop image clips to fill audio duration (smart shuffle)
        #   Account for title card duration so images fill remaining time.
        #   Cap at max_video_duration if set.
        image_budget = (audio_duration - title_dur) if audio_duration > 0 else 0
        if opts.max_video_duration > 0 and image_budget > opts.max_video_duration:
            logger.info(
                "[OK] audio %.0fs exceeds max_video_duration %.0fs — capping",
                audio_duration, opts.max_video_duration,
            )
            image_budget = opts.max_video_duration - title_dur
        total_clip_duration = opts.seconds_per_image * len(clip_paths)
        if (
            opts.loop_images
            and audio
            and image_budget > 0
            and total_clip_duration < image_budget
        ):
            clip_paths = _loop_clips_to_duration(
                clip_paths, opts.seconds_per_image, image_budget,
            )
            total_clip_duration = opts.seconds_per_image * len(clip_paths)
            logger.info(
                "[OK] slideshow looped to match audio duration "
                "(%d clips, ~%.0fs video vs %.0fs audio)",
                len(clip_paths), total_clip_duration + title_dur, audio_duration,
            )

        # Prepend title clip now (after looping, so it's not shuffled)
        if title_clip_path:
            clip_paths.insert(0, title_clip_path)
            total_clip_duration += title_dur

        # Step 3: Concatenate clips
        use_crossfade = opts.crossfade > 0 and len(clip_paths) > 1

        if use_crossfade and len(clip_paths) <= 50:
            # Crossfade mode via xfade filter
            cf_d = min(opts.crossfade, opts.seconds_per_image / 2.0)
            filter_parts = []
            for i in range(len(clip_paths)):
                filter_parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")

            cur_label = "v0"
            cur_dur = opts.seconds_per_image
            for i in range(1, len(clip_paths)):
                offset = max(0.0, cur_dur - cf_d)
                out_label = f"vxf{i}"
                filter_parts.append(
                    f"[{cur_label}][v{i}]xfade=transition=fade:duration={cf_d:.3f}"
                    f":offset={offset:.3f}[{out_label}]"
                )
                cur_label = out_label
                cur_dur = cur_dur + opts.seconds_per_image - cf_d

            # Video fade in/out
            ref_dur = audio_duration if audio_duration > 0 else cur_dur
            fade_d = min(opts.video_fade, ref_dur / 2.0) if opts.video_fade > 0 else 0
            if fade_d > 0:
                fade_out_start = max(0.0, ref_dur - fade_d)
                filter_parts.append(
                    f"[{cur_label}]fade=t=in:st=0:d={fade_d:.3f},"
                    f"fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f}[vout]"
                )
                map_label = "[vout]"
            else:
                map_label = f"[{cur_label}]"

            filter_complex = ";".join(filter_parts)

            encoder_args = _get_encoder_args(opts, quality="final")
            cmd = [ffmpeg, "-y"]
            for cp in clip_paths:
                cmd.extend(["-i", cp])
            if audio:
                cmd.extend(["-i", audio])
            cmd.extend(["-filter_complex", filter_complex, "-map", map_label])
            if audio:
                cmd.extend(["-map", f"{len(clip_paths)}:a", "-c:a", "aac", "-b:a", "192k"])
            else:
                cmd.append("-an")
            duration_limit = audio_duration if audio_duration > 0 else cur_dur
            # Apply max_video_duration cap
            if opts.max_video_duration > 0 and duration_limit > opts.max_video_duration:
                duration_limit = opts.max_video_duration
            cmd.extend(encoder_args)
            cmd.extend([
                "-t", f"{duration_limit:.3f}",
                output,
            ])
        else:
            # Concat demuxer mode (no crossfade, supports unlimited clips)
            concat_list = os.path.join(tmpdir, "concat.txt")
            with open(concat_list, "w", encoding="utf-8") as f:
                for cp in clip_paths:
                    cp_norm = cp.replace("\\", "/")
                    f.write(f"file '{cp_norm}'\n")

            # Video fade
            duration_limit = audio_duration if audio_duration > 0 else total_clip_duration
            # Apply max_video_duration cap
            if opts.max_video_duration > 0 and duration_limit > opts.max_video_duration:
                duration_limit = opts.max_video_duration
            fade_d = min(opts.video_fade, duration_limit / 2.0) if opts.video_fade > 0 else 0
            vf_args = []
            if fade_d > 0:
                fade_out_start = max(0.0, duration_limit - fade_d)
                vf_args = [
                    "-vf",
                    f"fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f}",
                ]

            cmd = [
                ffmpeg, "-y",
                "-f", "concat", "-safe", "0",
                "-i", concat_list,
            ]
            if audio:
                cmd.extend(["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"])
            else:
                cmd.extend(["-map", "0:v", "-an"])
            cmd.extend(vf_args)
            encoder_args = _get_encoder_args(opts, quality="final")
            cmd.extend(encoder_args)
            cmd.extend([
                "-t", f"{duration_limit:.3f}",
                output,
            ])

        logger.info("Rendering final video...")
        rc, err = _run(cmd, timeout=600)
        if rc != 0:
            logger.error("[ERROR] render failed: ffmpeg exit code %d", rc)
            elapsed = time.perf_counter() - t0
            _write_manifest(
                job_id=job_id, images=images, audio=audio,
                profile=opts.profile, encoder=gpu_status()["encoder"],
                render_time=elapsed, output_path=output,
                file_size_kb=0, duration_seconds=0,
                success=False, message=f"ffmpeg exit code {rc}",
                opts=opts,
            )
            return RenderResult(success=False, message=f"ffmpeg exit code {rc}: {err[-300:]}")

        render_ok = True

    finally:
        # Auto cleanup temp files — keep on failure if debug requested
        if render_ok or not opts.keep_debug_temp:
            shutil.rmtree(tmpdir, ignore_errors=True)
            logger.debug("[OK] temp files cleaned: %s", tmpdir)
        else:
            logger.info("[DEBUG] temp files kept for inspection: %s", tmpdir)

    # Verify output exists
    out_p = Path(output)
    if not out_p.is_file() or out_p.stat().st_size < 1024:
        logger.error("[ERROR] render failed: output not created or too small")
        return RenderResult(success=False, message="output file not created or too small")

    # Probe actual output duration — reject if <= 1 second
    actual_dur = _probe_duration(ffprobe, output)
    if actual_dur <= 1.0:
        logger.error(
            "[ERROR] render failed: output duration %.2fs is too short (need > 1s)",
            actual_dur,
        )
        return RenderResult(
            success=False,
            message=f"output duration {actual_dur:.2f}s is too short",
        )

    elapsed = time.perf_counter() - t0
    size_kb = round(out_p.stat().st_size / 1024)
    vid_dur = actual_dur
    # Write manifest log
    _write_manifest(
        job_id=job_id, images=images, audio=audio,
        profile=opts.profile, encoder=gpu_status()["encoder"],
        render_time=elapsed, output_path=output,
        file_size_kb=size_kb, duration_seconds=vid_dur,
        success=True, opts=opts,
    )

    logger.info("[OK] local video rendered: %s (%d KB, %.1fs render)", output, size_kb, elapsed)
    return RenderResult(
        success=True,
        output_path=output,
        message=f"video created ({size_kb} KB)",
        duration_seconds=vid_dur,
    )


def render_from_clips(
    clips: list[str],
    audio: str | None = None,
    output: str = "",
    options: dict | None = None,
) -> RenderResult:
    """Render a video by concatenating existing video clips.

    Args:
        clips: List of video file paths.
        audio: Optional audio file path (replaces clip audio).
        output: Output mp4 path.
        options: Dict of RenderOptions fields to override.

    Returns:
        RenderResult with success flag and output path.
    """
    if not clips:
        logger.error("[ERROR] render failed: no clips provided")
        return RenderResult(success=False, message="no clips provided")

    opts = RenderOptions()
    if options:
        for k, v in options.items():
            if hasattr(opts, k):
                setattr(opts, k, v)

    valid_clips = [p for p in clips if Path(p).is_file()]
    if not valid_clips:
        logger.error("[ERROR] render failed: none of the %d clip paths exist", len(clips))
        return RenderResult(success=False, message="all clip paths are missing")

    if audio and not Path(audio).is_file():
        logger.warning("Audio file not found: %s — rendering without audio", audio)
        audio = None

    try:
        ffmpeg = _resolve_ffmpeg()
        ffprobe = _resolve_ffprobe()
    except FileNotFoundError as e:
        logger.error("[ERROR] render failed: %s", e)
        return RenderResult(success=False, message=str(e))

    with tempfile.TemporaryDirectory() as tmpdir:
        # Preprocess each clip to common resolution
        processed = []
        for idx, cp in enumerate(valid_clips):
            ext = Path(cp).suffix.lower()
            if ext in IMAGE_EXTS:
                # Image — convert to clip
                out_path = os.path.join(tmpdir, f"img_{idx:03d}.mp4")
                rc = _preprocess_image_to_clip(ffmpeg, cp, out_path, opts)
                if rc != 0:
                    logger.warning("Image-to-clip failed for %s, skipping", cp)
                    continue
                processed.append(out_path)
            else:
                # Video — scale to target resolution
                out_path = os.path.join(tmpdir, f"clip_{idx:03d}.mp4")
                vf = f"scale={opts.width}:{opts.height}:force_original_aspect_ratio=decrease"
                vf += f",pad={opts.width}:{opts.height}:(ow-iw)/2:(oh-ih)/2,fps={opts.fps}"
                clip_enc_args = _get_encoder_args(opts, quality="intermediate")
                cmd = [
                    ffmpeg, "-y", "-i", cp,
                    "-vf", vf,
                    "-an",
                ] + clip_enc_args + [out_path]
                rc, _ = _run(cmd)
                if rc != 0:
                    logger.warning("Clip preprocessing failed for %s, skipping", cp)
                    continue
                processed.append(out_path)

        if not processed:
            logger.error("[ERROR] render failed: all clip preprocessing failed")
            return RenderResult(success=False, message="all clip preprocessing failed")

        # Concat
        concat_list = os.path.join(tmpdir, "concat.txt")
        with open(concat_list, "w", encoding="utf-8") as f:
            for p in processed:
                f.write(f"file '{p.replace(chr(92), '/')}'\n")

        # Get total duration
        total_dur = sum(_probe_duration(ffprobe, p) for p in processed)
        audio_duration = 0.0
        if audio:
            audio_duration = _probe_duration(ffprobe, audio)

        duration_limit = audio_duration if audio_duration > 0 else total_dur

        cmd = [
            ffmpeg, "-y",
            "-f", "concat", "-safe", "0",
            "-i", concat_list,
        ]
        if audio:
            cmd.extend(["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.extend(["-map", "0:v", "-an"])

        fade_d = min(opts.video_fade, duration_limit / 2.0) if opts.video_fade > 0 else 0
        if fade_d > 0:
            fade_out_start = max(0.0, duration_limit - fade_d)
            cmd.extend(["-vf", f"fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_start:.3f}:d={fade_d:.3f}"])

        final_enc_args = _get_encoder_args(opts, quality="final")
        cmd.extend(final_enc_args)
        cmd.extend([
            "-t", f"{duration_limit:.3f}",
            output,
        ])

        logger.info("Rendering final video from %d clips...", len(processed))
        rc, err = _run(cmd, timeout=600)
        if rc != 0:
            logger.error("[ERROR] render failed: ffmpeg exit code %d", rc)
            return RenderResult(success=False, message=f"ffmpeg exit code {rc}: {err[-300:]}")

    out_p = Path(output)
    if not out_p.is_file() or out_p.stat().st_size < 1024:
        logger.error("[ERROR] render failed: output not created or too small")
        return RenderResult(success=False, message="output file not created or too small")

    actual_dur = _probe_duration(ffprobe, output)
    if actual_dur <= 1.0:
        logger.error(
            "[ERROR] render failed: output duration %.2fs is too short (need > 1s)",
            actual_dur,
        )
        return RenderResult(
            success=False,
            message=f"output duration {actual_dur:.2f}s is too short",
        )

    size_kb = round(out_p.stat().st_size / 1024)
    logger.info("[OK] local video rendered: %s (%d KB)", output, size_kb)
    return RenderResult(
        success=True,
        output_path=output,
        message=f"video created ({size_kb} KB)",
        duration_seconds=actual_dur,
    )


# ---- Benchmark --------------------------------------------------------------

@dataclass
class BenchmarkResult:
    """Result of a benchmark comparison."""
    mode: str  # "GPU" or "CPU"
    encoder: str
    render_time: float  # seconds
    file_size_kb: int
    video_duration: float
    fps_throughput: float  # video_duration / render_time
    success: bool = True
    message: str = ""


def benchmark(
    images: list[str],
    audio: str | None = None,
    output_dir: str = "",
    options: dict | None = None,
) -> list[BenchmarkResult]:
    """Run render benchmark comparing GPU vs CPU mode.

    Renders the same slideshow twice: once with NVENC (if available)
    and once forced to CPU (libx264). Returns both results for comparison.

    Args:
        images: Image file paths.
        audio: Optional audio path.
        output_dir: Directory for benchmark outputs.
        options: RenderOptions overrides.

    Returns:
        List of BenchmarkResult (GPU first if available, then CPU).
    """
    if not images:
        return [BenchmarkResult(mode="N/A", encoder="none", render_time=0,
                                file_size_kb=0, video_duration=0,
                                fps_throughput=0, success=False,
                                message="no images")]

    if not output_dir:
        from kola_multi_agent.utils.paths import videos_dir
        output_dir = str(videos_dir())
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    results: list[BenchmarkResult] = []
    ffmpeg = _resolve_ffmpeg()
    has_nvenc = _detect_nvenc(ffmpeg)

    modes = []
    if has_nvenc:
        modes.append(("GPU", True))
    modes.append(("CPU", False))

    # Save original cache
    orig_nvenc = _gpu_cache["nvenc"]

    for mode_name, use_gpu in modes:
        out_path = os.path.join(output_dir, f"benchmark-{mode_name.lower()}.mp4")
        logger.info("[BENCHMARK] Starting %s mode render...", mode_name)

        # Force GPU on/off by manipulating cache
        _gpu_cache["nvenc"] = use_gpu

        t0 = time.perf_counter()
        result = render_slideshow(
            images=images,
            audio=audio,
            output=out_path,
            options=options,
        )
        elapsed = time.perf_counter() - t0

        if result.success:
            size_kb = Path(out_path).stat().st_size // 1024
            vid_dur = result.duration_seconds
            fps_tp = vid_dur / elapsed if elapsed > 0 else 0
            br = BenchmarkResult(
                mode=mode_name,
                encoder="h264_nvenc" if use_gpu else "libx264",
                render_time=round(elapsed, 2),
                file_size_kb=size_kb,
                video_duration=round(vid_dur, 1),
                fps_throughput=round(fps_tp, 2),
            )
            logger.info(
                "[BENCHMARK] %s: %.1fs render | %d KB | %.2fx realtime",
                mode_name, elapsed, size_kb, fps_tp,
            )
        else:
            br = BenchmarkResult(
                mode=mode_name,
                encoder="h264_nvenc" if use_gpu else "libx264",
                render_time=round(elapsed, 2),
                file_size_kb=0, video_duration=0, fps_throughput=0,
                success=False, message=result.message,
            )
            logger.warning("[BENCHMARK] %s failed: %s", mode_name, result.message)

        results.append(br)

    # Restore cache
    _gpu_cache["nvenc"] = orig_nvenc

    # Print comparison summary
    if len(results) >= 2 and all(r.success for r in results):
        gpu_r, cpu_r = results[0], results[1]
        speedup = cpu_r.render_time / gpu_r.render_time if gpu_r.render_time > 0 else 0
        size_diff = ((cpu_r.file_size_kb - gpu_r.file_size_kb) / cpu_r.file_size_kb * 100
                     if cpu_r.file_size_kb > 0 else 0)
        logger.info(
            "[BENCHMARK] Summary: GPU %.1fx faster | "
            "GPU %d KB vs CPU %d KB (%.1f%% %s)",
            speedup, gpu_r.file_size_kb, cpu_r.file_size_kb,
            abs(size_diff), "smaller" if size_diff > 0 else "larger",
        )

    return results


def benchmark_profiles(
    images: list[str] | None = None,
    audio: str | None = None,
) -> list[dict]:
    """Run a render for each quality profile and compare results.

    Args:
        images: Image paths to use. Auto-discovers from content/images if empty.
        audio: Audio path. Auto-picks if empty.

    Returns:
        List of dicts with profile name, render_time, file_size_kb, resolution.
    """
    from kola_multi_agent.utils.paths import images_dir

    if not images:
        img_dir = images_dir()
        images = sorted(
            str(p) for p in img_dir.iterdir()
            if p.suffix.lower() in IMAGE_EXTS
        )[:3]  # Use max 3 images for speed

    if not audio:
        audio = auto_pick_music()

    results = []
    for name, profile in QUALITY_PROFILES.items():
        logger.info("[BENCHMARK] Rendering with profile: %s", name)
        out_path = os.path.join(
            tempfile.gettempdir(), f"bench_profile_{name}.mp4"
        )
        t0 = time.perf_counter()
        r = render_slideshow(
            images=images,
            audio=audio,
            output=out_path,
            options={"profile": name},
        )
        elapsed = time.perf_counter() - t0
        size_kb = 0
        if r.success and Path(out_path).is_file():
            size_kb = round(Path(out_path).stat().st_size / 1024)
        results.append({
            "profile": name,
            "success": r.success,
            "render_time": round(elapsed, 2),
            "file_size_kb": size_kb,
            "resolution": f"{profile['width']}x{profile['height']}",
            "crf": profile["crf"],
            "preset": profile["preset"],
        })
        logger.info(
            "[BENCHMARK] %s: %.1fs, %d KB, %s",
            name, elapsed, size_kb, profile["width"],
        )
        # Cleanup benchmark output
        try:
            Path(out_path).unlink(missing_ok=True)
        except OSError:
            pass

    # Summary table
    logger.info("[BENCHMARK] Profile comparison:")
    for r in results:
        logger.info(
            "  %-10s %5.1fs  %6d KB  %s  crf=%s",
            r["profile"], r["render_time"], r["file_size_kb"],
            r["resolution"], r["crf"],
        )

    return results
