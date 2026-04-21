"""MemoryAgent — context resolution, latest result lookup, session memory.

Responsibilities:
- Resolve 'เอาแบบเดิม', 'ทำต่อ', 'ล่าสุด' from context memory
- Provide latest file info (path, type, timestamp)
- Return error when no context is available
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.core.context_memory import SessionContext
from kola_multi_agent.utils.paths import images_dir, videos_dir, music_dir

logger = logging.getLogger(__name__)


class MemoryAgent(KolaAgent):
    """Resolves context references and provides latest results."""

    name = "memory"

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        """Resolve context for follow-up commands.

        Populates ctx with images/video/audio from previous session.
        Returns error if no context available.
        """
        session = self._get_session(ctx)

        if session is None:
            # No session — fallback to disk scan before giving up
            disk_images = self._scan_latest_images()
            if disk_images:
                ctx.image_paths = disk_images
                logger.info("[TRACE][memory] No session, disk fallback found %d images", len(disk_images))
                return AgentResult(
                    success=True,
                    action_taken="context_disk_fallback",
                    message=f"ใช้รูปล่าสุดบน disk: {len(disk_images)} รูป",
                    data={"images": len(disk_images)},
                )
            return AgentResult(
                success=False,
                error="ไม่พบงานล่าสุด — ลองสั่งสร้างรูปใหม่ก่อนนะ",
                action_taken="context_lookup_failed",
            )

        # Populate context from session
        if session.image_paths:
            existing = [p for p in session.image_paths if Path(p).is_file()]
            if existing:
                ctx.image_paths = existing
            else:
                # Images in memory but files deleted — scan disk
                ctx.image_paths = self._scan_latest_images()
        if session.video_path and Path(session.video_path).is_file():
            ctx.video_path = session.video_path
        if session.audio:
            ctx.audio = session.audio
        if session.prompt:
            ctx.prompt = session.prompt

        return AgentResult(
            success=True,
            action_taken="context_resolved",
            message=f"ใช้งานล่าสุด: {session.prompt[:50]}",
            data={
                "prompt": session.prompt,
                "images": len(ctx.image_paths),
                "video": ctx.video_path,
                "audio": ctx.audio,
            },
        )

    def get_latest_info(self, ctx: AgentContext) -> AgentResult:
        """Return info about the latest files on disk for 'send latest'."""
        files_found: list[str] = []
        info_parts: list[str] = []

        # Check session memory first
        session = self._get_session(ctx)
        if session and session.video_path and Path(session.video_path).is_file():
            vp = Path(session.video_path)
            size_mb = vp.stat().st_size / (1024 * 1024)
            mtime = datetime.fromtimestamp(vp.stat().st_mtime).strftime("%H:%M:%S")
            files_found.append(str(vp))
            info_parts.append(f"🎬 วิดีโอ: {vp.name} ({size_mb:.1f} MB, {mtime})")

        if session and session.image_paths:
            existing = [p for p in session.image_paths if Path(p).is_file()]
            files_found.extend(existing)
            if existing:
                info_parts.append(f"🖼 ภาพ: {len(existing)} รูป")

        # Fallback: scan disk if session is empty
        if not files_found:
            disk_images = self._scan_latest_images()
            disk_video = self._scan_latest_video()
            files_found = disk_images + ([disk_video] if disk_video else [])
            if disk_images:
                info_parts.append(f"🖼 ภาพ (disk): {len(disk_images)} รูป")
            if disk_video:
                vp = Path(disk_video)
                size_mb = vp.stat().st_size / (1024 * 1024)
                info_parts.append(f"🎬 วิดีโอ (disk): {vp.name} ({size_mb:.1f} MB)")

        if not files_found:
            return AgentResult(
                success=False,
                error="ไม่พบไฟล์ล่าสุด — ยังไม่เคยสร้างงาน",
                action_taken="latest_lookup_empty",
            )

        return AgentResult(
            success=True,
            action_taken="latest_found",
            message="\n".join(info_parts),
            files_created=files_found,
            data={"count": len(files_found)},
        )

    def resolve_images_for_video(self, ctx: AgentContext) -> AgentResult:
        """Ensure ctx.image_paths has images for video rendering."""
        if ctx.image_paths:
            existing = self._verify_files(ctx.image_paths)
            if existing:
                ctx.image_paths = existing
                return AgentResult(
                    success=True,
                    action_taken="images_from_context",
                    files_created=existing,
                    message=f"ใช้รูป {len(existing)} รูปจากงานก่อนหน้า",
                )

        # Try session memory
        session = self._get_session(ctx)
        if session and session.image_paths:
            existing = self._verify_files(session.image_paths)
            if existing:
                ctx.image_paths = existing
                return AgentResult(
                    success=True,
                    action_taken="images_from_session",
                    files_created=existing,
                    message=f"ใช้รูป {len(existing)} รูปจาก session",
                )

        # Fallback: scan disk
        disk = self._scan_latest_images()
        if disk:
            ctx.image_paths = disk
            return AgentResult(
                success=True,
                action_taken="images_from_disk",
                files_created=disk,
                message=f"ใช้รูปล่าสุดบน disk: {len(disk)} รูป",
            )

        return AgentResult(
            success=False,
            error="ไม่พบรูปสำหรับทำคลิป — สร้างรูปก่อนนะ",
            action_taken="no_images_found",
        )

    def resolve_audio(self, hint: str, ctx: AgentContext) -> AgentResult:
        """Find audio file matching a hint name."""
        mdir = music_dir()
        if not mdir.is_dir():
            return AgentResult(success=False, error="ไม่พบโฟลเดอร์เพลง")

        music_files = list(mdir.glob("*.mp3"))
        if not music_files:
            return AgentResult(success=False, error="ไม่มีไฟล์เพลงในระบบ")

        # Match by name
        for mf in music_files:
            if mf.stem in hint or hint in mf.stem:
                ctx.audio = str(mf)
                return AgentResult(
                    success=True,
                    action_taken="audio_matched",
                    files_created=[str(mf)],
                    message=f"🎵 ใช้เพลง: {mf.stem}",
                )

        # No match
        available = ", ".join(mf.stem for mf in music_files)
        return AgentResult(
            success=False,
            error=f"ไม่พบเพลงที่ชื่อ '{hint}' — เพลงที่มี: {available}",
            action_taken="audio_not_found",
        )

    # ── Private helpers ──────────────────────────────────────────────

    def _get_session(self, ctx: AgentContext) -> SessionContext | None:
        if ctx.memory:
            return ctx.memory.get(ctx.chat_id)
        return None

    def _scan_latest_images(self, limit: int = 30) -> list[str]:
        img_dir = images_dir()
        if not img_dir.is_dir():
            return []
        found = sorted(
            [p for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp")
             for p in img_dir.glob(ext)],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:limit]
        return [str(p) for p in found]

    def _scan_latest_video(self) -> str | None:
        vid_dir = videos_dir()
        if not vid_dir.is_dir():
            return None
        vids = sorted(vid_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        return str(vids[0]) if vids else None
