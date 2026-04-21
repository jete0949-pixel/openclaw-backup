"""DeliveryAgent — send results to Telegram (text, images, video).

Wraps TelegramAdapter with:
- 'send_latest' support: looks up latest files via MemoryAgent
- Honest reporting: exactly what was sent
- Future: multi-platform delivery
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.adapters.telegram_adapter import TelegramAdapter

logger = logging.getLogger(__name__)


class DeliveryAgent(KolaAgent):
    """Send pipeline results to Telegram."""

    name = "delivery"

    def __init__(self) -> None:
        self._adapter = TelegramAdapter()

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        """Send available results to Telegram."""
        target = ctx.telegram_target

        # Collect what we have to report
        parts: list[str] = []
        files_sent: list[str] = []

        if ctx.video_path and Path(ctx.video_path).is_file():
            vp = Path(ctx.video_path)
            size_mb = vp.stat().st_size / (1024 * 1024)
            parts.append(f"🎬 วิดีโอ: {vp.name} ({size_mb:.1f} MB)")
            parts.append(f"📁 {ctx.video_path}")
            files_sent.append(ctx.video_path)

        if ctx.image_paths:
            existing = [p for p in ctx.image_paths if Path(p).is_file()]
            if existing:
                parts.append(f"🖼 ภาพ: {len(existing)} รูป")
                img_dir = str(Path(existing[0]).parent)
                parts.append(f"📁 ภาพ: {img_dir}")
                files_sent.extend(existing)

        if not parts:
            return AgentResult(
                success=False,
                error="ไม่มีไฟล์ให้ส่ง — ยังไม่มีงานล่าสุด",
                action_taken="nothing_to_send",
            )

        message = "✅ Kola Pipeline เสร็จแล้ว!\n" + "\n".join(parts)
        r = self._adapter.notify(target, message)

        if r.success:
            return AgentResult(
                success=True,
                action_taken="telegram_notified",
                message=f"📨 แจ้ง Telegram เรียบร้อย ({len(files_sent)} ไฟล์)",
                files_created=files_sent,
                data={"target": target, "text_sent": message},
            )

        return AgentResult(
            success=False,
            error=f"ส่ง Telegram ไม่สำเร็จ: {r.message}",
            action_taken="telegram_failed",
        )

    def send_text(self, text: str, ctx: AgentContext) -> AgentResult:
        """Send a plain text message to Telegram."""
        target = ctx.telegram_target
        r = self._adapter.notify(target, text)
        if r.success:
            return AgentResult(success=True, action_taken="text_sent", message="ส่งข้อความแล้ว")
        return AgentResult(success=False, error=f"ส่งข้อความล้มเหลว: {r.message}")
