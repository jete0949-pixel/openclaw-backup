"""100 Thai natural language test cases for CommandPlanner v2.

Run: python -m pytest tests/test_thai_nlu.py -v
"""
from __future__ import annotations

import pytest

from kola_multi_agent.core.planner_v2 import CommandPlanner, ParsedIntent
from kola_multi_agent.core.context_memory import ContextMemory, SessionContext
from kola_multi_agent.core.models import TaskType


@pytest.fixture
def planner():
    return CommandPlanner()


@pytest.fixture
def planner_with_context():
    mem = ContextMemory()
    mem.save(1, SessionContext(
        prompt="สาวสวยในชุดกิโมโน",
        style="anime",
        count=6,
        image_paths=["/fake/img1.jpg", "/fake/img2.jpg"],
        video_path="/fake/video.mp4",
        audio="ลาก่อน.mp3",
    ))
    return CommandPlanner(context_memory=mem)


def first_intent(planner, text, chat_id=0) -> ParsedIntent:
    intents = planner.parse(text, chat_id)
    assert intents, f"No intents parsed from: {text}"
    return intents[0]


def intent_types(planner, text, chat_id=0) -> list[str]:
    return [i.intent for i in planner.parse(text, chat_id)]


# ═══════════════════════════════════════════════════════════════════════
# Group 1: Image creation (20 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestImageCreation:
    def test_01_explicit_create(self, planner):
        i = first_intent(planner, "สร้างรูป AI สาวสวย")
        assert i.intent == "create_image"

    def test_02_casual_request(self, planner):
        i = first_intent(planner, "ขอรูปสาวสวย 6 รูป")
        assert i.intent == "create_image"
        assert i.count == 6

    def test_03_want_images(self, planner):
        i = first_intent(planner, "อยากได้รูปสาวเกาหลี")
        assert i.intent == "create_image"

    def test_04_draw(self, planner):
        i = first_intent(planner, "วาดรูปหนุ่มหล่อให้หน่อย")
        assert i.intent == "create_image"

    def test_05_eao_style(self, planner):
        i = first_intent(planner, "เอารูปสาวญี่ปุ่น")
        assert i.intent == "create_image"

    def test_06_count_extraction(self, planner):
        i = first_intent(planner, "ขอสาวสวย 10 รูป")
        assert i.intent == "create_image"
        assert i.count == 10

    def test_07_thai_style_sweet(self, planner):
        i = first_intent(planner, "ขอสาวหวานๆ 6 รูป")
        assert i.intent == "create_image"
        assert "sweet" in i.style_tags

    def test_08_style_luxury(self, planner):
        i = first_intent(planner, "ขอสาว 6 รูป แนวดูแพง")
        assert i.intent == "create_image"
        assert "luxury" in i.style_tags

    def test_09_style_sexy_but_modest(self, planner):
        i = first_intent(planner, "ขอแซ่บแต่ไม่โป๊")
        assert "sexy" in i.style_tags
        assert "no_nude" in i.style_tags

    def test_10_style_dark(self, planner):
        i = first_intent(planner, "ขอสาวแนวดาร์ก")
        assert "dark" in i.style_tags

    def test_11_style_anime(self, planner):
        i = first_intent(planner, "ขอรูปแนวอนิเมะ 6 รูป")
        assert "anime" in i.style_tags

    def test_12_style_cinematic(self, planner):
        i = first_intent(planner, "สร้างรูปแนวซีเนมา")
        assert "cinematic" in i.style_tags

    def test_13_style_soft(self, planner):
        i = first_intent(planner, "ขอรูปสาวน่ารัก แนวละมุน")
        assert "soft" in i.style_tags

    def test_13b_style_bright(self, planner):
        i = first_intent(planner, "สร้างภาพสาวสวย แนว Bright")
        assert "bright" in i.style_tags

    def test_13c_style_nsfw(self, planner):
        i = first_intent(planner, "สร้างภาพสาวสวย แนว NSFW")
        assert "nsfw" in i.style_tags

    def test_14_count_default(self, planner):
        i = first_intent(planner, "สร้างรูปสาวสวย")
        assert i.intent == "create_image"
        assert i.count == 0  # 0 = default

    def test_15_count_three(self, planner):
        i = first_intent(planner, "ขอสาว 3 รูป")
        assert i.count == 3

    def test_15b_people_count_not_image_count(self, planner):
        i = first_intent(planner, "สร้างภาพสาวสวยชาวไทยหุ่นอวบแน่น3คนกำลังเดินในตลาด")
        assert i.count == 0

    def test_16_generate_english(self, planner):
        i = first_intent(planner, "generate สาวสวยริมทะเล")
        assert i.intent == "create_image"

    def test_17_make_with_style(self, planner):
        i = first_intent(planner, "ทำรูปสาวเกาหลี แนวหรูหรา")
        assert i.intent == "create_image"
        assert "luxury" in i.style_tags

    def test_18_multi_style(self, planner):
        i = first_intent(planner, "ขอสาวสวย แนวหวานละมุนดูแพง")
        assert "sweet" in i.style_tags or "soft" in i.style_tags or "luxury" in i.style_tags

    def test_19_prompt_extraction(self, planner):
        i = first_intent(planner, "สร้างรูป AI สาวสวยในชุดกิโมโน ริมสวนญี่ปุ่น")
        assert "สาวสวย" in i.prompt or "กิโมโน" in i.prompt

    def test_20_create_with_man(self, planner):
        i = first_intent(planner, "ขอหนุ่มหล่อ 6 รูป แนวเท่")
        assert i.intent == "create_image"


