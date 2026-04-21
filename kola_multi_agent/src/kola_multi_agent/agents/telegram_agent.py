"""TelegramSenderAgent — sends content to Telegram as a pipeline step."""
from __future__ import annotations

import logging
from pathlib import Path

from kola_multi_agent.adapters.base_adapter import PublishRequest
from kola_multi_agent.adapters.telegram_adapter import TelegramAdapter
from kola_multi_agent.agents.base import BaseAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType

logger = logging.getLogger(__name__)


class TelegramSenderAgent(BaseAgent):
    name = "telegram_sender"

    def __init__(self, target: str = "7418073962") -> None:
        self._adapter = TelegramAdapter(target=target)

    def run(self, task: Task, context: dict) -> TaskResult:
        target = task.payload.get("target") or context.get("telegram_target", "7418073962")
        self._adapter.target = target

        # Build status notification (text only — no media upload)
        video = context.get("video", "")
        images = context.get("images", [])
        prompt = context.get("prompt", "")

        parts: list[str] = ["✅ Kola Pipeline เสร็จแล้ว!"]
        if images:
            parts.append(f"ภาพ AI: {len(images)} รูป")
        if video and Path(video).is_file():
            size_mb = Path(video).stat().st_size / (1024 * 1024)
            parts.append(f"วิดีโอ: {Path(video).name} ({size_mb:.1f} MB)")
        parts.append("ไฟล์อยู่ในเครื่องเรียบร้อย")

        message = " — ".join(parts)

        r = self._adapter.notify(target, message)

        return TaskResult(
            task_type=TaskType.SEND_TELEGRAM,
            success=r.success,
            data={"target": target, "message": message},
            message=f"notified telegram: {target}" if r.success else f"telegram failed: {r.message}",
        )
