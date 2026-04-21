"""PublisherAgent — dispatches to modular platform adapters (Phase 2A)."""
from __future__ import annotations

import logging
from typing import Any

from kola_multi_agent.adapters.base_adapter import BasePlatformAdapter, PublishRequest, PublishResult
from kola_multi_agent.adapters.facebook_adapter import FacebookAdapter
from kola_multi_agent.adapters.tiktok_adapter import TikTokAdapter
from kola_multi_agent.adapters.youtube_adapter import YouTubeAdapter
from kola_multi_agent.agents.base import BaseAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType

logger = logging.getLogger(__name__)


class PublisherAgent(BaseAgent):
    name = "publisher"

    def __init__(self) -> None:
        self._adapters: dict[str, BasePlatformAdapter] = {
            "facebook": FacebookAdapter(),
            "tiktok": TikTokAdapter(),
            "youtube": YouTubeAdapter(),
        }

    def register_adapter(self, name: str, adapter: BasePlatformAdapter) -> None:
        """Add or replace a platform adapter at runtime."""
        self._adapters[name] = adapter

    def run(self, task: Task, context: dict) -> TaskResult:
        platforms = task.payload.get("platforms", ["facebook", "tiktok", "youtube"])

        request = PublishRequest(
            platform="multi",
            title=context.get("title", ""),
            caption=context.get("caption", ""),
            hashtags=context.get("hashtags", []),
            video=context.get("video", ""),
            images=context.get("images", []),
        )

        platform_results: dict[str, dict[str, Any]] = {}
        any_success = False

        for platform in platforms:
            adapter = self._adapters.get(platform)
            if not adapter:
                logger.warning("no adapter for platform '%s'", platform)
                platform_results[platform] = {
                    "success": False,
                    "mode": "skipped",
                    "message": f"no adapter registered for '{platform}'",
                }
                continue

            request.platform = platform
            result = adapter.publish(request)
            platform_results[platform] = {
                "success": result.success,
                "mode": result.mode,
                "message": result.message,
                "data": result.data,
            }
            if result.success:
                any_success = True
                logger.info("[%s] %s", platform, result.message)
            else:
                logger.error("[%s] %s", platform, result.message)

        return TaskResult(
            task_type=TaskType.PUBLISH,
            success=any_success,
            data={"platform_results": platform_results},
            message=f"published to {sum(1 for p in platform_results.values() if p['success'])}/{len(platforms)} platforms",
        )

        if platform == "tiktok":
            return {
                "platform": "tiktok",
                "post_type": "short_video" if video else "photo_post",
                "caption": base_text[:2200],
                "media": video or (images[0] if images else ""),
            }

        if platform == "youtube":
            return {
                "platform": "youtube",
                "post_type": "shorts" if video else "community_post",
                "title": title[:100],
                "description": base_text,
                "media": video,
                "thumbnail": images[0] if images else "",
            }

        return {
            "platform": platform,
            "post_type": "unknown",
            "title": title,
            "caption": base_text,
            "media": video or (images[0] if images else ""),
        }
