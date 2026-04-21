from __future__ import annotations

import logging
from dataclasses import asdict

from kola_multi_agent.agents.artist_agent import ArtistAgent
from kola_multi_agent.agents.editor_agent import EditorAgent
from kola_multi_agent.agents.publisher_agent import PublisherAgent
from kola_multi_agent.agents.telegram_agent import TelegramSenderAgent
from kola_multi_agent.agents.writer_agent import WriterAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.core.phase_policy import PhasePolicy
from kola_multi_agent.core.planner import CommandPlanner
from kola_multi_agent.memory.store import MemoryStore
from kola_multi_agent.utils.paths import images_dir

logger = logging.getLogger(__name__)

MAX_RETRIES = 2


class KolaChief:
    def __init__(self, memory: MemoryStore, phase: int = 1) -> None:
        self.memory = memory
        self.planner = CommandPlanner()
        self.phase_policy = PhasePolicy(phase=max(1, phase))
        self.agents = {
            TaskType.CREATE_IMAGE: ArtistAgent(),
            TaskType.MAKE_VIDEO: EditorAgent(),
            TaskType.WRITE_TEXT: WriterAgent(),
            TaskType.PUBLISH: PublisherAgent(),
            TaskType.SEND_TELEGRAM: TelegramSenderAgent(),
        }

    def execute(self, command: str, runtime_context: dict | None = None) -> dict:
        tasks = self.planner.plan(command)
        context: dict = {
            "prompt": command,
            "style": self.memory.get_pref("style", "default"),
        }
        if runtime_context:
            context.update(runtime_context)
        results: list[TaskResult] = []

        for task in tasks:
            # Auto-load latest images from disk when make_video needs them
            if task.task_type == TaskType.MAKE_VIDEO and not context.get("images"):
                img_dir = images_dir()
                if img_dir.exists():
                    found = sorted(
                        [p for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp") for p in img_dir.glob(ext)],
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )[:30]
                    if found:
                        context["images"] = [str(p) for p in found]
                        logger.info("auto-loaded %d images from %s", len(found), img_dir)

            if not self.phase_policy.can_run(task.task_type):
                logger.warning(
                    "task %s blocked by phase policy (phase=%d)",
                    task.task_type.value,
                    self.phase_policy.phase,
                )
                results.append(
                    TaskResult(
                        task_type=task.task_type,
                        success=False,
                        message=(
                            f"task blocked by phase policy (phase={self.phase_policy.phase}): "
                            f"{task.task_type.value}"
                        ),
                        data={"guidance": self.phase_policy.guidance()},
                    )
                )
                continue

            agent = self.agents.get(task.task_type)
            if not agent:
                logger.error("no matching agent for %s", task.task_type.value)
                results.append(
                    TaskResult(task_type=task.task_type, success=False, message="no matching agent")
                )
                continue

            result = self._run_with_retry(agent, task, context)
            results.append(result)
            self._merge_context(context, result)

        status = "success" if all(r.success for r in results) else "partial"
        plan_dump = [{"task_type": t.task_type.value, "payload": t.payload} for t in tasks]
        result_dump = [
            {
                "task_type": r.task_type.value,
                "success": r.success,
                "message": r.message,
                "data": r.data,
            }
            for r in results
        ]
        self.memory.add_history(command_text=command, plan=plan_dump, result=result_dump, status=status)

        # Persist created assets for future commands.
        for r in results:
            if r.task_type == TaskType.CREATE_IMAGE and r.success:
                for img in r.data.get("images", []):
                    self.memory.add_asset("image", img, {"prompt": r.data.get("prompt", "")})
            if r.task_type == TaskType.MAKE_VIDEO and r.success:
                if r.data.get("video"):
                    self.memory.add_asset("video", r.data["video"], {})
            if r.task_type == TaskType.PUBLISH and r.success:
                pr = r.data.get("platform_results", {})
                for plat, info in pr.items():
                    self.memory.add_asset(
                        "publish",
                        info.get("data", {}).get("payload_file", ""),
                        {"platform": plat, "mode": info.get("mode", ""), "message": info.get("message", "")},
                    )

        logger.info("execution finished — status=%s, tasks=%d", status, len(results))
        return {
            "status": status,
            "phase": self.phase_policy.phase,
            "phase_guidance": self.phase_policy.guidance(),
            "tasks": plan_dump,
            "results": result_dump,
            "context": context,
        }

    # ----- retry logic ---------------------------------------------------

    def _run_with_retry(self, agent, task: Task, context: dict) -> TaskResult:
        last_result: TaskResult | None = None
        for attempt in range(1, MAX_RETRIES + 1):
            logger.info(
                "dispatch %s -> %s (attempt %d/%d)",
                task.task_type.value, agent.name, attempt, MAX_RETRIES,
            )
            try:
                result = agent.run(task, context)
            except Exception as exc:
                logger.error(
                    "%s failed with exception on attempt %d: %s",
                    task.task_type.value, attempt, exc,
                )
                last_result = TaskResult(
                    task_type=task.task_type, success=False,
                    message=f"exception: {exc}",
                )
                continue

            if result.success:
                logger.info("%s completed successfully", task.task_type.value)
                return result

            logger.error(
                "%s failed on attempt %d: %s",
                task.task_type.value, attempt, result.message,
            )
            last_result = result

        # All retries exhausted
        return last_result or TaskResult(
            task_type=task.task_type, success=False, message="all retries exhausted",
        )

        status = "success" if all(r.success for r in results) else "partial"
        plan_dump = [{"task_type": t.task_type.value, "payload": t.payload} for t in tasks]
        result_dump = [
            {
                "task_type": r.task_type.value,
                "success": r.success,
                "message": r.message,
                "data": r.data,
            }
            for r in results
        ]
        self.memory.add_history(command_text=command, plan=plan_dump, result=result_dump, status=status)

        # Persist created assets for future commands.
        for r in results:
            if r.task_type == TaskType.CREATE_IMAGE and r.success:
                for img in r.data.get("images", []):
                    self.memory.add_asset("image", img, {"prompt": r.data.get("prompt", "")})
            if r.task_type == TaskType.MAKE_VIDEO and r.success:
                if r.data.get("video"):
                    self.memory.add_asset("video", r.data["video"], {})

        return {
            "status": status,
            "phase": self.phase_policy.phase,
            "phase_guidance": self.phase_policy.guidance(),
            "tasks": plan_dump,
            "results": result_dump,
            "context": context,
        }

    def _merge_context(self, context: dict, result: TaskResult) -> None:
        if not result.success:
            return

        if result.task_type == TaskType.CREATE_IMAGE:
            context["images"] = result.data.get("images", [])
            context["prompt"] = result.data.get("prompt", context.get("prompt", ""))

        if result.task_type == TaskType.MAKE_VIDEO:
            if result.data.get("video"):
                context["video"] = result.data["video"]

        if result.task_type == TaskType.WRITE_TEXT:
            context.update(result.data)
            if result.data.get("caption_file"):
                self.memory.add_asset("caption", result.data["caption_file"], {"prompt": context.get("prompt", "")})

        if result.task_type == TaskType.SEND_TELEGRAM:
            context["telegram_sent"] = result.data.get("sent", [])
            context["telegram_target"] = result.data.get("target", "")
