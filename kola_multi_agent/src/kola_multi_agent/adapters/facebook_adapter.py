"""Facebook publish adapter — dry-run mode (Phase 2A)."""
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


class FacebookAdapter(BasePlatformAdapter):
    platform_name = "facebook"

    def publish(self, request: PublishRequest) -> PublishResult:
        payload = self.build_payload(request)
        payload["post_type"] = "feed_video" if request.video else "feed_image"
        payload["message"] = request.full_text
        payload["media"] = request.primary_media

        # Phase 2A: save payload locally (manual post from file)
        out_file = data_dir() / f"fb-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        logger.info("Facebook payload saved: %s", out_file)
        return PublishResult(
            platform=self.platform_name,
            success=True,
            mode="dry-run",
            message=f"payload saved to {out_file.name}",
            data={"payload_file": str(out_file), "payload": payload},
        )

    def build_payload(self, request: PublishRequest) -> dict:
        base = super().build_payload(request)
        # Facebook-specific: shorter hashtag count, page-friendly formatting
        base["description"] = request.title
        base["hashtags"] = request.hashtags[:10]
        return base
