"""CommandPlanner v2 — Thai Natural Language Understanding for Kola.

Understands natural Thai speech, not just rigid keyword commands.
Handles context references, style descriptions, multi-step goals,
and asks clarification when intent is unclear.

Examples it can parse:
    "เอารูปล่าสุดมาทำคลิปให้หน่อย"
    "ขอสาวหวานๆ 6 รูป แนวดูแพง"
    "ทำต่อจากเมื่อกี้ แล้วส่งมาให้ดู"
    "เอาแบบเดิมแต่เปลี่ยนเพลง"
    "ขอแซ่บแต่ไม่โป๊"
    "เมื่อกี้ยังไม่สวย เอาใหม่"
    "ส่งงานล่าสุดมาอีกที"
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from kola_multi_agent.core.models import Task, TaskType
from kola_multi_agent.core.context_memory import ContextMemory, SessionContext


# ═══════════════════════════════════════════════════════════════════════
# Parsed output
# ═══════════════════════════════════════════════════════════════════════

@dataclass
class ParsedIntent:
    """Structured representation of a single user intent."""
    intent: str  # create_image | make_video | send_telegram | redo | clarify | faq | chat
    prompt: str = ""
    count: int = 0          # 0 = use default
    style_tags: list[str] = field(default_factory=list)
    source: str = ""        # latest_images | latest_video | context
    audio_hint: str = ""    # music name hint from command
    use_context: bool = False  # refers to previous session
    extra: dict = field(default_factory=dict)


@dataclass
class PlanResult:
    """Result of planning — either tasks to execute or a question to ask."""
    tasks: list[Task] = field(default_factory=list)       # v1 compat
    intents: list[ParsedIntent] = field(default_factory=list)  # v2 rich intents
    clarification: str = ""   # non-empty = ask this instead of executing
    acknowledgment: str = ""  # friendly confirmation message


# ═══════════════════════════════════════════════════════════════════════
# Thai NLU patterns — fuzzy, overlapping, spoken-language friendly
# ═══════════════════════════════════════════════════════════════════════

# --- Intent signals (scored, not binary) ---

# --- Chat override / negation signals ---
# When these appear, the user is TALKING ABOUT actions, not commanding them.
_CHAT_OVERRIDE_SIGNALS = [
    # Negation: "ห้ามสร้าง", "อย่าสร้าง", "ไม่ได้ให้สร้าง"
    ("ห้ามสร้าง", 20), ("อย่าสร้าง", 20), ("ไม่ต้องสร้าง", 20),
    ("ยังไม่ต้องสร้าง", 20), ("ไม่ได้ให้สร้าง", 20), ("ไม่ได้ไห้สร้าง", 20),
    ("ไม่ได้สั่งสร้าง", 20), ("หยุดสร้าง", 20),
    # Meta-discussion: "คุยเรื่อง...", "พูดถึง..."
    ("คุยเรื่อง", 15), ("พูดเรื่อง", 15), ("ถามเรื่อง", 15),
    ("พูดถึง", 12), ("คุยกัน", 12), ("ไห้มึงคุย", 15), ("ให้คุย", 12),
    ("ไห้คุย", 12), ("แค่คุย", 15), ("อยากคุย", 12),
    # Complaints about behavior
    ("ทำไมสร้าง", 15), ("ทำไมมึงสร้าง", 18),
    ("ไม่ได้บอกให้สร้าง", 20), ("กูไม่ได้สั่ง", 18),
    ("กูไม่ได้ไห้สร้าง", 20), ("กูไม่ได้ให้สร้าง", 20),
    # "ยังไม่ผ่าน" (hasn't passed yet — discussing quality)
    ("ยังไม่ผ่าน", 10), ("ยังไม่ดี", 8),
]

_IMAGE_SIGNALS = [
    # Direct commands
    ("สร้างภาพ", 10), ("สร้างรูป", 10), ("ทำภาพ", 10), ("ทำรูป", 10),
    ("วาดภาพ", 10), ("วาดรูป", 10), ("generate", 10), ("make image", 10),
    # Requests (ขอ + subject = want images)
    ("ขอรูป", 9), ("ขอภาพ", 9),
    # Casual/spoken
    ("เอารูป", 7), ("เอาภาพ", 7),
    ("อยากได้รูป", 9), ("อยากได้ภาพ", 9),
    # Implied by subject description (lower confidence)
    ("ขอสาว", 7), ("ขอหนุ่ม", 7), ("ขอแนว", 6), ("ขอแบบ", 5),
    # Redo
    ("เอาใหม่", 8), ("ใหม่อีกที", 8), ("ไม่สวย", 6), ("ไม่ชอบ", 5),
    ("ยังไม่ดี", 6), ("ไม่โอเค", 5), ("ทำใหม่", 8), ("ลองใหม่", 8),
    ("เปลี่ยนรูป", 8), ("แก้รูป", 7),
]

_VIDEO_SIGNALS = [
    ("ทำคลิป", 10), ("สร้างคลิป", 10), ("ตัดคลิป", 10),
    ("ทำวิดีโอ", 10), ("สร้างวิดีโอ", 10), ("ทำวีดีโอ", 10), ("สร้างวีดีโอ", 10),
    ("make video", 10), ("create video", 10),
    ("ทำคลิปสั้น", 10), ("ทำ reels", 10), ("ทำ shorts", 10),
    ("เอามาทำคลิป", 9), ("เอามาตัดคลิป", 9),
    ("ทำเป็นคลิป", 9), ("ทำเป็นวิดีโอ", 9), ("ทำเป็นวีดีโอ", 9),
    ("รวมเป็นคลิป", 9),
]

_SEND_SIGNALS = [
    ("ส่งมา", 9), ("ส่งให้", 9), ("ส่งมาดู", 9), ("ส่งมาให้ดู", 10),
    ("ส่ง telegram", 10), ("ส่งเทเลแกรม", 10), ("ส่งมาอีกที", 9),
    ("ส่งงาน", 8), ("ส่งไฟล์", 8), ("ขอดู", 7), ("ดูหน่อย", 6),
    ("ส่งไป", 7), ("ส่งมาที", 8),
]

_CONTEXT_SIGNALS = [
    ("เมื่อกี้", 10), ("ล่าสุด", 9), ("อันเดิม", 10), ("แบบเดิม", 10),
    ("งานก่อนหน้า", 10), ("ทำต่อ", 9), ("ต่อจากเมื่อกี้", 10),
    ("เอาอันเดิม", 10), ("เอาแบบเดิม", 10), ("อันที่แล้ว", 9),
    ("จากเมื่อกี้", 10), ("คลิปเมื่อกี้", 9), ("รูปเมื่อกี้", 9),
    ("งานเดิม", 9), ("ตัวเดิม", 8), ("ของเดิม", 8),
    ("คราวก่อน", 9), ("ครั้งที่แล้ว", 9),
]

_REDO_SIGNALS = [
    ("เอาใหม่", 10), ("ทำใหม่", 10), ("ลองใหม่", 10),
    ("ยังไม่สวย", 9), ("ยังไม่ดี", 9), ("ไม่ชอบ", 8), ("ไม่โอเค", 8),
    ("ไม่ได้เรื่อง", 8), ("แย่", 7), ("ห่วย", 7),
    ("ใหม่อีกที", 9), ("อีกรอบ", 9), ("อีกชุด", 8),
]

_CHANGE_SIGNALS = [
    ("เปลี่ยนเพลง", 10), ("เปลี่ยนเสียง", 9), ("เปลี่ยนสไตล์", 9),
    ("เปลี่ยนแนว", 9), ("แต่เปลี่ยน", 8), ("แต่ใช้เพลง", 8),
    ("ใส่เพลง", 7), ("เพลงอื่น", 8), ("เพลงใหม่", 8),
]


# --- Style tags dictionary ---

_STYLE_TAGS: list[tuple[str, list[str]]] = [
    # (tag_name, [Thai keywords])
    ("bright",      ["bright", "ไบรท์"]),
    ("nsfw",        ["nsfw", "18+", "ผู้ใหญ่"]),
    ("sweet",       ["หวาน", "หวานๆ", "น่ารัก", "คิวท์", "cute", "sweet", "อ่อนโยน"]),
    ("luxury",      ["ดูแพง", "หรูหรา", "luxury", "ไฮโซ", "ลูกคุณหนู", "ผู้ดี", "โซฟิสติเคท"]),
    ("soft",        ["ละมุน", "นุ่มนวล", "soft", "อบอุ่น", "พาสเทล", "pastel"]),
    ("sexy",        ["แซ่บ", "เซ็กซี่", "sexy", "ร้อนแรง", "ดุ", "สวยเฉียบ"]),
    ("dark",        ["ดาร์ก", "dark", "มืด", "เท่", "ลึกลับ", "gothic"]),
    ("clean",       ["สะอาด", "มินิมอล", "minimal", "เรียบ", "clean"]),
    ("cinematic",   ["ซีเนมา", "cinematic", "หนัง", "ภาพยนตร์", "epic"]),
    ("anime",       ["อนิเมะ", "anime", "การ์ตูน", "manga", "มังงะ"]),
    ("realistic",   ["เหมือนจริง", "realistic", "ถ่ายจริง", "photorealistic"]),
    ("vintage",     ["วินเทจ", "vintage", "retro", "เรโทร", "ย้อนยุค"]),
    ("fantasy",     ["แฟนตาซี", "fantasy", "เวทมนตร์", "magical"]),
    ("nature",      ["ธรรมชาติ", "nature", "ป่า", "ทะเล", "ภูเขา"]),
]

_NEGATIVE_STYLE: list[tuple[str, list[str]]] = [
    ("no_nude",     ["ไม่โป๊", "ไม่เปลือย", "ไม่โป้", "สุภาพ", "เรียบร้อย", "ไม่เซ็กซี่"]),
    ("no_dark",     ["ไม่ดาร์ก", "ไม่มืด", "สว่าง"]),
    ("no_scary",    ["ไม่น่ากลัว", "ไม่สยอง"]),
]

# --- Music hint patterns ---

_MUSIC_PATTERNS = [
    r"เพลง(?:ที่ชื่อ(?:ว่า)?|ชื่อ)?\s*([^\s,]+)",
    r"ใส่เพลง\s*([^\s,]+)",
    r"ใช้เพลง\s*([^\s,]+)",
    r"พร้อมเพลง\s*([^\s,]+)",
    r"เสียงเพลง\s*([^\s,]+)",
    r"ด้วยเพลง\s*([^\s,]+)",
]

# --- FAQ / casual chat detection ---

_FAQ_SIGNALS = [
    ("เก็บไฟล์", "faq_location"), ("ไฟล์อยู่", "faq_location"),
    ("อยู่ที่ไหน", "faq_location"), ("หาไฟล์", "faq_location"),
    ("เก็บไว้ที่", "faq_location"), ("โฟลเดอร์", "faq_location"),
    ("สถานะ", "faq_status"), ("พร้อมไหม", "faq_status"),
    ("ทำอะไรได้", "faq_status"), ("ช่วยอะไรได้", "faq_status"),
    ("เพลงอะไร", "faq_music"), ("มีเพลง", "faq_music"),
    ("เพลงที่มี", "faq_music"), ("ใช้เพลงอะไร", "faq_music"),
]

_GREETING_SIGNALS = [
    "สวัสดี", "หวัดดี", "hello", "hi", "hey",
    "เป็นยังไง", "ว่าไง", "โย่", "ดีจ้า", "ฮัลโหล",
]
# Exact-only greetings (short words that match inside others)
_GREETING_EXACT = {"ดี", "hi", "hey"}

_THANKS_SIGNALS = [
    "ขอบคุณ", "ขอบใจ", "thank", "thanks", "เยี่ยม", "สุดยอด",
    "ดีมาก", "โอเค", "เริ่ด", "ปัง", "เจ๋ง",
]


# ═══════════════════════════════════════════════════════════════════════
# Score-based intent detection
# ═══════════════════════════════════════════════════════════════════════

def _score(text: str, signals: list[tuple[str, int]]) -> int:
    """Sum up signal scores found in text."""
    total = 0
    for keyword, weight in signals:
        if keyword in text:
            total += weight
    return total


def _extract_style_tags(text: str) -> list[str]:
    """Extract style tags from Thai descriptions."""
    tags = []
    for tag_name, keywords in _STYLE_TAGS:
        if any(kw in text for kw in keywords):
            tags.append(tag_name)
    for tag_name, keywords in _NEGATIVE_STYLE:
        if any(kw in text for kw in keywords):
            tags.append(tag_name)
    return tags


def _extract_count(text: str) -> int:
    """Extract number from text like '6 รูป', 'สัก 10 ภาพ', 'สามรูป'."""
    # Thai word numbers → digits
    _THAI_WORD_NUMS = {
        "หนึ่ง": "1", "สอง": "2", "สาม": "3", "สี่": "4", "ห้า": "5",
        "หก": "6", "เจ็ด": "7", "แปด": "8", "เก้า": "9", "สิบ": "10",
        "สิบเอ็ด": "11", "สิบสอง": "12", "สิบสาม": "13", "สิบสี่": "14",
        "สิบห้า": "15", "ยี่สิบ": "20",
    }
    # Thai digits
    thai_digits = {"๐": "0", "๑": "1", "๒": "2", "๓": "3", "๔": "4",
                   "๕": "5", "๖": "6", "๗": "7", "๘": "8", "๙": "9"}
    normalized = text
    for th, ar in thai_digits.items():
        normalized = normalized.replace(th, ar)
    # Replace Thai word numbers with digits (longest first to match "สิบห้า" before "ห้า")
    for word, digit in sorted(_THAI_WORD_NUMS.items(), key=lambda x: len(x[0]), reverse=True):
        normalized = normalized.replace(word, digit)
    # Count must be tied to image units only (avoid "3คน" => 3 images)
    m = re.search(r"(?:สัก|จำนวน|ขอ|เอา)?\s*(\d{1,3})\s*(?:รูป|ภาพ|ชิ้น|อัน|pic|image|ใบ)",
                  normalized, re.IGNORECASE)
    if m:
        n = int(m.group(1))
        return max(1, min(n, 30))
    return 0  # 0 = use default


def _extract_music_hint(text: str) -> str:
    """Extract music name from command."""
    for pattern in _MUSIC_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            hint = m.group(1).strip()
            # Clean trailing particles
            for p in ("ด้วย", "นะ", "ครับ", "ค่ะ", "คับ", "จ้า", "จ้ะ", "หน่อย"):
                hint = hint.removesuffix(p)
            if hint:
                return hint
    return ""


def _extract_prompt(text: str) -> str:
    """Extract the descriptive prompt, stripping command/meta words."""
    cleaned = text.strip()

    # Remove common command prefixes and meta words
    noise = [
        # Commands
        "สร้างภาพ", "สร้างรูป", "วาดภาพ", "วาดรูป", "ทำภาพ", "ทำรูป",
        "generate", "make image", "create",
        # Video commands
        "แล้วทำคลิป", "แล้วทำวิดีโอ", "แล้วทำวีดีโอ", "แล้วสร้างคลิป",
        "แล้วสร้างวิดีโอ", "แล้วสร้างวีดีโอ", "ทำคลิป", "ทำวิดีโอ", "ทำวีดีโอ",
        "สร้างคลิป", "สร้างวิดีโอ", "สร้างวีดีโอ",
        "พร้อมทำคลิป", "พร้อมทำวิดีโอ", "พร้อมทำวีดีโอ",
        # Send
        "แล้วส่ง telegram", "แล้วส่งเทเลแกรม", "แล้วส่งมา", "แล้วส่งมาให้ดู",
        "ส่ง telegram", "ส่งเทเลแกรม", "ส่งมาให้ดู", "ส่งมาดู", "ส่งให้ดู",
        # Music
        "ใส่เพลง", "พร้อมเพลง", "พร้อมเสียงเพลง", "เสียงเพลง",
        # Casual
        "ให้หน่อย", "ให้ที", "ด้วย", "หน่อย", "สิ", "ซิ",
        "ขอ", "เอา", "อยากได้",
        # Connectors
        "แล้วก็", "แล้ว", "แล้วค่อย", "แล้วเอามา", "เอามา",
        # Filler
        "telegram", "Telegram", "เทเลแกรม",
        "AI", "ai",
    ]

    # Sort by length desc for longest match first
    for token in sorted(noise, key=len, reverse=True):
        cleaned = cleaned.replace(token, " ")

    # Remove music name patterns
    for pattern in _MUSIC_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)

    # Remove count patterns (digits and Thai word numbers + image units)
    cleaned = re.sub(r"\d{1,3}\s*(?:รูป|ภาพ|ชิ้น|อัน|pic|image|ใบ)", " ", cleaned)
    cleaned = re.sub(
        r"(?:สิบเอ็ด|สิบสอง|สิบสาม|สิบสี่|สิบห้า|ยี่สิบ|สิบ|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)\s*(?:รูป|ภาพ|ชิ้น|อัน|ใบ)",
        " ", cleaned)

    # NOTE: Style keywords are extracted as tags separately but KEPT in prompt
    # because they describe the subject (e.g. "สาวเซ็กซี่" = "sexy girl")
    # The translator will include them in the English prompt naturally.

    # Remove trailing particles
    for p in ("นะ", "ครับ", "ค่ะ", "คับ", "จ้า", "จ้ะ", "นะครับ", "นะคะ", "จ๊ะ"):
        cleaned = cleaned.replace(p, " ")

    # Context words
    for kw, _ in _CONTEXT_SIGNALS:
        cleaned = cleaned.replace(kw, " ")
    # Redo words
    for kw, _ in _REDO_SIGNALS:
        cleaned = cleaned.replace(kw, " ")

    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?")
    return cleaned


def _detect_faq(text: str) -> str:
    """Return FAQ type if detected, else empty string."""
    for kw, faq_type in _FAQ_SIGNALS:
        if kw in text:
            return faq_type
    return ""


def _is_greeting(text: str) -> bool:
    t = text.strip().lower()
    if len(t) >= 15:
        return False
    # Exact match for short ambiguous words
    if t in _GREETING_EXACT:
        return True
    return any(g in t for g in _GREETING_SIGNALS)


def _is_thanks(text: str) -> bool:
    t = text.strip().lower()
    return any(g in t for g in _THANKS_SIGNALS)


_UNSUPPORTED_SIGNALS = [
    "อัดเสียง", "record",
    "วาดรูปมือ", "สอนวาด",
]


def _is_unsupported(text: str) -> bool:
    t = text.strip().lower()
    return any(s in t for s in _UNSUPPORTED_SIGNALS)


# ═══════════════════════════════════════════════════════════════════════
# CommandPlanner v2
# ═══════════════════════════════════════════════════════════════════════

class CommandPlanner:
    """Parse Thai natural-language commands into structured intents and tasks.

    Understands spoken Thai, context references, style descriptions,
    and multi-step compound commands.
    """

    def __init__(self, context_memory: ContextMemory | None = None) -> None:
        self._memory = context_memory or ContextMemory()

    # ── Public API ────────────────────────────────────────────────────

    def parse(self, command: str, chat_id: int = 0) -> list[ParsedIntent]:
        """Parse a Thai command into structured intents."""
        text = command.strip()
        n = text.lower()

        # 1. Greeting / thanks — respond friendly
        if _is_greeting(n):
            return [ParsedIntent(intent="chat", extra={"type": "greeting"})]
        if _is_thanks(n):
            return [ParsedIntent(intent="chat", extra={"type": "thanks"})]

        # 2. FAQ detection
        faq = _detect_faq(n)
        if faq:
            return [ParsedIntent(intent="faq", extra={"faq_type": faq})]

        # 2.5 Unsupported features — tell user honestly
        if _is_unsupported(n):
            return [ParsedIntent(intent="clarify",
                extra={"question": "ตอนนี้ยังทำไม่ได้ครับ 🙏\n"
                       "ทำได้แค่:\n• สร้างรูป AI\n• ทำคลิปจากรูป\n• ส่งงานผ่าน Telegram"})]

        # 3. Score each intent dimension
        img_score = _score(n, _IMAGE_SIGNALS)
        vid_score = _score(n, _VIDEO_SIGNALS)
        send_score = _score(n, _SEND_SIGNALS)
        ctx_score = _score(n, _CONTEXT_SIGNALS)
        redo_score = _score(n, _REDO_SIGNALS)
        change_score = _score(n, _CHANGE_SIGNALS)

        # 3.5 Chat override — user is talking ABOUT actions, not commanding them
        chat_override_score = _score(n, _CHAT_OVERRIDE_SIGNALS)
        if chat_override_score >= 12:
            # Strong signal the user is chatting/complaining, not commanding
            return [ParsedIntent(intent="chat_llm", prompt=text,
                extra={"original": text, "override_reason": "negation/meta-discussion"})]

        # "เอารูป...มาทำคลิป" pattern: image word is the object, video is the action
        if re.search(r"เอา(?:รูป|ภาพ).{0,10}(?:มา)?(?:ทำ|ตัด|สร้าง)(?:คลิป|วิดีโอ|วีดีโอ)", n):
            vid_score += 15
            img_score = max(0, img_score - 10)

        # 4. Extract metadata
        style_tags = _extract_style_tags(n)
        count = _extract_count(text)
        prompt = _extract_prompt(text)
        music_hint = _extract_music_hint(text)
        has_context = ctx_score >= 8
        is_redo = redo_score >= 8
        is_change = change_score >= 8

        # 5. Build intents from scores
        intents: list[ParsedIntent] = []

        # --- Context-based redo: "เมื่อกี้ยังไม่สวย เอาใหม่" ---
        # But if also requesting send (ส่ง..อีกรอบ), it's a resend, not redo
        if is_redo and send_score >= 7 and has_context:
            intents.append(ParsedIntent(
                intent="send_telegram",
                source="context",
                use_context=True,
            ))
        elif is_redo:
            prev = self._memory.get(chat_id) if chat_id else None
            if prev or has_context:
                intents.append(ParsedIntent(
                    intent="create_image",
                    prompt=prompt if prompt else (prev.prompt if prev else ""),
                    count=count if count else (prev.count if prev else 0),
                    style_tags=style_tags,
                    use_context=True,
                ))
            else:
                intents.append(ParsedIntent(
                    intent="create_image",
                    prompt=prompt or "",
                    count=count,
                    style_tags=style_tags,
                ))

        # --- Change variant: "เอาแบบเดิมแต่เปลี่ยนเพลง" ---
        elif is_change and has_context:
            prev = self._memory.get(chat_id)
            if prev:
                # Keep images, just redo video with new audio
                if "เพลง" in n or "เสียง" in n:
                    intents.append(ParsedIntent(
                        intent="make_video",
                        source="context",
                        audio_hint=music_hint,
                        use_context=True,
                    ))
                else:
                    # Generic change — redo images with new style
                    intents.append(ParsedIntent(
                        intent="create_image",
                        prompt=prompt if prompt else prev.prompt,
                        count=count if count else prev.count,
                        style_tags=style_tags if style_tags else [],
                        use_context=True,
                    ))
            else:
                return [ParsedIntent(intent="clarify",
                    extra={"question": "ยังไม่มีงานก่อนหน้า ช่วยบอกหน่อยว่าอยากได้อะไร?"})]

        # --- "ส่งงานล่าสุดมาอีกที" — just send, no create ---
        elif send_score >= 7 and has_context and img_score < 5 and vid_score < 5:
            intents.append(ParsedIntent(
                intent="send_telegram",
                source="context",
                use_context=True,
            ))

        # --- Context-only with no clear action: "ทำต่อจากเมื่อกี้" ---
        elif has_context and img_score < 5 and vid_score < 5 and send_score < 5:
            prev = self._memory.get(chat_id) if chat_id else None
            if prev:
                # Resume: if they had images, continue to video; otherwise redo images
                if prev.has_images and not prev.has_video:
                    intents.append(ParsedIntent(
                        intent="make_video", source="context", use_context=True))
                elif prev.has_video:
                    intents.append(ParsedIntent(
                        intent="send_telegram", source="context", use_context=True))
                else:
                    intents.append(ParsedIntent(
                        intent="create_image", prompt=prev.prompt,
                        count=prev.count, use_context=True))
            else:
                intents.append(ParsedIntent(
                    intent="clarify",
                    extra={"question": "อยากให้ทำต่อยังไง? สร้างรูป / ทำคลิป / ส่งให้ดู?"}))
            # Also add send if requested
            if send_score >= 5:
                intents.append(ParsedIntent(intent="send_telegram"))

        # --- Standard image+video+send with scores ---
        else:
            # Image creation
            if img_score >= 5:
                intents.append(ParsedIntent(
                    intent="create_image",
                    prompt=prompt,
                    count=count,
                    style_tags=style_tags,
                ))
            # Implied image request: has subject/style but no explicit command
            elif not intents and style_tags and prompt and vid_score < 5 and send_score < 7:
                intents.append(ParsedIntent(
                    intent="create_image",
                    prompt=prompt,
                    count=count,
                    style_tags=style_tags,
                ))

            # Video creation
            if vid_score >= 5:
                source = "context" if has_context else "latest_images"
                intents.append(ParsedIntent(
                    intent="make_video",
                    source=source,
                    audio_hint=music_hint,
                    use_context=has_context,
                ))

            # Send
            if send_score >= 5:
                intents.append(ParsedIntent(intent="send_telegram"))

        # 6. Auto-add downstream steps for compound commands
        has_img = any(i.intent == "create_image" for i in intents)
        has_vid = any(i.intent == "make_video" for i in intents)
        has_send = any(i.intent == "send_telegram" for i in intents)

        if has_img and has_vid and not has_send:
            intents.append(ParsedIntent(intent="send_telegram"))

        # 7. No pipeline intents — forward to LLM as conversation
        #    โคล่าเป็นผู้จัดการ: สิ่งที่ไม่ใช่ pipeline ส่งให้ LLM ตอบ
        if not intents:
            return [ParsedIntent(intent="chat_llm", prompt=text,
                extra={"original": text})]

        return intents

    def plan(self, command: str, chat_id: int = 0) -> PlanResult:
        """Convert parsed intents into executable Task objects with acknowledgment."""
        parsed = self.parse(command, chat_id)
        tasks: list[Task] = []
        rich_intents: list[ParsedIntent] = []
        ack_parts: list[str] = []

        for it in parsed:
            # --- Chat responses ---
            if it.intent == "chat":
                if it.extra.get("type") == "greeting":
                    return PlanResult(acknowledgment="สวัสดีครับ! 🤖 บอกได้เลยว่าอยากได้อะไร")
                elif it.extra.get("type") == "thanks":
                    return PlanResult(acknowledgment="ยินดีครับ! มีอะไรสั่งได้อีกนะ 😊")

            # --- FAQ ---
            elif it.intent == "faq":
                return PlanResult(acknowledgment="",
                    tasks=[],
                    clarification=f"__faq__{it.extra.get('faq_type', '')}")

            # --- Clarification needed ---
            elif it.intent == "clarify":
                return PlanResult(clarification=it.extra.get("question", ""))

            # --- Create images ---
            elif it.intent == "create_image":
                count = it.count if it.count > 0 else 6
                payload = {"prompt": it.prompt or "beautiful cinematic portrait", "count": count}
                if it.style_tags:
                    payload["style_tags"] = it.style_tags
                tasks.append(Task(TaskType.CREATE_IMAGE, payload))
                rich_intents.append(it)
                if it.count > 0:
                    ack_parts.append(f"สร้างรูป {count} รูป")
                else:
                    ack_parts.append("สร้างรูป")

            # --- Make video ---
            elif it.intent == "make_video":
                payload_v: dict = {"source": it.source or "latest_images", "duration_per_image": 3}
                if it.audio_hint:
                    payload_v["audio_hint"] = it.audio_hint
                tasks.append(Task(TaskType.MAKE_VIDEO, payload_v))
                rich_intents.append(it)
                ack_parts.append("ทำคลิป")

            # --- Send telegram ---
            elif it.intent == "send_telegram":
                tasks.append(Task(TaskType.SEND_TELEGRAM, {}))
                rich_intents.append(it)
                ack_parts.append("ส่งให้ดู")

            # --- Chat with LLM (non-pipeline conversation) ---
            elif it.intent == "chat_llm":
                rich_intents.append(it)
                ack_parts.append("💬")

        acknowledgment = ""
        if ack_parts:
            acknowledgment = "🚀 เข้าใจแล้ว! " + " → ".join(ack_parts)

        return PlanResult(tasks=tasks, intents=rich_intents, acknowledgment=acknowledgment)

    # ── Backward compat: plan() that returns list[Task] ───────────────

    def plan_tasks(self, command: str, chat_id: int = 0) -> list[Task]:
        """Legacy interface: return just the task list."""
        return self.plan(command, chat_id).tasks
