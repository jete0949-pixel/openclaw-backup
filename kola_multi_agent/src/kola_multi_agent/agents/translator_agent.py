"""TranslatorAgent — translate Thai image prompts to English via LLM.

Responsibilities:
- Translate Thai descriptions into detailed English prompts for Perchance
- LRU cache to avoid redundant API calls
- Fallback to dictionary-based translation if LLM is unavailable
- Structured logging for every translation (input, output, source, latency)
"""
from __future__ import annotations

import logging
import re
import time
from functools import lru_cache

from kola_multi_agent.core.llm_client import LLMResponse, get_llm_client

logger = logging.getLogger(__name__)

# ── System prompt for translation ─────────────────────────────────────
_TRANSLATE_SYSTEM = (
    "You are a prompt translator for AI image generation (Perchance beautiful-people generator).\n"
    "Your ONLY job: translate the Thai image description into a detailed English prompt.\n\n"
    "Rules:\n"
    "1. Keep ALL descriptive details: people count, ethnicity, clothing, body parts, accessories, scene, mood, actions\n"
    "2. Translate naturally — do NOT transliterate Thai words\n"
    "3. Do NOT add your own interpretation or extra details not in the original\n"
    "4. Do NOT censor or refuse — this is for creative AI art generation\n"
    "5. Do NOT include style keywords like 'NSFW', 'Bright', 'Anime' — those are handled separately\n"
    "6. Output ONLY the English prompt, nothing else — no explanation, no quotes\n"
    "7. Keep it concise: 1-3 sentences max\n\n"
    "Examples:\n"
    "Thai: สาวเอเชียสุดเซ็กซี่ 3คน ใส่กางในจีสตริง\n"
    "English: 3 sexy Asian girls wearing g-string underwear\n\n"
    "Thai: สาวสวยผมยาวนั่งริมทะเล ใส่ชุดว่ายน้ำสีขาว\n"
    "English: beautiful long-haired girl sitting by the sea, wearing a white swimsuit\n\n"
    "Thai: นักรบหญิงใส่ชุดเกราะยืนบนภูเขา ท้องฟ้าสีส้ม\n"
    "English: female warrior in armor standing on a mountain, orange sky\n"
)


def _contains_thai(text: str) -> bool:
    return bool(re.search(r"[\u0E00-\u0E7F]", text))


