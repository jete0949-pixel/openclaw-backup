"""Context Memory — remembers last session state for follow-up commands.

Tracks the most recent pipeline run so that references like
"อันเดิม", "ล่าสุด", "เมื่อกี้", "ทำต่อ" can resolve to actual data.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SessionContext:
    """Snapshot of the last pipeline run for a chat."""

    prompt: str = ""
    style: str = ""
    count: int = 0
    image_paths: list[str] = field(default_factory=list)
    video_path: str = ""
    audio: str = ""
    timestamp: float = 0.0

    @property
    def age_seconds(self) -> float:
        return time.time() - self.timestamp if self.timestamp else float("inf")

    @property
    def has_images(self) -> bool:
        return bool(self.image_paths)

    @property
    def has_video(self) -> bool:
        return bool(self.video_path) and Path(self.video_path).is_file()

    @property
    def is_recent(self) -> bool:
        """Consider recent if within 2 hours."""
        return self.age_seconds < 7200


class ContextMemory:
    """Per-chat context memory (in-process, keyed by chat_id)."""

    def __init__(self) -> None:
        self._sessions: dict[int, SessionContext] = {}

    def save(self, chat_id: int, ctx: SessionContext) -> None:
        ctx.timestamp = time.time()
        self._sessions[chat_id] = ctx

    def get(self, chat_id: int) -> SessionContext | None:
        ctx = self._sessions.get(chat_id)
        if ctx and ctx.is_recent:
            return ctx
        return None

    def update_images(self, chat_id: int, paths: list[str]) -> None:
        ctx = self._sessions.get(chat_id)
        if ctx:
            ctx.image_paths = paths
            ctx.timestamp = time.time()

    def update_video(self, chat_id: int, path: str) -> None:
        ctx = self._sessions.get(chat_id)
        if ctx:
            ctx.video_path = path
            ctx.timestamp = time.time()
