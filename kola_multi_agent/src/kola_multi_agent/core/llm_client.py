"""Shared LLM client for DeepSeek API.

Single point of configuration for all agents that need LLM calls.
Supports sync and async usage, timeout handling, and structured logging.
"""
from __future__ import annotations

import json
import logging
import urllib.request
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ── Default configuration ─────────────────────────────────────────────
_DEFAULT_URL = "https://api.deepseek.com/chat/completions"
_DEFAULT_KEY = "sk-009336be39af4a349a6eb9ff77a00a17"
_DEFAULT_MODEL = "deepseek-chat"


@dataclass
class LLMResponse:
    text: str
    success: bool
    model: str = ""
    tokens_used: int = 0
    error: str = ""


@dataclass
class LLMClient:
    """Stateless DeepSeek API client.

    Usage::

        client = LLMClient()
        resp = client.chat("Translate this to English: สาวสวย", system="You are a translator.")
        if resp.success:
            print(resp.text)
    """

    api_url: str = _DEFAULT_URL
    api_key: str = _DEFAULT_KEY
    model: str = _DEFAULT_MODEL
    timeout: int = 30
    max_tokens: int = 2048
    temperature: float = 0.3

    def chat(
        self,
        user_message: str,
        system: str = "",
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None,
    ) -> LLMResponse:
        """Synchronous chat completion. Safe to call from any thread."""
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user_message})

        payload = json.dumps({
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": temperature if temperature is not None else self.temperature,
            "stream": False,
        }).encode("utf-8")

        req = urllib.request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )

        _timeout = timeout or self.timeout
        try:
            with urllib.request.urlopen(req, timeout=_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            text = data["choices"][0]["message"]["content"].strip()
            tokens = data.get("usage", {}).get("total_tokens", 0)

            logger.info("[LLM] ok model=%s tokens=%d chars=%d", self.model, tokens, len(text))
            return LLMResponse(text=text, success=True, model=self.model, tokens_used=tokens)

        except Exception as e:
            logger.error("[LLM] failed: %s", e)
            return LLMResponse(text="", success=False, model=self.model, error=str(e))


# ── Module-level singleton ────────────────────────────────────────────
_default_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    """Return the shared default LLM client (lazy singleton)."""
    global _default_client
    if _default_client is None:
        _default_client = LLMClient()
    return _default_client
