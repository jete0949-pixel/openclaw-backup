"""ImageAgent — high-level image generation agent.

Wraps the existing ArtistAgent (Perchance pipeline) with:
- Truth-first: verifies files actually exist before reporting success
- Style tag execution from planner_v2
- Proper AgentResult with files_created proof
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.agents.artist_agent import ArtistAgent
from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.core.models import Task, TaskType

logger = logging.getLogger(__name__)


class ImageAgent(KolaAgent):
    """Generate AI images via Perchance with truth-first validation."""

    name = "image"

    def __init__(self) -> None:
        self._artist = ArtistAgent()

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        prompt = intent.prompt or ctx.prompt or "beautiful cinematic portrait"
        count = intent.count or ctx.count or 6

        if intent.count == 0 and ctx.count == 0:
            people_count = self._extract_people_count(prompt)
            if people_count:
                count = people_count

        # Apply style tags from NLU
        if intent.style_tags:
            style_suffix = ", ".join(intent.style_tags)
            if style_suffix.lower() not in prompt.lower():
                prompt = f"{prompt}, {style_suffix}"

        logger.info("[TRACE][image_agent] execute() prompt='%s' count=%d", prompt, count)

        # Delegate to existing ArtistAgent
        payload = {"prompt": prompt, "count": count}
        if intent.style_tags:
            payload["style_tags"] = intent.style_tags
        task = Task(
            task_type=TaskType.CREATE_IMAGE,
            payload=payload,
        )
        result, elapsed = self._timed(self._artist.run, task, {"prompt": prompt})

        logger.info("[TRACE][image_agent] artist returned: success=%s elapsed=%.1fs images=%d errors=%s",
                    result.success, elapsed, len(result.data.get("images", [])),
                    result.data.get("errors", [])[:2])

        # ── Truth-first validation ──────────────────────────────────
        if not result.success:
            return AgentResult(
                success=False,
                error=f"สร้างรูปไม่สำเร็จ — generator failed: {result.data.get('errors', [])}",
                action_taken="image_generate_failed",
                elapsed=elapsed,
                data={"prompt": prompt, "errors": result.data.get("errors", [])},
            )

        raw_paths = result.data.get("images", [])
        verified = self._verify_files(raw_paths)

        if not verified:
            return AgentResult(
                success=False,
                error=f"สร้างรูปไม่สำเร็จ — ไม่พบไฟล์จริงบน disk (raw: {len(raw_paths)})",
                action_taken="image_generate_failed",
                elapsed=elapsed,
                data={"prompt": prompt, "errors": result.data.get("errors", [])},
            )

        # Block fake success: real generation takes >5s and produces files >50KB
        if elapsed < 5.0:
            logger.warning("[TRACE][image_agent] SUSPICIOUS: elapsed=%.1fs < 5s, checking file sizes", elapsed)
            real_files = [p for p in verified if Path(p).stat().st_size > 50_000]
            if not real_files:
                return AgentResult(
                    success=False,
                    error=f"สร้างรูปไม่สำเร็จ — ไฟล์ที่ได้ไม่ใช่รูป AI จริง (elapsed={elapsed:.1f}s, sizes too small)",
                    action_taken="image_generate_fake_blocked",
                    elapsed=elapsed,
                    data={"prompt": prompt},
                )
            verified = real_files

        # Update shared context
        ctx.image_paths = verified

        return AgentResult(
            success=True,
            action_taken="image_generated",
            message=f"🖼 สร้างรูป {len(verified)} รูปเรียบร้อย",
            files_created=verified,
            elapsed=elapsed,
            data={"prompt": prompt, "count": len(verified)},
        )

    @staticmethod
    def _extract_people_count(text: str) -> int:
        thai_digits = {
            "๐": "0", "๑": "1", "๒": "2", "๓": "3", "๔": "4",
            "๕": "5", "๖": "6", "๗": "7", "๘": "8", "๙": "9",
        }
        thai_words = {
            "หนึ่ง": "1", "สอง": "2", "สาม": "3", "สี่": "4", "ห้า": "5",
            "หก": "6", "เจ็ด": "7", "แปด": "8", "เก้า": "9", "สิบ": "10",
            "สิบเอ็ด": "11", "สิบสอง": "12", "สิบสาม": "13", "สิบสี่": "14",
            "สิบห้า": "15", "ยี่สิบ": "20",
        }
        normalized = text
        for th, ar in thai_digits.items():
            normalized = normalized.replace(th, ar)
        for word, digit in sorted(thai_words.items(), key=lambda x: len(x[0]), reverse=True):
            normalized = normalized.replace(word, digit)
        m = re.search(r"\b(\d{1,3})\s*คน\b", normalized)
        if not m:
            return 0
        n = int(m.group(1))
        return max(1, min(n, 30))
