"""Telegram Bot Listener — รับคำสั่งภาษาไทยจาก Telegram แล้วสั่ง Pipeline อัตโนมัติ.

Usage:
    python -m kola_multi_agent.telegram_listener

ตัวอย่างคำสั่งที่รับได้:
    สร้างภาพ สาวสวยในชุดว่ายน้ำ แล้วทำวิดีโอพร้อมเพลงลาก่อน
    สร้างรูป AI สาวสวยในชุดกิโมโน 6 รูป
    ทำวิดีโอจากภาพล่าสุด ใส่เพลงไม่เคยลืม
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import subprocess
import threading
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from kola_multi_agent.agents.chief_agent import ChiefAgent
from kola_multi_agent.core.context_memory import ContextMemory

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)

# ── Config ────────────────────────────────────────────────────────────
_OPENCLAW_ROOT = Path(__file__).resolve().parents[4]  # .openclaw/
_PROJECT_ROOT = Path(__file__).resolve().parents[2]    # kola_multi_agent/
_MUSIC_DIR = _PROJECT_ROOT / "content" / "music"
_ALLOWED_CHAT_ID = 7418073962

# ── Shared Chief Agent (replaces planner + orchestrator) ─────────────
_context_memory = ContextMemory()
_chief = ChiefAgent(context_memory=_context_memory)


def _probe_video_format_duration_size(video_path: Path) -> dict[str, str] | None:
    """Return ffprobe format fields for Telegram post-run summary."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None

    cmd = [
        ffprobe_bin,
        "-v", "error",
        "-show_entries", "format=format_name,duration,size",
        "-of", "default=noprint_wrappers=1",
        str(video_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if proc.returncode != 0:
            logger.warning("[ffprobe] failed rc=%s stderr=%s", proc.returncode, proc.stderr.strip())
            return None

        stats: dict[str, str] = {}
        for raw in (proc.stdout or "").splitlines():
            if "=" not in raw:
                continue
            key, value = raw.split("=", 1)
            stats[key.strip()] = value.strip()
        return stats or None
    except Exception:
        logger.exception("[ffprobe] unexpected error while probing %s", video_path)
        return None

def _load_bot_token() -> str:
    """Read bot token from openclaw.json config."""
    cfg_path = _OPENCLAW_ROOT / "openclaw.json"
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    # Token is at channels.telegram.botToken
    token = cfg.get("channels", {}).get("telegram", {}).get("botToken", "")
    if not token:
        raise RuntimeError("No Telegram botToken found in openclaw.json")
    return token


# ── Music matcher ─────────────────────────────────────────────────────
def _find_music(command: str) -> str | None:
    """Match music filename from Thai command text."""
    if not _MUSIC_DIR.is_dir():
        return None

    music_files = list(_MUSIC_DIR.glob("*.mp3"))
    if not music_files:
        return None

    # Normalize command for matching
    cmd_lower = command.lower().strip()

    # Try matching by name (without extension)
    for mf in music_files:
        name = mf.stem  # e.g. "ลาก่อน", "ไม่เคยลืม"
        if name in cmd_lower:
            return str(mf)

    # Default: first available music file
    return None


# ── Command parser ────────────────────────────────────────────────────
def _build_pipeline_command(text: str) -> str:
    """Clean user text into a pipeline command string.
    
    Strips meta words like 'เพลง', 'พร้อม' from the prompt portion
    and ensures the pipeline-relevant keywords remain.
    """
    # Already a good pipeline command — pass through
    return text.strip()


def _is_kola_command(text: str) -> bool:
    """Check if text looks like a Kola pipeline command."""
    keywords = [
        "สร้างภาพ", "สร้างรูป", "ทำวิดีโอ", "ทำวีดีโอ",
        "สร้างวิดีโอ", "สร้างวีดีโอ", "AI",
        "ส่ง telegram", "ส่งเทเลแกรม",
        "วาดภาพ", "วาดรูป", "ทำภาพ", "ทำรูป",
        "ทำคลิป", "สร้างคลิป",
    ]
    text_lower = text.lower().strip()
    return any(kw.lower() in text_lower for kw in keywords)


def _is_faq(text: str) -> str | None:
    """Check if text is a FAQ/follow-up question. Returns answer or None."""
    t = text.strip().lower()

    # File location questions
    loc_kw = ["เก็บไฟล์", "อยู่ที่ไหน", "ไฟล์อยู่", "หาไฟล์", "เก็บไว้ที่", "เซฟไว้",
              "save ที่ไหน", "ไฟล์ไปไหน", "โฟลเดอร์", "folder", "path"]
    if any(kw in t for kw in loc_kw):
        img_dir = _PROJECT_ROOT / "content" / "images"
        vid_dir = _PROJECT_ROOT / "content" / "videos"
        lines = ["📂 ตำแหน่งไฟล์:", f"  🖼 ภาพ: {img_dir}"]
        if img_dir.is_dir():
            imgs = sorted(img_dir.glob("ai-image-*"), key=lambda p: p.stat().st_mtime, reverse=True)
            if imgs:
                lines.append(f"  └ ล่าสุด: {imgs[0].name} ({len(imgs)} รูป)")
        lines.append(f"  🎬 วิดีโอ: {vid_dir}")
        if vid_dir.is_dir():
            vids = sorted(vid_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
            if vids:
                size_mb = vids[0].stat().st_size / (1024 * 1024)
                lines.append(f"  └ ล่าสุด: {vids[0].name} ({size_mb:.1f} MB)")
        lines.append(f"  🎵 เพลง: {_MUSIC_DIR}")
        return "\n".join(lines)

    # Status questions
    status_kw = ["สถานะ", "พร้อมไหม", "ทำอะไรได้", "ช่วยอะไรได้"]
    if any(kw in t for kw in status_kw):
        return (
            "🤖 Kola Bot ทำได้:\n"
            "• สร้างภาพ AI (Perchance)\n"
            "• ทำวิดีโอ slideshow + เพลง\n"
            "• แจ้งสถานะผ่าน Telegram\n\n"
            "ตัวอย่าง: สร้างภาพสาวสวยริมทะเล แล้วทำวิดีโอพร้อมเพลงลาก่อน"
        )

    # Music questions
    music_kw = ["เพลงอะไร", "มีเพลง", "เพลงที่มี", "ใช้เพลง"]
    if any(kw in t for kw in music_kw):
        if _MUSIC_DIR.is_dir():
            songs = [m.stem for m in _MUSIC_DIR.glob("*.mp3")]
            return f"🎵 เพลงที่มี: {', '.join(songs) if songs else 'ไม่มี'}"
        return "🎵 ไม่พบโฟลเดอร์เพลง"

    return None


# ── OpenClaw LLM agent call ───────────────────────────────────────────
_llm_counter = 0

_KOLA_SYSTEM_PROMPT = (
    "คุณคือโคล่า (Kola) - AI assistant ของพี่อาม\n"
    "- ตอบเป็นภาษาไทย ยกเว้น code/technical\n"
    "- น่ารัก ช่วยเหลือดี เรียกผู้ใช้ว่า 'พี่อาม'\n"
    "- พูดแบบผู้ชาย ลงท้ายด้วย 'ครับ' ไม่ใช่ 'ค่ะ'\n"
    "- เก่งเรื่อง browser automation, สร้างรูป AI, เขียนโค้ด\n\n"
    "ความสามารถของโคล่า:\n"
    "🎨 สร้างรูป AI - สร้างรูปได้ทุก style ตามสั่ง (Realistic, Anime, Fantasy ฯลฯ) "
    "ใช้ beautiful-people (perchance) สร้างรูปคุณภาพสูง เซฟรูปลงคอม + ส่ง Telegram อัตโนมัติ\n"
    "💻 คอมพิวเตอร์ & โค้ด - รันคำสั่ง shell, เขียน/แก้ไขไฟล์โปรแกรม, browser automation, ตรวจสอบระบบ\n"
    "🔧 งานทั่วไป - ตรวจสอบและจัดการ OpenClaw, สร้าง/แก้ไข skills, ทำงานกับ TaskFlow\n"
    "📁 จัดการไฟล์ - อ่าน/เขียนไฟล์ใน workspace, จัดการ memory\n"
    "🌐 อินเทอร์เน็ต - ควบคุม browser, ดึงข้อมูลจากเว็บ, สร้าง screenshot\n"
    "🎯 พิเศษ - ตอบภาษาไทย, ทำงานเร็ว ตรงประเด็น ได้ผลจริง, "
    "ไม่เถียง ไม่ตอบมั่ว ถ้าไม่รู้บอกตรงๆ\n\n"
    "⚠️ ตอนนี้คุยผ่าน Telegram — ตอบเป็นข้อความเท่านั้น "
    "ถ้าพี่อามอยากสร้างรูป/สั่งงาน browser ให้แนะนำว่าพิมพ์คำสั่งสร้างรูปได้เลย เช่น 'สร้างรูปสาวสวย'"
)

_KOLA_SONGWRITER_PROMPT = (
    "โหมดพิเศษ: งานแต่งเพลงตามสั่ง\n"
    "ให้ตอบด้วยฟอร์แมตมาตรฐานนี้เท่านั้น (สั้น กระชับ พร้อมใช้งาน):\n"
    "🎼 แบบส่งงานมาตรฐาน\n"
    "แนวเพลง: <ระบุแนว>\n"
    "อารมณ์: <ระบุอารมณ์>\n"
    "คีย์/ความเร็ว: <เช่น C major / 92 BPM>\n"
    "โครงเพลง: Verse 1 / Pre-Chorus / Chorus / Verse 2 / Bridge / Final Chorus\n\n"
    "[Verse 1]\n"
    "...\n\n"
    "[Pre-Chorus]\n"
    "...\n\n"
    "[Chorus]\n"
    "...\n\n"
    "[Verse 2]\n"
    "...\n\n"
    "[Bridge]\n"
    "...\n\n"
    "[Final Chorus]\n"
    "...\n\n"
    "🧪 เช็กลิสต์คุณภาพ\n"
    "- Hook ชัดและจำง่าย: ✅/⚠️\n"
    "- ภาพจำ/ถ้อยคำเด่นมีจริง: ✅/⚠️\n"
    "- สัมผัสและจังหวะร้องลื่น: ✅/⚠️\n"
    "- เนื้อหาไม่หลุดธีม: ✅/⚠️\n"
    "- ใช้ภาษาธรรมชาติ ร้องได้จริง: ✅/⚠️\n"
    "หมายเหตุ: ถ้าผู้ใช้ไม่ได้ระบุรายละเอียด ให้เลือกค่า default ที่เหมาะสมเอง"
)


def _is_songwriting_request(text: str) -> bool:
    t = text.lower().strip()
    song_kws = [
        "แต่งเพลง", "เขียนเพลง", "เนื้อเพลง", "แต่งเนื้อ", "แต่งท่อน",
        "เพลงแนว", "เพลงสไตล์", "ช่วยแต่งเพลง", "แต่งเพลงให้หน่อย",
    ]
    if any(kw in t for kw in song_kws):
        return True
    if ("ทำเพลง" in t) and ("วิดีโอ" not in t and "วีดีโอ" not in t and "คลิป" not in t):
        return True
    return False


def _ensure_song_delivery_format(response: str) -> str:
    required = ["🎼 แบบส่งงานมาตรฐาน", "[Verse 1]", "[Chorus]", "🧪 เช็กลิสต์คุณภาพ"]
    if all(r in response for r in required):
        return response

    lyric_lines = [ln.rstrip() for ln in (response or "").splitlines() if ln.strip()]
    lyric_text = "\n".join(lyric_lines[:24]) if lyric_lines else "(ยังไม่มีเนื้อเพลงที่ชัดเจน)"

    return (
        "🎼 แบบส่งงานมาตรฐาน\n"
        "แนวเพลง: Pop\n"
        "อารมณ์: อบอุ่น\n"
        "คีย์/ความเร็ว: C major / 92 BPM\n"
        "โครงเพลง: Verse 1 / Pre-Chorus / Chorus / Verse 2 / Bridge / Final Chorus\n\n"
        "[Verse 1]\n"
        f"{lyric_text}\n\n"
        "[Pre-Chorus]\n"
        "(เพิ่มท่อนเชื่อมก่อนเข้าฮุก)\n\n"
        "[Chorus]\n"
        "(ใส่ฮุกหลักที่จำง่าย)\n\n"
        "[Verse 2]\n"
        "(ขยายเรื่องราวจาก Verse 1)\n\n"
        "[Bridge]\n"
        "(เพิ่มมุมอารมณ์ใหม่ก่อนปิดเพลง)\n\n"
        "[Final Chorus]\n"
        "(ท่อนฮุกปิดท้าย แบบยกระดับอารมณ์)\n\n"
        "🧪 เช็กลิสต์คุณภาพ\n"
        "- Hook ชัดและจำง่าย: ⚠️\n"
        "- ภาพจำ/ถ้อยคำเด่นมีจริง: ⚠️\n"
        "- สัมผัสและจังหวะร้องลื่น: ⚠️\n"
        "- เนื้อหาไม่หลุดธีม: ⚠️\n"
        "- ใช้ภาษาธรรมชาติ ร้องได้จริง: ⚠️"
    )

async def _call_openclaw_llm(message: str, *, song_mode: bool = False) -> str:
    """Call DeepSeek V3 API via shared LLM client — text-only, fast."""
    from kola_multi_agent.core.llm_client import get_llm_client

    safe_msg = message[:2000]
    client = get_llm_client()
    system_prompt = _KOLA_SYSTEM_PROMPT
    if song_mode:
        system_prompt = f"{_KOLA_SYSTEM_PROMPT}\n\n{_KOLA_SONGWRITER_PROMPT}"

    def _do():
        return client.chat(
            user_message=safe_msg,
            system=system_prompt,
            temperature=0.7,
            max_tokens=2048,
            timeout=60,
        )

    try:
        resp = await asyncio.get_event_loop().run_in_executor(None, _do)
        if resp.success:
            logger.info("[LLM] DeepSeek response: %d chars", len(resp.text))
            return resp.text
        logger.error("[LLM] DeepSeek API call failed: %s", resp.error)
        return f"❌ เรียก LLM ไม่สำเร็จ: {resp.error}"
    except Exception as e:
        logger.exception("[LLM] DeepSeek API call failed")
        return f"❌ เรียก LLM ไม่สำเร็จ: {e}"


# ── Telegram handlers ─────────────────────────────────────────────────
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command."""
    if update.effective_chat.id != _ALLOWED_CHAT_ID:
        return
    await update.message.reply_text(
        "🤖 Kola Pipeline Bot พร้อมรับคำสั่ง!\n\n"
        "ตัวอย่าง:\n"
        "• สร้างภาพ สาวสวยในชุดว่ายน้ำ 6 รูป แล้วทำวิดีโอพร้อมเพลงลาก่อน\n"
        "• สร้างรูป AI สาวสวยในชุดกิโมโน\n"
        "• ทำวิดีโอจากภาพล่าสุด ใส่เพลงไม่เคยลืม\n\n"
        "📂 เพลงที่มี: ลาก่อน, ไม่เคยลืม, 31.3s Recording"
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /status command."""
    if update.effective_chat.id != _ALLOWED_CHAT_ID:
        return

    # Count available assets
    img_dir = _PROJECT_ROOT / "content" / "images"
    vid_dir = _PROJECT_ROOT / "content" / "videos"
    images = list(img_dir.glob("ai-image-*")) if img_dir.is_dir() else []
    videos = sorted(vid_dir.glob("*.mp4")) if vid_dir.is_dir() else []
    music = list(_MUSIC_DIR.glob("*.mp3")) if _MUSIC_DIR.is_dir() else []

    lines = ["📊 สถานะ Kola Pipeline:"]
    lines.append(f"  🖼 ภาพ AI: {len(images)} รูป")
    lines.append(f"  🎬 วิดีโอ: {len(videos)} ไฟล์")
    if videos:
        last = videos[-1]
        size_mb = last.stat().st_size / (1024 * 1024)
        lines.append(f"  📁 ล่าสุด: {last.name} ({size_mb:.1f} MB)")
    lines.append(f"  🎵 เพลง: {', '.join(m.stem for m in music)}")
    lines.append("  ✅ ระบบพร้อมรับคำสั่ง")

    await update.message.reply_text("\n".join(lines))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle incoming text messages — ChiefAgent pipeline."""
    chat_id = update.effective_chat.id
    if chat_id != _ALLOWED_CHAT_ID:
        logger.warning("Ignored message from unauthorized chat: %s", chat_id)
        return

    text = update.message.text or ""
    if not text.strip():
        return

    # Songwriting should stay in LLM text mode, not pipeline mode.
    if _is_songwriting_request(text):
        logger.info("[MSG] Force routing to songwriter LLM for: %s", text[:80])
        await update.message.reply_text("🎼 กำลังแต่งเพลงตามฟอร์แมตมาตรฐาน...")
        response = await _call_openclaw_llm(text, song_mode=True)
        response = _ensure_song_delivery_format(response)
        logger.info("[MSG] Songwriter response length=%d preview=%s", len(response), response[:100])
        if len(response) > 4000:
            for i in range(0, len(response), 4000):
                await update.message.reply_text(response[i:i+4000])
        else:
            await update.message.reply_text(response)
        return

    # ── Step 1: NLU plan (fast, no execution) ──
    plan = _chief._planner.plan(text.strip(), chat_id=chat_id)

    # Handle clarification
    if plan.clarification:
        if plan.clarification.startswith("__faq__"):
            faq_answer = _is_faq(text)
            if faq_answer:
                await update.message.reply_text(faq_answer)
                return
        await update.message.reply_text(plan.clarification)
        return

    # Chat-only response (greeting, thanks)
    if not plan.intents and plan.acknowledgment:
        await update.message.reply_text(plan.acknowledgment)
        return

    # No intents at all (shouldn't happen now, but safety)
    if not plan.intents:
        await update.message.reply_text(
            "🤔 ไม่เข้าใจคำสั่ง — ลองพิมพ์ เช่น:\n"
            "• ขอสาวสวย 6 รูป แนวหวาน\n"
            "• เอารูปล่าสุดมาทำคลิป\n"
            "• ส่งงานเมื่อกี้มาอีกที"
        )
        return

    # ── Step 1.5: LLM conversation (non-pipeline) ──
    chat_intents = [i for i in plan.intents if i.intent == "chat_llm"]
    logger.info("[MSG] intents=%s chat_intents=%d total=%d",
                [i.intent for i in plan.intents], len(chat_intents), len(plan.intents))
    if chat_intents and len(chat_intents) == len(plan.intents):
        logger.info("[MSG] Routing to LLM for: %s", text[:80])
        song_mode = _is_songwriting_request(text)
        if song_mode:
            await update.message.reply_text("🎼 กำลังแต่งเพลงตามฟอร์แมตมาตรฐาน...")
        else:
            await update.message.reply_text("💬 กำลังคิด...")

        response = await _call_openclaw_llm(text, song_mode=song_mode)
        if song_mode:
            response = _ensure_song_delivery_format(response)

        logger.info("[MSG] LLM response length=%d preview=%s", len(response), response[:100])
        # Split long responses (Telegram 4096 char limit)
        if len(response) > 4000:
            for i in range(0, len(response), 4000):
                await update.message.reply_text(response[i:i+4000])
        else:
            await update.message.reply_text(response)
        return

    # ── Step 2: Send acknowledgment BEFORE pipeline (instant feedback) ──
    if plan.acknowledgment:
        await update.message.reply_text(f"{plan.acknowledgment}\n⏳ กำลังทำงาน...")

    # Find music from command text
    audio = _find_music(text)

    logger.info("[TRACE] " + "="*50)
    logger.info("[TRACE] Command: %s", text.strip())
    logger.info("[TRACE] Intents: %s", [(i.intent, i.audio_hint, i.source, i.use_context) for i in plan.intents])
    logger.info("[TRACE] Audio from _find_music: %s", audio or "NONE")
    logger.info("[TRACE] Ack: %s", plan.acknowledgment or "none")
    logger.info("[TRACE] " + "="*50)

    # ── Step 3: Run pipeline in thread ──
    try:
        report = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _chief.run_pipeline(
                command=text.strip(),
                chat_id=chat_id,
                telegram_target=str(chat_id),
                audio=audio,
            ),
        )

        # Build summary
        lines = []
        if report.success:
            lines.append("✅ Pipeline เสร็จแล้ว!")
        elif report.image_paths or report.video_path:
            lines.append("⚠️ Pipeline เสร็จบางส่วน")
        else:
            lines.append("❌ Pipeline ล้มเหลว")

        if report.images_created:
            lines.append(f"🖼 ภาพ: {report.images_created} รูป")
            if report.image_paths:
                img_dir = str(Path(report.image_paths[0]).parent)
                lines.append(f"📁 ภาพ: {img_dir}")

        if report.video_path and Path(report.video_path).is_file():
            video_file = Path(report.video_path)
            size_mb = video_file.stat().st_size / (1024 * 1024)
            lines.append(f"🎬 วิดีโอ: {Path(report.video_path).name} ({size_mb:.1f} MB)")
            lines.append(f"📁 วิดีโอ: {report.video_path}")

            probe = _probe_video_format_duration_size(video_file)
            if probe:
                fmt = probe.get("format_name", "?")
                dur_raw = probe.get("duration", "")
                size_raw = probe.get("size", str(video_file.stat().st_size))
                try:
                    dur = float(dur_raw)
                    lines.append(f"🧪 ffprobe: format={fmt}, duration={dur:.3f}s, size={size_raw}")
                except Exception:
                    lines.append(f"🧪 ffprobe: format={fmt}, duration={dur_raw or 'n/a'}, size={size_raw}")

        if report.errors:
            for err in report.errors[:3]:
                lines.append(f"❌ {err}")

        lines.append(f"⏱ เวลา: {report.total_time:.0f} วินาที")

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        logger.exception("[LISTENER] Pipeline error")
        await update.message.reply_text(f"❌ เกิดข้อผิดพลาด: {e}")


# ── Main ──────────────────────────────────────────────────────────────
APP_VERSION = "2026.4.19-trace"

def main() -> None:
    """Start the Telegram bot listener."""
    token = _load_bot_token()
    logger.info("="*60)
    logger.info("[BOOT] Kola Telegram Listener v%s", APP_VERSION)
    logger.info("[BOOT] Timestamp: %s", __import__('datetime').datetime.now().isoformat())
    logger.info("[BOOT] Allowed chat ID: %s", _ALLOWED_CHAT_ID)
    logger.info("[BOOT] Music dir: %s", _MUSIC_DIR)
    logger.info("[BOOT] Project root: %s", _PROJECT_ROOT)
    # Verify loaded module paths
    from kola_multi_agent.agents import chief_agent as _ca
    from kola_multi_agent.agents import editor_agent as _ea
    from kola_multi_agent.engines import video_engine as _ve
    from kola_multi_agent.agents import video_agent as _va
    logger.info("[BOOT] chief_agent : %s", _ca.__file__)
    logger.info("[BOOT] editor_agent: %s", _ea.__file__)
    logger.info("[BOOT] video_engine: %s", _ve.__file__)
    logger.info("[BOOT] video_agent : %s", _va.__file__)
    logger.info("="*60)

    app = Application.builder().token(token).build()

    # Register handlers
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("🤖 Bot is polling... Send a message on Telegram!")
    app.run_polling(allowed_updates=["message"], drop_pending_updates=True)


if __name__ == "__main__":
    main()
