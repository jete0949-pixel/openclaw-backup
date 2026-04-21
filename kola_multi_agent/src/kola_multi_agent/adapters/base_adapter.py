"""Base class for platform publish adapters."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PublishRequest:
    """Standardized input for all platform adapters."""
    platform: str
    title: str = ""
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    video: str = ""
    images: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def hashtag_line(self) -> str:
        return " ".join(self.hashtags)

    @property
    def full_text(self) -> str:
        parts = [p for p in [self.caption, self.hashtag_line] if p]
        return "\n\n".join(parts)

    @property
    def primary_media(self) -> str:
        return self.video or (self.images[0] if self.images else "")


@dataclass
class PublishResult:
    """Standardized output from a platform adapter."""
    platform: str
    success: bool
    mode: str  # "dry-run" | "live"
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)


class BasePlatformAdapter(ABC):
    """Every platform adapter must implement `publish()`."""
    platform_name: str = "unknown"

    @abstractmethod
    def publish(self, request: PublishRequest) -> PublishResult:
        raise NotImplementedError

    def build_payload(self, request: PublishRequest) -> dict[str, Any]:
        """Build a platform-specific payload dict (for logging / dry-run)."""
        return {
            "platform": self.platform_name,
            "title": request.title,
            "caption": request.caption,
            "hashtags": request.hashtags,
            "video": request.video,
            "images": request.images,
        }
