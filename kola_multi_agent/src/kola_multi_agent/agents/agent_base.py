"""Base classes for Kola Multi-Agent Architecture v2.

Every high-level agent inherits from KolaAgent and implements execute().
AgentContext carries shared state between agents during a pipeline run.
AgentResult is the standardized output — must include proof of work.
"""
from __future__ import annotations

import time
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kola_multi_agent.core.planner_v2 import ParsedIntent
from kola_multi_agent.core.context_memory import ContextMemory
from kola_multi_agent.memory.store import MemoryStore

logger = logging.getLogger(__name__)


@dataclass
class AgentContext:
    """Shared mutable state that flows through a pipeline run."""

    chat_id: int = 0
    prompt: str = ""
    style_tags: list[str] = field(default_factory=list)
    count: int = 6

    # Accumulated outputs
    image_paths: list[str] = field(default_factory=list)
    video_path: str = ""
    audio: str = ""

    # Shared services
    memory: ContextMemory | None = None
    store: MemoryStore | None = None

    # Runtime extras
    telegram_target: str = "7418073962"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResult:
    """Standardized output from every agent.

    Truth-First Policy: success=True ONLY when files_created is non-empty
    or action_taken describes a verifiable real action.
    """

    success: bool
    action_taken: str = ""           # short description of what was actually done
    message: str = ""                # human-readable Thai summary
    files_created: list[str] = field(default_factory=list)  # proof: paths on disk
    data: dict[str, Any] = field(default_factory=dict)
    error: str = ""                  # non-empty = explain what went wrong
    elapsed: float = 0.0            # seconds


class KolaAgent(ABC):
    """Base class for all Kola high-level agents."""

    name: str = "base"

    @abstractmethod
    def execute(self, intent: ParsedIntent, ctx: AgentContext) -> AgentResult:
        """Execute a single intent with shared context.

        Must return AgentResult with:
        - files_created populated if files were made
        - error populated if something failed
        - success=True ONLY when real work was done
        """
        raise NotImplementedError

    def _timed(self, fn, *args, **kwargs) -> tuple[Any, float]:
        """Run fn and return (result, elapsed_seconds)."""
        t0 = time.perf_counter()
        result = fn(*args, **kwargs)
        return result, time.perf_counter() - t0

    def _verify_files(self, paths: list[str]) -> list[str]:
        """Filter to only files that actually exist on disk."""
        return [p for p in paths if Path(p).is_file()]
