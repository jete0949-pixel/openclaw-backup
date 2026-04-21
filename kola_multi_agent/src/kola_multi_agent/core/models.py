from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskType(str, Enum):
    CREATE_IMAGE = "create_image"
    MAKE_VIDEO = "make_video"
    WRITE_TEXT = "write_text"
    PUBLISH = "publish"
    SEND_TELEGRAM = "send_telegram"


@dataclass
class Task:
    task_type: TaskType
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskResult:
    task_type: TaskType
    success: bool
    data: dict[str, Any] = field(default_factory=dict)
    message: str = ""
