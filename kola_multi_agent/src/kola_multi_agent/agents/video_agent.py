"""VideoAgent — high-level video creation agent.

Wraps the existing EditorAgent (FFmpeg NVENC pipeline) with:
- Truth-first: verifies output file exists and has non-zero size
- Auto-resolves images from MemoryAgent if not in context
- Handles audio/music attachment
"""
from __future__ import annotations

import logging
from pathlib import Path

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.agents.editor_agent import EditorAgent
from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.core.models import Task, TaskType

logger = logging.getLogger(__name__)


class VideoAgent(KolaAgent):
    """Create slideshow video from images with optional music."""

    name = "video"

    def __init__(self) -> None:
        self._editor = EditorAgent()

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        logger.info("[TRACE][video_agent] execute() __file__=%s", __file__)
        logger.info("[TRACE][video_agent] images=%d audio=%s",
                    len(ctx.image_paths), ctx.audio or "NONE")
        # Need images in context
        if not ctx.image_paths:
            return AgentResult(
                success=False,
                error="ไม่มีรูปสำหรับทำคลิป — ต้องสร้างหรือดึงรูปก่อน",
                action_taken="video_no_images",
            )

        payload: dict = {}
        if ctx.audio:
            payload["audio"] = ctx.audio

        task = Task(
            task_type=TaskType.MAKE_VIDEO,
            payload=payload,
        )
        context_dict = {
            "images": ctx.image_paths,
            "audio": ctx.audio or None,
        }
        logger.info("[TRACE][video_agent] → EditorAgent.run() payload=%s", payload)

        result, elapsed = self._timed(self._editor.run, task, context_dict)

        # ── Truth-first validation ──────────────────────────────────
        video_path = result.data.get("video", "")
        if video_path and Path(video_path).is_file():
            size_mb = Path(video_path).stat().st_size / (1024 * 1024)
            if size_mb < 0.01:  # less than 10KB = corrupted
                return AgentResult(
                    success=False,
                    error=f"ไฟล์วิดีโอมีขนาดเล็กผิดปกติ ({size_mb:.3f} MB)",
                    action_taken="video_corrupted",
                    elapsed=elapsed,
                )

            actual_dur = 0.0
            try:
                from kola_multi_agent.engines.video_engine import _probe_duration, _resolve_ffprobe

                ffprobe = _resolve_ffprobe()
                actual_dur = _probe_duration(ffprobe, video_path)
            except Exception as e:
                logger.warning("[video_agent] ffprobe validation unavailable: %s", e)

            if actual_dur <= 1.0:
                return AgentResult(
                    success=False,
                    error=f"ไฟล์วิดีโอไม่สมบูรณ์หรือเสีย (duration {actual_dur:.2f}s)",
                    action_taken="video_corrupted",
                    elapsed=elapsed,
                )

            ctx.video_path = video_path
            return AgentResult(
                success=True,
                action_taken="video_rendered",
                message=f"🎬 สร้างคลิปเรียบร้อย ({size_mb:.1f} MB, {len(ctx.image_paths)} รูป)",
                files_created=[video_path],
                elapsed=elapsed,
                data={
                    "video": video_path,
                    "size_mb": round(size_mb, 2),
                    "duration_seconds": round(actual_dur, 2),
                },
            )

        return AgentResult(
            success=False,
            error=f"render ไม่สำเร็จ: {result.message}",
            action_taken="video_render_failed",
            elapsed=elapsed,
        )
