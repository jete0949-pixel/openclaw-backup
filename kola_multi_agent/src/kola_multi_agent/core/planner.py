from __future__ import annotations

import re
from dataclasses import dataclass, field

from kola_multi_agent.core.models import Task, TaskType
from kola_multi_agent.config.video_defaults import SECONDS_PER_IMAGE


# ---------------------------------------------------------------------------
# Structured intent output
# ---------------------------------------------------------------------------

@dataclass
class ParsedIntent:
    """Structured representation of a single user intent."""

    intent: str  # create_image | make_video | write_text | publish | pipeline
    prompt: str = ""
    count: int = 1
    style: str = "social"
    platforms: list[str] = field(default_factory=list)
    source: str = ""  # latest_images | latest_video | explicit path
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Thai keyword tables (easy to extend)
# ---------------------------------------------------------------------------

_IMAGE_KW = [
    "สร้างภาพ", "สร้างรูป", "generate image", "make image",
    "วาดภาพ", "วาดรูป", "ทำภาพ", "ทำรูป",
]

_VIDEO_KW = [
    "ทำคลิป", "สร้างคลิป", "ตัดคลิป",
    "ทำวิดีโอ", "สร้างวิดีโอ", "make video", "create video",
    "ทำวีดีโอ", "สร้างวีดีโอ",
    "ทำคลิปสั้น", "ทำ reels", "ทำ shorts",
]

_WRITE_KW = [
    "แคปชั่น", "caption", "title", "hashtag", "seo",
    "เขียน", "เขียนข้อความ", "เขียนโพสต์", "เขียนคำบรรยาย",
]

_PUBLISH_KW = [
    "โพสต์", "publish", "ลงเพจ", "ลงติ๊กต", "ลงยูทูป",
    "อัปโหลด", "upload",
]

_TELEGRAM_KW = [
    "ส่ง telegram", "ส่งเทเลแกรม", "ส่งไลน์เทเลแกรม",
    "telegram", "เทเลแกรม", "ส่งมาให้", "ส่งให้",
    "ส่งไป telegram", "ส่งไปเทเลแกรม",
]

_PIPELINE_KW = [
    "ครบชุด", "one shot", "ครบทุกขั้นตอน",
    "ทำคอนเทนต์ตั้งแต่สร้างภาพ",
    "สร้างภาพ ทำคลิป เขียนแคปชั่น",
    "จัดเต็ม", "ทำทุกอย่าง",
]

_LATEST_KW = [
    "ล่าสุด", "latest", "อันล่าสุด", "ภาพล่าสุด", "คลิปล่าสุด",
    "เอาภาพ", "เอารูป", "เอาคลิป", "นำภาพ",
]

_STYLE_MAP: dict[str, list[str]] = {
    "informative": ["ข่าว", "อัปเดต", "update", "news", "สรุป", "รีวิว"],
    "storytelling": ["เล่า", "story", "เบื้องหลัง", "vlog", "เรื่องราว"],
    "engagement":  ["hook", "ไวรัล", "engagement", "ชวนคุย", "ถาม"],
}

_PLATFORM_MAP: dict[str, list[str]] = {
    "facebook": ["facebook", "เฟส", "เพจ", "fb"],
    "tiktok":   ["tiktok", "ติ๊กต", "tt"],
    "youtube":  ["youtube", "ยูทูป", "yt"],
    "telegram": ["telegram", "เทเลแกรม"],
}

_NOISE_TOKENS = [
    "สร้างภาพ", "สร้างรูป", "วาดภาพ", "วาดรูป", "ทำภาพ", "ทำรูป",
    "ให้หน่อย", "จำนวน", "รูป", "ภาพ",
    "แล้วทำคอนเทนต์ตั้งแต่สร้างภาพ", "แล้วทำคอนเทนต์ตั้งแต่",
    "ครบทุกขั้นตอน", "one shot", "ครบชุด", "จัดเต็ม", "ทำทุกอย่าง",
    "ทำคอนเทนต์ตั้งแต่สร้างภาพ",
    "แล้วทำวิดีโอ", "แล้วสร้างวิดีโอ", "แล้วทำคลิป", "แล้วสร้างคลิป",
    "แล้วทำวีดีโอ", "แล้วสร้างวีดีโอ",
    "พร้อมสร้างวิดีโอ", "พร้อมสร้างวีดีโอ", "พร้อมทำวิดีโอ", "พร้อมทำวีดีโอ",
    "พร้อมเสียงเพลง", "พร้อมเพลง", "ใส่เพลง",
    "แล้วส่ง telegram", "แล้วส่งเทเลแกรม", "แล้วส่งไป telegram",
    "แล้วส่ง", "ส่ง telegram", "ส่งเทเลแกรม",
    "ทำวิดีโอ", "สร้างวิดีโอ", "ทำวีดีโอ", "สร้างวีดีโอ",
    "ทำคลิป", "สร้างคลิป",
    "telegram", "Telegram", "เทเลแกรม",
]


# ---------------------------------------------------------------------------
# CommandPlanner
# ---------------------------------------------------------------------------

