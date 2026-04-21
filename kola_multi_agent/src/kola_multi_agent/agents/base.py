from __future__ import annotations

from abc import ABC, abstractmethod

from kola_multi_agent.core.models import Task, TaskResult


class BaseAgent(ABC):
    name: str = "base"

    @abstractmethod
    def run(self, task: Task, context: dict) -> TaskResult:
        raise NotImplementedError