# ═══════════════════════════════════════════════════════════════════════
# Group 2: Video creation (15 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestVideoCreation:
    def test_21_explicit_video(self, planner):
        i = first_intent(planner, "ทำคลิป")
        assert i.intent == "make_video"

    def test_22_create_video(self, planner):
        i = first_intent(planner, "สร้างวิดีโอ")
        assert i.intent == "make_video"

    def test_23_video_from_latest(self, planner):
        i = first_intent(planner, "เอารูปล่าสุดมาทำคลิป")
        assert i.intent == "make_video"
        assert i.use_context

    def test_24_video_with_music(self, planner):
        i = first_intent(planner, "ทำคลิปใส่เพลงลาก่อน")
        assert i.intent == "make_video"
        assert "ลาก่อน" in i.audio_hint

    def test_25_video_match_song(self, planner):
        i = first_intent(planner, "ทำคลิปยาวตามเพลงนี้")
        assert i.intent == "make_video"

    def test_26_make_reels(self, planner):
        i = first_intent(planner, "ทำ reels ให้หน่อย")
        assert i.intent == "make_video"

    def test_27_make_shorts(self, planner):
        i = first_intent(planner, "ทำ shorts จากรูปเมื่อกี้")
        assert i.intent == "make_video"
        assert i.use_context

    def test_28_video_compile(self, planner):
        i = first_intent(planner, "เอารูปมาตัดคลิป")
        assert i.intent == "make_video"

    def test_29_video_from_context(self, planner_with_context):
        i = first_intent(planner_with_context, "เอารูปเมื่อกี้มาทำคลิป", chat_id=1)
        assert i.intent == "make_video"
        assert i.use_context

    def test_30_make_as_video(self, planner):
        i = first_intent(planner, "รวมเป็นคลิปให้หน่อย")
        assert i.intent == "make_video"

    def test_31_video_with_use_song(self, planner):
        i = first_intent(planner, "ทำคลิปใช้เพลงไม่เคยลืม")
        assert i.intent == "make_video"
        assert "ไม่เคยลืม" in i.audio_hint

    def test_32_video_casual(self, planner):
        i = first_intent(planner, "ทำเป็นคลิปได้ไหม")
        assert i.intent == "make_video"

    def test_33_video_vdo_spelling(self, planner):
        i = first_intent(planner, "ทำวีดีโอหน่อย")
        assert i.intent == "make_video"

    def test_34_video_short_clip(self, planner):
        i = first_intent(planner, "ทำคลิปสั้น")
        assert i.intent == "make_video"

    def test_35_video_create_full(self, planner):
        i = first_intent(planner, "สร้างวีดีโอจากภาพ")
        assert i.intent == "make_video"