class CommandPlanner:
    """Parse Thai natural-language commands into structured intents and tasks."""

    # -- public -----------------------------------------------------------

    def parse(self, command: str) -> list[ParsedIntent]:
        """Return structured intents from a raw command string."""
        n = command.strip().lower()
        intents: list[ParsedIntent] = []

        if self._hit(n, _PIPELINE_KW):
            return [ParsedIntent(
                intent="pipeline",
                prompt=self._extract_prompt(command),
                count=self._extract_count(command),
                style=self._extract_style(n),
            )]

        if self._hit(n, _IMAGE_KW):
            intents.append(ParsedIntent(
                intent="create_image",
                prompt=self._extract_prompt(command),
                count=self._extract_count(command),
            ))

        if self._hit(n, _VIDEO_KW):
            intents.append(ParsedIntent(
                intent="make_video",
                source="latest_images",
            ))

        if self._hit(n, _WRITE_KW):
            intents.append(ParsedIntent(
                intent="write_text",
                style=self._extract_style(n),
            ))

        if self._hit(n, _PUBLISH_KW):
            intents.append(ParsedIntent(
                intent="publish",
                platforms=self._extract_platforms(n),
            ))

        if self._hit(n, _TELEGRAM_KW):
            intents.append(ParsedIntent(
                intent="send_telegram",
            ))

        # Detect compound pipeline: image + video + telegram in one command
        has_image = any(i.intent == "create_image" for i in intents)
        has_video = any(i.intent == "make_video" for i in intents)
        has_telegram = any(i.intent == "send_telegram" for i in intents)
        if has_image and has_video and has_telegram:
            # Already decomposed — keep as-is
            pass
        elif has_image and has_video and not has_telegram:
            # image + video — add telegram notification
            intents.append(ParsedIntent(intent="send_telegram"))
        elif has_image and has_telegram and not has_video:
            # "สร้างรูป AI แล้วส่ง Telegram" — add video step
            pass  # user didn't ask for video, respect that

        if not intents:
            intents.append(ParsedIntent(
                intent="write_text",
                style="social",
                extra={"raw_command": command},
            ))
        return intents

    def plan(self, command: str) -> list[Task]:
        """Convert parsed intents into executable Task objects."""
        intents = self.parse(command)
        tasks: list[Task] = []

        for it in intents:
            if it.intent == "pipeline":
                video_payload = {"source": "latest_images", "duration_per_image": SECONDS_PER_IMAGE}
                audio_hint = self._extract_audio_hint(command)
                if audio_hint:
                    video_payload["audio_hint"] = audio_hint
                return [
                    Task(TaskType.CREATE_IMAGE, {"prompt": it.prompt, "count": it.count}),
                    Task(TaskType.MAKE_VIDEO, video_payload),
                    Task(TaskType.WRITE_TEXT, {"style": it.style}),
                    Task(TaskType.SEND_TELEGRAM, {}),
                ]
            if it.intent == "create_image":
                tasks.append(Task(TaskType.CREATE_IMAGE, {"prompt": it.prompt, "count": it.count}))
            elif it.intent == "make_video":
                video_payload = {"source": it.source or "latest_images", "duration_per_image": SECONDS_PER_IMAGE}
                # Extract audio hint from command (เพลง X)
                audio_hint = self._extract_audio_hint(command)
                if audio_hint:
                    video_payload["audio_hint"] = audio_hint
                tasks.append(Task(TaskType.MAKE_VIDEO, video_payload))
            elif it.intent == "write_text":
                payload: dict = {"style": it.style}
                if it.extra:
                    payload.update(it.extra)
                tasks.append(Task(TaskType.WRITE_TEXT, payload))
            elif it.intent == "publish":
                tasks.append(Task(TaskType.PUBLISH, {"platforms": it.platforms}))
            elif it.intent == "send_telegram":
                tasks.append(Task(TaskType.SEND_TELEGRAM, {}))
        return tasks

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def _hit(text: str, keywords: list[str]) -> bool:
        return any(k in text for k in keywords)

    @staticmethod
    def _extract_count(text: str) -> int:
        m = re.search(r"(\d{1,3})\s*(?:รูป|ภาพ|ชิ้น|อัน|pic|image)?", text, re.IGNORECASE)
        return max(1, min(int(m.group(1)), 30)) if m else 6

    @staticmethod
    def _extract_prompt(text: str) -> str:
        cleaned = text.strip()
        for token in _NOISE_TOKENS:
            cleaned = cleaned.replace(token, " ")
        cleaned = re.sub(r"\d{1,3}\s*(?:รูป|ภาพ|ชิ้น|อัน)?", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,")
        return cleaned or "beautiful cinematic portrait"

    @staticmethod
    def _extract_style(normalized: str) -> str:
        for style, keywords in _STYLE_MAP.items():
            if any(k in normalized for k in keywords):
                return style
        return "social"

    @staticmethod
    def _extract_platforms(normalized: str) -> list[str]:
        platforms: list[str] = []
        for platform, keywords in _PLATFORM_MAP.items():
            if any(k in normalized for k in keywords):
                platforms.append(platform)
        return platforms or ["facebook", "tiktok", "youtube"]

    @staticmethod
    def _extract_audio_hint(text: str) -> str:
        """Extract audio/music name hint from command (e.g. 'เพลง ลาก่อน' → 'ลาก่อน')."""
        m = re.search(r"เพลง\s*(\S+)", text)
        if m:
            return m.group(1).strip()
        return ""
