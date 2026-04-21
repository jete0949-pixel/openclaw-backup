"""ChiefAgent — central orchestrator for Kola Multi-Agent Architecture v2.

Replaces chief.py + orchestrator.py with a single, clean orchestration layer.
Uses planner_v2 directly for NLU, routes to specialized agents, validates results.

Truth-First Policy:
- Never report success unless files exist on disk
- Never fake 0-image success
- Report honest errors with actionable messages
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from kola_multi_agent.agents.agent_base import AgentContext, AgentResult, KolaAgent
from kola_multi_agent.agents.image_agent import ImageAgent
from kola_multi_agent.agents.video_agent import VideoAgent
from kola_multi_agent.agents.music_agent import MusicAgent
from kola_multi_agent.agents.delivery_agent import DeliveryAgent
from kola_multi_agent.agents.memory_agent import MemoryAgent
from kola_multi_agent.core.planner_v2 import CommandPlanner, ParsedIntent, PlanResult
from kola_multi_agent.core.context_memory import ContextMemory, SessionContext
from kola_multi_agent.memory.store import MemoryStore

logger = logging.getLogger(__name__)


@dataclass
class PipelineReport:
    """Final output from ChiefAgent.run_pipeline()."""

    success: bool = False
    steps: list[dict] = field(default_factory=list)
    images_created: int = 0
    image_paths: list[str] = field(default_factory=list)
    video_path: str = ""
    audio: str = ""
    errors: list[str] = field(default_factory=list)
    total_time: float = 0.0
    acknowledgment: str = ""
    clarification: str = ""


class ChiefAgent(KolaAgent):
    """Central orchestrator — plans, routes, validates, reports."""

    name = "chief"

    def __init__(self, context_memory: ContextMemory | None = None) -> None:
        self._context_memory = context_memory or ContextMemory()
        self._planner = CommandPlanner(context_memory=self._context_memory)

        # Specialized agents
        self._image = ImageAgent()
        self._video = VideoAgent()
        self._music = MusicAgent()
        self._delivery = DeliveryAgent()
        self._memory = MemoryAgent()

    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        """Execute a single intent — used internally by run_pipeline."""
        return self._dispatch(intent, ctx)

    def run_pipeline(
        self,
        command: str,
        chat_id: int = 0,
        telegram_target: str = "7418073962",
        audio: str | None = None,
    ) -> PipelineReport:
        """Full pipeline: NLU → plan → execute all tasks → report."""
        t0 = time.perf_counter()
        report = PipelineReport()

        # ── Step 1: NLU Parse via planner_v2 ──
        plan = self._planner.plan(command, chat_id=chat_id)
        report.acknowledgment = plan.acknowledgment or ""
        report.clarification = plan.clarification or ""

        if plan.clarification:
            report.total_time = time.perf_counter() - t0
            return report

        if not plan.intents and plan.acknowledgment:
            # Chat only (greeting, thanks)
            report.success = True
            report.total_time = time.perf_counter() - t0
            return report

        if not plan.intents:
            report.errors.append("ไม่เข้าใจคำสั่ง")
            report.total_time = time.perf_counter() - t0
            return report

        # ── Step 2: Build shared context ──
        _db = Path(__file__).resolve().parents[2] / "data" / "memory.sqlite"
        ctx = AgentContext(
            chat_id=chat_id,
            prompt=command,
            telegram_target=telegram_target,
            memory=self._context_memory,
            store=MemoryStore(_db),
        )
        if audio:
            ctx.audio = audio

        # ── Step 3: Execute each intent ──
        for intent in plan.intents:
            logger.info("[TRACE][chief] Dispatching: intent=%s prompt=%s audio_hint=%s use_ctx=%s",
                        intent.intent, intent.prompt, intent.audio_hint, intent.use_context)
            logger.info("[TRACE][chief] ctx.audio=%s ctx.images=%d",
                        ctx.audio or "NONE", len(ctx.image_paths))

            # Resolve context for follow-up commands
            if intent.use_context:
                mem_result = self._memory.execute(intent, ctx)
                if not mem_result.success:
                    report.errors.append(mem_result.error)
                    report.steps.append({
                        "agent": "memory",
                        "action": mem_result.action_taken,
                        "success": False,
                        "error": mem_result.error,
                    })
                    continue
                report.steps.append({
                    "agent": "memory",
                    "action": mem_result.action_taken,
                    "success": True,
                })

            # Resolve audio if hinted
            if intent.audio_hint and not ctx.audio:
                music_result = self._music.find_music(intent.audio_hint, ctx)
                report.steps.append({
                    "agent": "music",
                    "action": music_result.action_taken,
                    "success": music_result.success,
                })
                if not music_result.success:
                    logger.warning("[chief] Music not found: %s", music_result.error)

            result = self._dispatch(intent, ctx)
            report.steps.append({
                "agent": result.data.get("agent", intent.intent),
                "action": result.action_taken,
                "success": result.success,
                "message": result.message,
                "error": result.error,
                "elapsed": result.elapsed,
                "files": result.files_created,
            })

            if not result.success:
                report.errors.append(result.error or result.message)
                # Don't stop pipeline — try remaining intents

        # ── Step 4: Collect results ──
        if ctx.image_paths:
            verified = [p for p in ctx.image_paths if Path(p).is_file()]
            report.image_paths = verified
            report.images_created = len(verified)
        if ctx.video_path and Path(ctx.video_path).is_file():
            report.video_path = ctx.video_path
        if ctx.audio:
            report.audio = ctx.audio

        # Save session context for follow-ups
        self._context_memory.save(chat_id, SessionContext(
            prompt=command,
            count=report.images_created,
            image_paths=report.image_paths,
            video_path=report.video_path,
            audio=report.audio,
        ))

        # ── Truth-first success evaluation ──
        # success = มีผลงานจริง AND ไม่มี error ที่ block งานหลัก
        has_output = bool(report.image_paths or report.video_path)
        report.success = has_output and not report.errors
        report.total_time = time.perf_counter() - t0
        return report

    def _dispatch(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        """Route an intent to the correct agent."""
        intent_type = intent.intent

        if intent_type == "create_image":
            return self._image.execute(intent, ctx)

        elif intent_type == "make_video":
            # Ensure images are available
            if not ctx.image_paths:
                img_resolve = self._memory.resolve_images_for_video(ctx)
                logger.info("[TRACE][chief] resolve_images: success=%s count=%d",
                            img_resolve.success, len(ctx.image_paths))
                if not img_resolve.success:
                    return AgentResult(
                        success=False,
                        error=img_resolve.error,
                        action_taken="video_blocked_no_images",
                    )
            logger.info("[TRACE][chief] → VideoAgent.execute() images=%d audio=%s",
                        len(ctx.image_paths), ctx.audio or "NONE")
            return self._video.execute(intent, ctx)

        elif intent_type == "send_telegram":
            return self._delivery.execute(intent, ctx)

        elif intent_type == "send_latest":
            # First get latest info
            latest = self._memory.get_latest_info(ctx)
            if not latest.success:
                return latest
            # Populate context from latest
            return self._delivery.execute(intent, ctx)

        elif intent_type == "redo_image":
            return self._image.execute(intent, ctx)

        elif intent_type == "redo_video":
            if not ctx.image_paths:
                self._memory.resolve_images_for_video(ctx)
            return self._video.execute(intent, ctx)

        elif intent_type == "change_style":
            return self._image.execute(intent, ctx)

        else:
            logger.warning("[chief] Unknown intent: %s", intent_type)
            return AgentResult(
                success=False,
                error=f"ไม่รู้จัก intent: {intent_type}",
                action_taken="unknown_intent",
                data={"agent": "chief"},
            )
