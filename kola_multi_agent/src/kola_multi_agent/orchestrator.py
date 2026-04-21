"""Full Pipeline Orchestrator — one command, full content creation.

Usage:
    from kola_multi_agent.orchestrator import run_pipeline

    result = run_pipeline("สร้างรูป AI 6 รูป แล้วทำวิดีโอใส่เพลง แล้วส่ง Telegram")
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kola_multi_agent.core.chief import KolaChief
from kola_multi_agent.core.models import TaskType
from kola_multi_agent.memory.store import MemoryStore
from kola_multi_agent.utils.paths import data_dir

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """Summary of a full pipeline execution."""

    success: bool
    status: str  # "success" | "partial" | "failed"
    total_time: float = 0.0

    # Per-step results
    images_created: int = 0
    image_paths: list[str] = field(default_factory=list)
    video_path: str = ""
    video_message: str = ""
    telegram_sent: bool = False
    telegram_files: list[str] = field(default_factory=list)

    # Step-by-step detail
    steps: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        """Human-readable summary in Thai."""
        lines = ["=" * 50, "📋 สรุปผลการทำงาน Pipeline", "=" * 50]

        for step in self.steps:
            icon = "✅" if step["success"] else "❌"
            lines.append(f"  {icon} {step['step']}: {step['message']}")

        lines.append("-" * 50)
        lines.append(f"  🖼️  ภาพ: {self.images_created} รูป")
        if self.video_path:
            size_kb = 0
            if Path(self.video_path).is_file():
                size_kb = round(Path(self.video_path).stat().st_size / 1024)
            lines.append(f"  🎬 วิดีโอ: {Path(self.video_path).name} ({size_kb} KB)")
        if self.telegram_sent:
            lines.append(f"  📤 Telegram: ส่งแล้ว {len(self.telegram_files)} ไฟล์")
        else:
            lines.append("  📤 Telegram: ไม่ได้ส่ง")

        lines.append(f"  ⏱️  เวลารวม: {self.total_time:.1f} วินาที")
        lines.append(f"  📊 สถานะ: {self.status}")
        lines.append("=" * 50)
        return "\n".join(lines)


def run_pipeline(
    command: str,
    *,
    phase: int = 2,
    telegram_target: str = "7418073962",
    audio: str | None = None,
) -> PipelineResult:
    """Execute a full content pipeline from a single command.

    Parses the command, plans tasks, executes them in order,
    and returns a structured summary.

    Args:
        command: Natural language command (Thai or English).
        phase: Phase policy level (1-4).
        telegram_target: Telegram chat ID for sending.
        audio: Optional audio file path for video rendering.

    Returns:
        PipelineResult with full execution details.
    """
    t0 = time.perf_counter()
    logger.info("=" * 60)
    logger.info("[PIPELINE] Starting: %s", command)
    logger.info("=" * 60)

    # Initialize
    db_path = data_dir() / "memory.sqlite"
    memory = MemoryStore(db_path)
    chief = KolaChief(memory=memory, phase=phase)

    # Execute through KolaChief
    ctx: dict = {"telegram_target": telegram_target}
    if audio:
        ctx["audio"] = audio
    raw = chief.execute(command, runtime_context=ctx)

    # Parse results into PipelineResult
    elapsed = time.perf_counter() - t0
    result = _parse_chief_result(raw, elapsed)

    # Log summary
    logger.info(result.summary())
    return result


def _parse_chief_result(raw: dict, elapsed: float) -> PipelineResult:
    """Convert KolaChief raw dict output into PipelineResult."""
    results = raw.get("results", [])
    context = raw.get("context", {})
    status = raw.get("status", "failed")

    pr = PipelineResult(
        success=(status == "success"),
        status=status,
        total_time=elapsed,
    )

    for r in results:
        task_type = r.get("task_type", "")
        step_ok = r.get("success", False)
        data = r.get("data", {})
        message = r.get("message", "")

        pr.steps.append({
            "step": task_type,
            "success": step_ok,
            "message": message,
        })

        if not step_ok:
            pr.errors.append(f"{task_type}: {message}")

        if task_type == TaskType.CREATE_IMAGE.value:
            imgs = data.get("images", [])
            pr.image_paths = imgs
            pr.images_created = len(imgs)

        elif task_type == TaskType.MAKE_VIDEO.value:
            pr.video_path = data.get("video", "")
            pr.video_message = message

        elif task_type == TaskType.SEND_TELEGRAM.value:
            pr.telegram_sent = step_ok
            pr.telegram_files = data.get("sent", [])

    return pr