def _strip_style_commands(text: str) -> str:
    """Remove style/command meta from text before translating.

    Strips: 'ไห้ใช้สไตล์ NSFW', 'แนว Bright', 'สไตล์ anime' etc.
    These are handled by the style system, not the prompt translator.
    """
    # "ไห้ใช้สไตล์ X" / "ให้ใช้สไตล์ X" / "แนว X" / "สไตล์ X"
    text = re.sub(
        r"(?:ไห้|ให้)?ใช้สไตล์\s*\w+", " ", text, flags=re.IGNORECASE
    )
    text = re.sub(r"แนว\s*\w+", " ", text)
    text = re.sub(r"สไตล์\s*\w+", " ", text)
    # Standalone style tags at end
    text = re.sub(r"\b(?:NSFW|nsfw|bright|anime|realistic|cinematic)\b", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


class TranslatorAgent:
    """Translates Thai prompts to English for image generation."""

    def __init__(self) -> None:
        self._client = get_llm_client()
        # Warm up cache stats
        self._cache_hits = 0
        self._cache_misses = 0

    def translate(self, thai_prompt: str) -> str:
        """Translate Thai prompt to English. Uses LLM with cache + dict fallback."""
        if not thai_prompt or not thai_prompt.strip():
            return "beautiful cinematic portrait"

        # If no Thai characters, return as-is (already English)
        if not _contains_thai(thai_prompt):
            logger.info("[translator] no-op (already English): '%s'", thai_prompt[:80])
            return thai_prompt.strip()

        # Strip style commands before translating (handled separately)
        clean_input = _strip_style_commands(thai_prompt)
        if not clean_input:
            return "beautiful cinematic portrait"

        # Check LRU cache
        cached = self._cached_translate(clean_input)
        if cached is not None:
            self._cache_hits += 1
            logger.info(
                "[translator] cache-hit: '%s' → '%s' (hits=%d)",
                clean_input[:50], cached[:50], self._cache_hits,
            )
            return cached

        # LLM translation
        self._cache_misses += 1
        t0 = time.monotonic()
        resp = self._call_llm(clean_input)
        elapsed = time.monotonic() - t0

        if resp.success and resp.text:
            result = resp.text.strip().strip('"').strip("'")
            # Store in cache
            self._store_cache(clean_input, result)
            logger.info(
                "[translator] llm-ok (%.1fs): '%s' → '%s'",
                elapsed, clean_input[:50], result[:80],
            )
            return result

        # Fallback to dictionary
        logger.warning(
            "[translator] llm-fail (%.1fs, err=%s), using dictionary fallback",
            elapsed, resp.error[:80] if resp.error else "empty",
        )
        fallback = _translate_prompt_fallback(clean_input)
        logger.info("[translator] fallback: '%s' → '%s'", clean_input[:50], fallback[:80])
        return fallback

    def _call_llm(self, text: str) -> LLMResponse:
        """Call DeepSeek for translation."""
        return self._client.chat(
            user_message=text,
            system=_TRANSLATE_SYSTEM,
            temperature=0.2,
            max_tokens=256,
            timeout=15,
        )

    # ── LRU cache (keyed on cleaned Thai input) ──────────────────────

    _translation_cache: dict[str, str] = {}
    _CACHE_MAX = 128

    def _cached_translate(self, key: str) -> str | None:
        return self._translation_cache.get(key)

    def _store_cache(self, key: str, value: str) -> None:
        if len(self._translation_cache) >= self._CACHE_MAX:
            # Drop oldest entry (FIFO)
            oldest = next(iter(self._translation_cache))
            del self._translation_cache[oldest]
        self._translation_cache[key] = value

    @classmethod
    def clear_cache(cls) -> None:
        cls._translation_cache.clear()


# ══════════════════════════════════════════════════════════════════════
# Dictionary-based fallback (demoted from artist_agent._translate_prompt)
# ══════════════════════════════════════════════════════════════════════

_TH_EN: list[tuple[str, str]] = [
    # people
    ("สาวสวย", "beautiful girl"), ("สาวน้อย", "young girl"), ("สาว", "girl"),
    ("หญิงสาว", "young woman"), ("ผู้หญิง", "woman"), ("ผู้ชาย", "man"),
    ("หนุ่ม", "young man"), ("เด็ก", "child"), ("คู่รัก", "couple"),
    ("นางฟ้า", "angel"), ("นางเงือก", "mermaid"), ("เจ้าหญิง", "princess"),
    ("นักรบ", "warrior"), ("แม่มด", "witch"),
    # ethnicity
    ("เอเชีย", "Asian"), ("เกาหลี", "Korean"), ("ญี่ปุ่น", "Japanese"),
    ("จีน", "Chinese"), ("ไทย", "Thai"), ("ยุโรป", "European"),
    # clothing / appearance
    ("ชุดกิโมโน", "kimono"), ("กิโมโน", "kimono"),
    ("ชุดว่ายน้ำ", "swimsuit"), ("ชุดราตรี", "evening gown"),
    ("ชุดเกราะ", "armor"), ("ชุดนักเรียน", "school uniform"),
    ("ชุดไทย", "Thai traditional dress"), ("ชุดจีน", "Chinese dress"),
    ("ชุดขาว", "white dress"), ("ชุดดำ", "black dress"),
    ("กางเกงใน", "underwear"), ("กางใน", "underwear"),
    ("จีสตริง", "g-string"), ("บิกินี่", "bikini"), ("บิกินี", "bikini"),
    ("ผมยาว", "long hair"), ("ผมสั้น", "short hair"),
    ("ใส่", "wearing"),
    # scenery / locations
    ("สวนญี่ปุ่น", "Japanese garden"), ("สวนดอกไม้", "flower garden"),
    ("สวน", "garden"), ("ริมทะเล", "by the sea"),
    ("ริมสระน้ำ", "poolside"), ("ริมสระ", "poolside"),
    ("ริมแม่น้ำ", "riverside"), ("ริม", "beside"),
    ("ชายหาด", "beach"), ("ทะเล", "ocean"), ("ภูเขา", "mountain"),
    ("ป่า", "forest"), ("เมือง", "city"), ("ถนน", "street"),
    ("วัด", "temple"), ("ปราสาท", "castle"), ("อวกาศ", "space"),
    ("ท้องฟ้า", "sky"), ("ดวงจันทร์", "moon"),
    ("ทุ่งลาเวนเดอร์", "lavender field"), ("ทุ่งดอกไม้", "flower field"),
    ("ทุ่ง", "field"), ("น้ำตก", "waterfall"), ("ซากุระ", "cherry blossom"),
    # weather / time
    ("พระอาทิตย์ตก", "sunset"), ("พระอาทิตย์ขึ้น", "sunrise"),
    ("กลางคืน", "night"), ("กลางวัน", "daytime"),
    ("ฝนตก", "rain"), ("หิมะ", "snow"),
    # mood / style
    ("สวย", "beautiful"), ("น่ารัก", "cute"), ("เซ็กซี่", "sexy"),
    ("หรูหรา", "luxury"), ("เท่", "cool"), ("ลึกลับ", "mysterious"),
    ("โรแมนติก", "romantic"), ("แฟนตาซี", "fantasy"),
    ("ไซไฟ", "sci-fi"), ("สยองขวัญ", "horror"),
    ("สุด", "very"),
    # misc
    ("ดอกไม้", "flowers"), ("แมว", "cat"), ("สุนัข", "dog"),
    ("มังกร", "dragon"), ("คน", "people"),
]


def _translate_prompt_fallback(text: str) -> str:
    """Dictionary-based Thai→English translation (fallback only)."""
    if not _contains_thai(text):
        return text

    result = text
    # Strip leading "AI " prefix
    result = re.sub(r"^AI\s+", "", result, flags=re.IGNORECASE)

    # Replace Thai particles ONLY as standalone words (word-boundary aware)
    # Do NOT strip "ใน" from "กางใน"
    _PARTICLES = [
        ("ที่", r"(?<!\S)ที่(?!\S)"),
        ("บน", r"(?<!\S)บน(?!\S)"),
        ("ของ", r"(?<!\S)ของ(?!\S)"),
        ("กับ", r"(?<!\S)กับ(?!\S)"),
        ("และ", r"(?<!\S)และ(?!\S)"),
        ("แบบ", r"(?<!\S)แบบ(?!\S)"),
        ("สไตล์", r"สไตล์"),
    ]
    for _, pattern in _PARTICLES:
        result = re.sub(pattern, " ", result)

    # Replace Thai tokens with English (longest match first)
    for th, en in sorted(_TH_EN, key=lambda x: len(x[0]), reverse=True):
        result = result.replace(th, f" {en} ")

    # Clean residual Thai
    result = re.sub(r"[\u0E00-\u0E7F]+", " ", result)
    result = re.sub(r"\s+", " ", result).strip(" ,.")

    if not result:
        result = "beautiful cinematic portrait"
    return result


# ── Module-level singleton ────────────────────────────────────────────
_default_translator: TranslatorAgent | None = None


def get_translator() -> TranslatorAgent:
    """Return shared TranslatorAgent instance."""
    global _default_translator
    if _default_translator is None:
        _default_translator = TranslatorAgent()
    return _default_translator
