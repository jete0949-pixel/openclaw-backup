from __future__ import annotations

from dataclasses import dataclass

from kola_multi_agent.core.models import TaskType


@dataclass(frozen=True)
class PhasePolicy:
    phase: int = 1

    def allowed_tasks(self) -> set[TaskType]:
        if self.phase <= 1:
            return {TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT, TaskType.SEND_TELEGRAM}
        if self.phase == 2:
            return {TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT, TaskType.PUBLISH, TaskType.SEND_TELEGRAM}
        if self.phase >= 3:
            return {TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT, TaskType.PUBLISH, TaskType.SEND_TELEGRAM}
        return {TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT, TaskType.SEND_TELEGRAM}

    def can_run(self, task_type: TaskType) -> bool:
        return task_type in self.allowed_tasks()

    def guidance(self) -> str:
        if self.phase <= 1:
            return "phase 1 active: create image -> make video -> write caption"
        if self.phase == 2:
            return "phase 2 active: auto-publish and scheduling are enabled"
        if self.phase == 3:
            return "phase 3 active: multi-agent collaboration and analytics"
        return "phase 4 active: full autonomous business mode"
