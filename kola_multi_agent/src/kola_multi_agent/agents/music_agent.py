"""MusicAgent — music selection and audio management.

Responsibilities:
- Find matching music from local library
- Report available music files
- Future: lyrics generation, song project metadata
"""
from __future__ import annotations

import logging
from pathlib import Path

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.utils.paths import music_dir

logger = logging.getLogger(__name__)


class MusicAgent(KolaAgent):
    """Select and manage music/audio files."""

    name = "music"

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        hint = intent.audio_hint or ""
        if not hint:
            return AgentResult(
                success=False,
                error="ไม่ได้ระบุเพลง",
                action_taken="no_audio_hint",
            )
        return self.find_music(hint, ctx)

    def find_music(self, hint: str, ctx: AgentContext) -> AgentResult:
        """Find a music file matching the hint name."""
        mdir = music_dir()
        if not mdir.is_dir():
            return AgentResult(success=False, error="ไม่พบโฟลเดอร์เพลง")

        music_files = list(mdir.glob("*.mp3"))
        if not music_files:
            return AgentResult(success=False, error="ไม่มีไฟล์เพลงในระบบ")

        # Exact stem match first
        for mf in music_files:
            if mf.stem == hint:
                ctx.audio = str(mf)
                return AgentResult(
                    success=True,
                    action_taken="audio_exact_match",
                    files_created=[str(mf)],
                    message=f"🎵 เพลง: {mf.stem}",
                )

        # Partial match
        for mf in music_files:
            if mf.stem in hint or hint in mf.stem:
                ctx.audio = str(mf)
                return AgentResult(
                    success=True,
                    action_taken="audio_partial_match",
                    files_created=[str(mf)],
                    message=f"🎵 เพลง: {mf.stem}",
                )

        available = ", ".join(mf.stem for mf in music_files)
        return AgentResult(
            success=False,
            error=f"ไม่พบเพลง '{hint}' — เพลงที่มี: {available}",
            action_taken="audio_not_found",
        )

    def list_available(self) -> AgentResult:
        """List all available music files."""
        mdir = music_dir()
        if not mdir.is_dir():
            return AgentResult(success=False, error="ไม่พบโฟลเดอร์เพลง")

        music_files = sorted(mdir.glob("*.mp3"))
        if not music_files:
            return AgentResult(success=True, message="ยังไม่มีเพลงในระบบ", data={"files": []})

        names = [mf.stem for mf in music_files]
        return AgentResult(
            success=True,
            action_taken="music_listed",
            message=f"🎵 เพลงที่มี: {', '.join(names)}",
            data={"files": [str(mf) for mf in music_files], "names": names},
        )
