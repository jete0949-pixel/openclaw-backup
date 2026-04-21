"""Tests for TranslatorAgent and LLM client."""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest

from kola_multi_agent.agents.translator_agent import (
    TranslatorAgent,
    _translate_prompt_fallback,
    _contains_thai,
    _strip_style_commands,
)
from kola_multi_agent.core.llm_client import LLMClient, LLMResponse


# ═══════════════════════════════════════════════════════════════════════
# _contains_thai
# ═══════════════════════════════════════════════════════════════════════

class TestContainsThai:
    def test_thai_text(self):
        assert _contains_thai("สาวสวย")

    def test_english_text(self):
        assert not _contains_thai("beautiful girl")

    def test_mixed(self):
        assert _contains_thai("3 สาว by the sea")

    def test_empty(self):
        assert not _contains_thai("")


# ═══════════════════════════════════════════════════════════════════════
# _strip_style_commands
# ═══════════════════════════════════════════════════════════════════════

class TestStripStyleCommands:
    def test_removes_style_prefix(self):
        result = _strip_style_commands("สาวสวย ให้ใช้สไตล์ NSFW")
        assert "NSFW" not in result
        assert "สาวสวย" in result

    def test_keeps_prompt_content(self):
        result = _strip_style_commands("สาวเอเชียใส่บิกินี่ริมทะเล")
        assert "สาวเอเชียใส่บิกินี่ริมทะเล" == result


# ═══════════════════════════════════════════════════════════════════════
# _translate_prompt_fallback (dictionary-based)
# ═══════════════════════════════════════════════════════════════════════

class TestDictionaryFallback:
    def test_basic_translation(self):
        result = _translate_prompt_fallback("สาวสวย")
        assert "beautiful girl" in result

    def test_compound_translation(self):
        result = _translate_prompt_fallback("สาวสวยผมยาวริมทะเล")
        assert "beautiful girl" in result
        assert "long hair" in result
        assert "by the sea" in result

    def test_ethnicity(self):
        result = _translate_prompt_fallback("สาวเอเชีย")
        assert "Asian" in result

    def test_clothing(self):
        result = _translate_prompt_fallback("ใส่กางในจีสตริง")
        assert "wearing" in result
        assert "g-string" in result

    def test_already_english(self):
        result = _translate_prompt_fallback("beautiful girl on beach")
        assert result == "beautiful girl on beach"

    def test_empty_returns_default(self):
        result = _translate_prompt_fallback("ก็แค่")
        assert "beautiful cinematic portrait" in result

    def test_residual_thai_cleaned(self):
        result = _translate_prompt_fallback("สาวสวย กำลังนั่งเล่น")
        # residual Thai like กำลังนั่งเล่น should be cleaned
        assert not _contains_thai(result)


# ═══════════════════════════════════════════════════════════════════════
# LLMClient
# ═══════════════════════════════════════════════════════════════════════

class TestLLMClient:
    def test_chat_success(self):
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"choices":[{"message":{"content":"hello"}}],"usage":{"total_tokens":10}}'
        mock_response.__enter__ = lambda s: s
        mock_response.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_response):
            client = LLMClient()
            resp = client.chat("test")
            assert resp.success
            assert resp.text == "hello"
            assert resp.tokens_used == 10

    def test_chat_failure(self):
        with patch("urllib.request.urlopen", side_effect=Exception("timeout")):
            client = LLMClient()
            resp = client.chat("test")
            assert not resp.success
            assert "timeout" in resp.error


# ═══════════════════════════════════════════════════════════════════════
# TranslatorAgent
# ═══════════════════════════════════════════════════════════════════════

class TestTranslatorAgent:
    def setup_method(self):
        TranslatorAgent.clear_cache()

    def test_english_passthrough(self):
        agent = TranslatorAgent()
        result = agent.translate("beautiful girl on beach")
        assert result == "beautiful girl on beach"

    def test_empty_returns_default(self):
        agent = TranslatorAgent()
        assert agent.translate("") == "beautiful cinematic portrait"

    @patch("kola_multi_agent.agents.translator_agent.get_llm_client")
    def test_llm_translation(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.chat.return_value = LLMResponse(
            text="3 sexy Asian girls wearing g-string underwear",
            success=True,
            model="deepseek-chat",
            tokens_used=20,
        )
        mock_get_client.return_value = mock_client

        agent = TranslatorAgent()
        agent._client = mock_client
        result = agent.translate("สาวเอเชียสุดเซ็กซี่ 3คน ใส่กางในจีสตริง")
        assert "Asian" in result
        assert "g-string" in result

    @patch("kola_multi_agent.agents.translator_agent.get_llm_client")
    def test_llm_failure_uses_fallback(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.chat.return_value = LLMResponse(
            text="", success=False, error="timeout"
        )
        mock_get_client.return_value = mock_client

        agent = TranslatorAgent()
        agent._client = mock_client
        result = agent.translate("สาวสวยริมทะเล")
        # Should fallback to dictionary
        assert "beautiful girl" in result
        assert "by the sea" in result

    @patch("kola_multi_agent.agents.translator_agent.get_llm_client")
    def test_cache_prevents_duplicate_calls(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.chat.return_value = LLMResponse(
            text="beautiful girl by the sea", success=True, model="deepseek-chat"
        )
        mock_get_client.return_value = mock_client

        agent = TranslatorAgent()
        agent._client = mock_client

        # First call — hits LLM
        agent.translate("สาวสวยริมทะเล")
        # Second call — should use cache
        agent.translate("สาวสวยริมทะเล")

        assert mock_client.chat.call_count == 1
