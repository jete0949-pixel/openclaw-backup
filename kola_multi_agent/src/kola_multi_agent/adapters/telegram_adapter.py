"""Telegram adapter — sends messages via Telegram Bot API directly."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError

from kola_multi_agent.adapters.base_adapter import BasePlatformAdapter, PublishRequest, PublishResult

logger = logging.getLogger(__name__)

_OPENCLAW_ROOT = Path(__file__).resolve().parents[5]
_DEFAULT_TARGET = "7418073962"


def _load_bot_token() -> str:
    """Read bot token from openclaw.json."""
    cfg_path = _OPENCLAW_ROOT / "openclaw.json"
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg.get("channels", {}).get("telegram", {}).get("botToken", "")


class TelegramAdapter(BasePlatformAdapter):
    """Send messages to Telegram via Bot API (no openclaw CLI dependency)."""

    platform_name = "telegram"

    def __init__(self, target: str = _DEFAULT_TARGET) -> None:
        self.target = target
        self._token = _load_bot_token()

    def _api_send_message(self, chat_id: str, text: str) -> tuple[bool, str]:
        """Send text message via Telegram Bot API."""
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = Request(url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=15) as resp:
                body = json.loads(resp.read())
                if body.get("ok"):
                    return True, "sent"
                return False, body.get("description", "unknown error")
        except (URLError, TimeoutError, OSError) as e:
            return False, str(e)

    def notify(self, target: str, message: str) -> PublishResult:
        """Send a text-only status message."""
        logger.info("[telegram] notify: %s", message[:80])
        ok, err = self._api_send_message(target, message)
        if ok:
            logger.info("[telegram] notify OK")
            return PublishResult(
                platform="telegram", success=True, mode="live",
                message=f"notified {target}", data={"target": target},
            )
        logger.error("[telegram] notify failed: %s", err)
        return PublishResult(
            platform="telegram", success=False, mode="live",
            message=f"notify failed: {err}",
        )

    def publish(self, request: PublishRequest) -> PublishResult:
        media = request.primary_media
        message = request.full_text or request.caption or request.title or "Kola content"

        if not media or not Path(media).is_file():
            return PublishResult(
                platform="telegram", success=False, mode="live",
                message=f"no media file to send (got: {media})",
            )

        # For media, still use text notification (video files are too large for bot API)
        text = f"{message}\n📎 {Path(media).name}"
        ok, err = self._api_send_message(self.target, text)
        if ok:
            logger.info("[telegram] sent OK: %s", Path(media).name)
            return PublishResult(
                platform="telegram", success=True, mode="live",
                message=f"notified about {Path(media).name} to {self.target}",
                data={"target": self.target, "media": media},
            )
        logger.error("[telegram] send failed: %s", err)
        return PublishResult(
            platform="telegram", success=False, mode="live",
            message=f"send failed: {err}",
        )
