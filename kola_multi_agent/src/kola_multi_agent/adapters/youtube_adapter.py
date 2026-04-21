"""YouTube Shorts publish adapter — dry-run mode (Phase 2A)."""
from __future__ import annotations

import json
import logging
from datetime import datetime

from kola_multi_agent.adapters.base_adapter import (
    BasePlatformAdapter,
    PublishRequest,
    PublishResult,
)
from kola_multi_agent.utils.paths import data_dir

logger = logging.getLogger(__name__)


class YouTubeAdapter(BasePlatformAdapter):
    platform_name = "youtube"

    def publish(self, request: PublishRequest) -> PublishResult:
        if not request.video:
            return PublishResult(
                platform=self.platform_name,
                success=False,
                mode="dry-run",
                message="YouTube Shorts requires a video file",
            )

        payload = self.build_payload(request)

        out_file = data_dir() / f"yt-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        logger.info("YouTube payload saved: %s", out_file)
        return PublishResult(
            platform=self.platform_name,
            success=True,
            mode="dry-run",
            message=f"payload saved to {out_file.name}",
            data={"payload_file": str(out_file), "payload": payload},
        )

    def build_payload(self, request: PublishRequest) -> dict:
        # YouTube Shorts: title ≤100 chars, description with hashtags, category
        title = request.title[:100] if request.title else "Shorts"
        return {
            "platform": self.platform_name,
            "video": request.video,
            "title": f"#Shorts {title}",
            "description": f"{request.caption}\n\n{request.hashtag_line}".strip(),
            "hashtags": request.hashtags[:15],
            "category": "Entertainment",
            "visibility": "public",
            "is_short": True,
        }