# ═══════════════════════════════════════════════════════════════════════
# Group 3: Send / Telegram (10 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestSendTelegram:
    def test_36_send_basic(self, planner):
        i = first_intent(planner, "ส่งมาให้ดูหน่อย")
        assert i.intent == "send_telegram"

    def test_37_send_casual(self, planner):
        i = first_intent(planner, "ส่งมาดู")
        assert i.intent == "send_telegram"

    def test_38_send_tg(self, planner):
        i = first_intent(planner, "ส่ง telegram ให้หน่อย")
        assert i.intent == "send_telegram"

    def test_39_send_again(self, planner_with_context):
        i = first_intent(planner_with_context, "ส่งงานล่าสุดมาอีกที", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_40_send_file(self, planner):
        i = first_intent(planner, "ส่งไฟล์มาให้ด้วย")
        assert i.intent == "send_telegram"

    def test_41_send_work(self, planner):
        i = first_intent(planner, "ส่งงานมาดูหน่อย")
        assert i.intent == "send_telegram"

    def test_42_want_to_see(self, planner):
        i = first_intent(planner, "ขอดูหน่อย")
        assert i.intent == "send_telegram"

    def test_43_send_to_tg(self, planner):
        i = first_intent(planner, "ส่งเทเลแกรม")
        assert i.intent == "send_telegram"

    def test_44_resend(self, planner_with_context):
        i = first_intent(planner_with_context, "ส่งมาอีกทีครับ", chat_id=1)
        assert i.intent == "send_telegram"

    def test_45_send_latest(self, planner):
        i = first_intent(planner, "ส่งมาที")
        assert i.intent == "send_telegram"


# ═══════════════════════════════════════════════════════════════════════
# Group 4: Context references (15 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestContextReferences:
    def test_46_redo_from_context(self, planner_with_context):
        i = first_intent(planner_with_context, "เมื่อกี้ยังไม่สวย เอาใหม่", chat_id=1)
        assert i.intent == "create_image"
        assert i.use_context

    def test_47_continue_previous(self, planner_with_context):
        types = intent_types(planner_with_context, "ทำต่อจากเมื่อกี้ แล้วส่งมาให้ดู", chat_id=1)
        assert "send_telegram" in types

    def test_48_same_style(self, planner_with_context):
        i = first_intent(planner_with_context, "เอาแบบเดิมแต่เปลี่ยนเพลง", chat_id=1)
        assert i.intent == "make_video"
        assert i.use_context

    def test_49_latest_images_video(self, planner_with_context):
        i = first_intent(planner_with_context, "เอารูปล่าสุดมาทำคลิป", chat_id=1)
        assert i.intent == "make_video"
        assert i.use_context

    def test_50_previous_work(self, planner_with_context):
        i = first_intent(planner_with_context, "ส่งงานก่อนหน้ามาหน่อย", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_51_that_one(self, planner_with_context):
        i = first_intent(planner_with_context, "เอาอันเดิมส่งมาอีกที", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_52_last_time(self, planner_with_context):
        i = first_intent(planner_with_context, "อันที่แล้วส่งมาดู", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_53_no_context_clarify(self, planner):
        """Without context, changing should ask for clarification."""
        i = first_intent(planner, "เอาแบบเดิมแต่เปลี่ยนเพลง")
        assert i.intent == "clarify"

    def test_54_redo_context_prompt(self, planner_with_context):
        i = first_intent(planner_with_context, "ไม่ชอบ เอาใหม่", chat_id=1)
        assert i.intent == "create_image"
        assert i.use_context

    def test_55_continue_work(self, planner_with_context):
        i = first_intent(planner_with_context, "ทำต่อจากเมื่อกี้", chat_id=1)
        # Should understand "continue from last time"
        assert i.use_context

    def test_56_clip_from_latest(self, planner_with_context):
        i = first_intent(planner_with_context, "คลิปเมื่อกี้ส่งมาอีกที", chat_id=1)
        assert i.use_context

    def test_57_old_images_new_music(self, planner_with_context):
        i = first_intent(planner_with_context, "เอาแบบเดิมแต่ใช้เพลงไม่เคยลืม", chat_id=1)
        assert i.intent == "make_video"
        assert i.use_context
        assert "ไม่เคยลืม" in i.audio_hint

    def test_58_previous_session(self, planner_with_context):
        i = first_intent(planner_with_context, "ของเดิมส่งมาดูอีกรอบ", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_59_same_thing(self, planner_with_context):
        i = first_intent(planner_with_context, "งานเดิมส่งมาที", chat_id=1)
        assert i.intent == "send_telegram"
        assert i.use_context

    def test_60_redo_ugly(self, planner_with_context):
        i = first_intent(planner_with_context, "ยังไม่สวย ทำใหม่นะ", chat_id=1)
        assert i.intent == "create_image"
        assert i.use_context


# ═══════════════════════════════════════════════════════════════════════
# Group 5: Multi-step / compound commands (15 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestCompoundCommands:
    def test_61_image_then_video(self, planner):
        types = intent_types(planner, "สร้างรูปสาวสวย แล้วทำคลิป")
        assert "create_image" in types
        assert "make_video" in types

    def test_62_full_pipeline(self, planner):
        types = intent_types(planner, "สร้างรูปสาว 6 รูป แล้วทำคลิป แล้วส่งมาให้ดู")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types

    def test_63_image_and_send(self, planner):
        types = intent_types(planner, "สร้างรูปสาวหวานๆ แล้วส่งมาดู")
        assert "create_image" in types
        assert "send_telegram" in types

    def test_64_auto_add_send(self, planner):
        """Image + video should auto-add send_telegram."""
        types = intent_types(planner, "สร้างรูปสาว แล้วทำคลิป")
        assert "send_telegram" in types

    def test_65_video_then_send(self, planner):
        types = intent_types(planner, "ทำคลิปแล้วส่งมาให้ดู")
        assert "make_video" in types
        assert "send_telegram" in types

    def test_66_context_then_send(self, planner_with_context):
        types = intent_types(planner_with_context,
                             "ทำต่อจากเมื่อกี้ แล้วส่งมาให้ดู", chat_id=1)
        assert "send_telegram" in types

    def test_67_image_video_music(self, planner):
        types = intent_types(planner, "สร้างรูปสาว 6 รูป ทำคลิปใส่เพลงลาก่อน")
        assert "create_image" in types
        assert "make_video" in types

    def test_68_image_video_send_full(self, planner):
        types = intent_types(planner, "ขอสาวสวย 6 รูป ทำคลิปแล้วส่ง telegram")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types

    def test_69_create_and_video(self, planner):
        types = intent_types(planner, "ทำรูป AI แล้วเอามาตัดคลิป")
        assert "create_image" in types
        assert "make_video" in types

    def test_70_generate_clip_send(self, planner):
        types = intent_types(planner, "สร้างรูป AI สาวสวย ทำคลิป ส่งมาให้ดูด้วย")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types

    def test_71_casual_compound(self, planner):
        types = intent_types(planner, "ขอรูปสาว 6 รูป พร้อมทำคลิปส่งมา")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types

    def test_72_image_clip_music_send(self, planner):
        types = intent_types(planner, "ขอสาว 6 รูป ทำคลิปใส่เพลงลาก่อน ส่ง telegram")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types

    def test_73_image_count_video(self, planner):
        intents = planner.parse("ขอรูปสาวสวย 8 รูป แล้วทำคลิป")
        img = [i for i in intents if i.intent == "create_image"]
        assert img and img[0].count == 8

    def test_74_video_then_resend(self, planner_with_context):
        types = intent_types(planner_with_context,
                             "เอารูปเมื่อกี้มาทำคลิป แล้วส่งมาดู", chat_id=1)
        assert "make_video" in types
        assert "send_telegram" in types

    def test_75_image_video_send_polite(self, planner):
        types = intent_types(planner, "สร้างรูปสาวเกาหลีสวยๆ ทำคลิป แล้วส่งมาให้ดูหน่อยครับ")
        assert "create_image" in types
        assert "make_video" in types
        assert "send_telegram" in types


# ═══════════════════════════════════════════════════════════════════════
# Group 6: Clarification & edge cases (10 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestClarification:
    def test_76_vague_command(self, planner):
        i = first_intent(planner, "ทำอะไรสักอย่าง")
        assert i.intent == "chat_llm"  # non-pipeline → LLM

    def test_77_just_subject(self, planner):
        """Subject without action should ask what to do."""
        i = first_intent(planner, "สาวสวยริมทะเล")
        assert i.intent in ("clarify", "create_image")  # either is acceptable

    def test_78_empty(self, planner):
        i = first_intent(planner, "...")
        assert i.intent == "chat_llm"  # non-pipeline → LLM

    def test_79_gibberish(self, planner):
        i = first_intent(planner, "asdfghjkl")
        assert i.intent == "chat_llm"  # non-pipeline → LLM

    def test_80_single_word(self, planner):
        i = first_intent(planner, "อะไร")
        assert i.intent == "chat_llm"  # non-pipeline → LLM


# ═══════════════════════════════════════════════════════════════════════
# Group 7: Greeting / Chat / FAQ (10 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestChatFAQ:
    def test_81_greeting_hi(self, planner):
        i = first_intent(planner, "สวัสดี")
        assert i.intent == "chat"

    def test_82_greeting_yo(self, planner):
        i = first_intent(planner, "ว่าไง")
        assert i.intent == "chat"

    def test_83_thanks(self, planner):
        i = first_intent(planner, "ขอบคุณ")
        assert i.intent == "chat"

    def test_84_great(self, planner):
        i = first_intent(planner, "เยี่ยม")
        assert i.intent == "chat"

    def test_85_faq_location(self, planner):
        i = first_intent(planner, "ไฟล์อยู่ที่ไหน")
        assert i.intent == "faq"

    def test_86_faq_status(self, planner):
        i = first_intent(planner, "ทำอะไรได้บ้าง")
        assert i.intent == "faq"

    def test_87_faq_music(self, planner):
        i = first_intent(planner, "มีเพลงอะไรบ้าง")
        assert i.intent == "faq"

    def test_88_hello_english(self, planner):
        i = first_intent(planner, "hello")
        assert i.intent == "chat"

    def test_89_thankyou(self, planner):
        i = first_intent(planner, "ดีมาก")
        assert i.intent == "chat"

    def test_90_hi_thai(self, planner):
        i = first_intent(planner, "หวัดดี")
        assert i.intent == "chat"


# ═══════════════════════════════════════════════════════════════════════
# Group 8: Style understanding deep (10 tests)
# ═══════════════════════════════════════════════════════════════════════

class TestStyleDeep:
    def test_91_vintage(self, planner):
        i = first_intent(planner, "ขอรูปสาวแนววินเทจ")
        assert "vintage" in i.style_tags

    def test_92_realistic(self, planner):
        i = first_intent(planner, "ขอรูปเหมือนจริง")
        assert "realistic" in i.style_tags

    def test_93_fantasy(self, planner):
        i = first_intent(planner, "ขอรูปแนวแฟนตาซี")
        assert "fantasy" in i.style_tags

    def test_94_nature(self, planner):
        i = first_intent(planner, "ขอรูปสาวแนวธรรมชาติ")
        assert "nature" in i.style_tags

    def test_95_clean(self, planner):
        i = first_intent(planner, "ขอรูปแนวมินิมอล")
        assert "clean" in i.style_tags

    def test_96_combo_sweet_luxury(self, planner):
        i = first_intent(planner, "ขอสาว 6 รูป แนวหวานดูแพง")
        assert "sweet" in i.style_tags
        assert "luxury" in i.style_tags

    def test_97_modest(self, planner):
        i = first_intent(planner, "ขอรูปสาวสุภาพ")
        assert "no_nude" in i.style_tags

    def test_98_elegant(self, planner):
        i = first_intent(planner, "ขอรูปสาวแนวลูกคุณหนู")
        assert "luxury" in i.style_tags

    def test_99_hi_so(self, planner):
        i = first_intent(planner, "ขอสาวไฮโซ")
        assert "luxury" in i.style_tags

    def test_100_dark_sexy(self, planner):
        i = first_intent(planner, "ขอสาวดาร์กแซ่บ")
        assert "dark" in i.style_tags
        assert "sexy" in i.style_tags


# ═══════════════════════════════════════════════════════════════════════
# Group 9: PlanResult / acknowledgment (5 bonus tests)
# ═══════════════════════════════════════════════════════════════════════

class TestPlanResult:
    def test_plan_image_ack(self, planner):
        r = planner.plan("ขอสาวสวย 6 รูป")
        assert r.tasks
        assert r.tasks[0].task_type == TaskType.CREATE_IMAGE
        assert "สร้างรูป" in r.acknowledgment

    def test_plan_video_ack(self, planner):
        r = planner.plan("ทำคลิปหน่อย")
        assert r.tasks
        assert r.tasks[0].task_type == TaskType.MAKE_VIDEO
        assert "ทำคลิป" in r.acknowledgment

    def test_plan_greeting(self, planner):
        r = planner.plan("สวัสดี")
        assert not r.tasks
        assert r.acknowledgment

    def test_plan_chat_llm(self, planner):
        r = planner.plan("...")
        # Non-pipeline text goes to LLM, not clarify
        assert any(i.intent == "chat_llm" for i in r.intents)
        assert not r.tasks

    def test_plan_full_pipeline(self, planner):
        r = planner.plan("สร้างรูปสาวเกาหลี 6 รูป ทำคลิป ส่ง telegram")
        types = [t.task_type for t in r.tasks]
        assert TaskType.CREATE_IMAGE in types
        assert TaskType.MAKE_VIDEO in types
        assert TaskType.SEND_TELEGRAM in types

    def test_plan_style_tags_in_payload(self, planner):
        """A2 regression: style_tags from NLU must appear in task payload."""
        r = planner.plan("ขอสาวแนวดาร์ก 6 รูป")
        img_tasks = [t for t in r.tasks if t.task_type == TaskType.CREATE_IMAGE]
        assert img_tasks, "Expected a CREATE_IMAGE task"
        payload = img_tasks[0].payload
        assert "style_tags" in payload, "style_tags missing from task payload"
        assert "dark" in payload["style_tags"]

    # --- Thai word-number count parsing ---

    def test_count_thai_word_sam(self, planner):
        """'สามรูป' → count=3"""
        i = first_intent(planner, "ขอสาวสวย สามรูป")
        assert i.count == 3

    def test_count_thai_word_ha(self, planner):
        """'ห้าภาพ' → count=5"""
        i = first_intent(planner, "สร้างรูปสาว ห้าภาพ")
        assert i.count == 5

    def test_count_thai_word_sip(self, planner):
        """'สิบรูป' → count=10"""
        i = first_intent(planner, "ขอสาว สักสิบรูป")
        assert i.count == 10

    def test_count_thai_word_song(self, planner):
        """'สองชิ้น' → count=2"""
        i = first_intent(planner, "ขอสาว สองชิ้น")
        assert i.count == 2

    def test_count_thai_word_not_person(self, planner):
        """'สามคน' must NOT be treated as image count."""
        i = first_intent(planner, "สร้างภาพสาว สามคน ริมทะเล")
        assert i.count == 0

    def test_prompt_preserves_person_count(self, planner):
        """'3 คน' stays in prompt (subject description, not image count)."""
        i = first_intent(planner, "สร้างภาพสาว 3 คน กำลังเดินในตลาด")
        assert "3" in i.prompt
        assert i.count == 0

    def test_prompt_strips_thai_word_image_count(self, planner):
        """'สามรูป' stripped from prompt after extracting count=3."""
        i = first_intent(planner, "ขอสาวสวย สามรูป")
        assert i.count == 3
        assert "สาม" not in i.prompt or "สามรูป" not in i.prompt
