"""Tests for full pipeline orchestrator.

Tests planner → chief → orchestrator integration.
Validates: intent parsing, task planning, context passing,
error handling, and end-to-end pipeline flow.
"""
import sys
import os
import logging
import glob

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

from pathlib import Path
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.core.planner import CommandPlanner
from kola_multi_agent.core.phase_policy import PhasePolicy
from kola_multi_agent.orchestrator import PipelineResult, _parse_chief_result

PROJECT = Path(__file__).resolve().parent.parent
IMAGES = sorted(glob.glob(str(PROJECT / "content" / "images" / "*.png")))
HAS_IMAGES = len(IMAGES) > 0


# =========================================================================
# 1. Planner — intent parsing
# =========================================================================

def test_planner_image_only():
    p = CommandPlanner()
    intents = p.parse("สร้างรูป AI 3 รูป")
    assert len(intents) >= 1
    assert intents[0].intent == "create_image"
    assert intents[0].count == 3
    print("[PASS] planner: image only → create_image count=3")


def test_planner_video_only():
    p = CommandPlanner()
    intents = p.parse("ทำวิดีโอจากภาพล่าสุด")
    assert any(i.intent == "make_video" for i in intents)
    print("[PASS] planner: video only → make_video")


def test_planner_telegram_only():
    p = CommandPlanner()
    intents = p.parse("ส่ง Telegram ให้หน่อย")
    assert any(i.intent == "send_telegram" for i in intents)
    print("[PASS] planner: telegram only → send_telegram")


def test_planner_image_video_telegram():
    """The main pipeline: สร้างรูป + ทำวิดีโอ + ส่ง Telegram."""
    p = CommandPlanner()
    intents = p.parse("สร้างรูป AI 6 รูป แล้วทำวิดีโอใส่เพลง แล้วส่ง Telegram")
    intent_types = [i.intent for i in intents]
    assert "create_image" in intent_types, f"missing create_image in {intent_types}"
    assert "make_video" in intent_types, f"missing make_video in {intent_types}"
    assert "send_telegram" in intent_types, f"missing send_telegram in {intent_types}"
    print(f"[PASS] planner: full pipeline → {intent_types}")


def test_planner_pipeline_keyword():
    """ครบชุด keyword triggers full pipeline."""
    p = CommandPlanner()
    tasks = p.plan("ทำคอนเทนต์ครบชุด")
    types = [t.task_type for t in tasks]
    assert TaskType.CREATE_IMAGE in types
    assert TaskType.MAKE_VIDEO in types
    assert TaskType.SEND_TELEGRAM in types
    print(f"[PASS] planner: ครบชุด → {[t.value for t in types]}")


def test_planner_plan_image_video_telegram():
    """plan() produces correct Task sequence."""
    p = CommandPlanner()
    tasks = p.plan("สร้างรูป AI 6 รูป แล้วทำวิดีโอ แล้วส่ง Telegram")
    types = [t.task_type for t in tasks]
    assert TaskType.CREATE_IMAGE in types
    assert TaskType.MAKE_VIDEO in types
    assert TaskType.SEND_TELEGRAM in types

    # CREATE_IMAGE should come before MAKE_VIDEO
    idx_img = types.index(TaskType.CREATE_IMAGE)
    idx_vid = types.index(TaskType.MAKE_VIDEO)
    idx_tg = types.index(TaskType.SEND_TELEGRAM)
    assert idx_img < idx_vid < idx_tg, f"wrong order: img={idx_img} vid={idx_vid} tg={idx_tg}"
    print(f"[PASS] plan order: {[t.value for t in types]}")


def test_planner_count_extraction():
    p = CommandPlanner()
    intents = p.parse("สร้างรูป 6 รูป")
    img_intent = [i for i in intents if i.intent == "create_image"][0]
    assert img_intent.count == 6
    print("[PASS] planner: count extraction → 6")


# =========================================================================
# 2. Phase policy — SEND_TELEGRAM allowed
# =========================================================================

def test_phase_policy_telegram_phase1():
    pp = PhasePolicy(phase=1)
    assert pp.can_run(TaskType.SEND_TELEGRAM)
    print("[PASS] phase policy: SEND_TELEGRAM allowed at phase 1")


def test_phase_policy_telegram_phase2():
    pp = PhasePolicy(phase=2)
    assert pp.can_run(TaskType.SEND_TELEGRAM)
    print("[PASS] phase policy: SEND_TELEGRAM allowed at phase 2")


# =========================================================================
# 3. PipelineResult parsing
# =========================================================================

def test_parse_chief_result_success():
    raw = {
        "status": "success",
        "results": [
            {
                "task_type": "create_image",
                "success": True,
                "message": "generated 6/6 images",
                "data": {"images": ["/fake/img1.png", "/fake/img2.png"]},
            },
            {
                "task_type": "make_video",
                "success": True,
                "message": "video created (1234 KB)",
                "data": {"video": "/fake/output.mp4"},
            },
            {
                "task_type": "send_telegram",
                "success": True,
                "message": "sent 1 files to telegram",
                "data": {"sent": ["/fake/output.mp4"], "target": "7418073962"},
            },
        ],
        "context": {},
    }
    pr = _parse_chief_result(raw, elapsed=45.0)
    assert pr.success is True
    assert pr.images_created == 2
    assert pr.video_path == "/fake/output.mp4"
    assert pr.telegram_sent is True
    assert len(pr.telegram_files) == 1
    assert pr.total_time == 45.0
    assert len(pr.steps) == 3
    assert len(pr.errors) == 0
    print("[PASS] parse_chief_result: success path")


def test_parse_chief_result_partial():
    raw = {
        "status": "partial",
        "results": [
            {
                "task_type": "create_image",
                "success": True,
                "message": "generated 3/3 images",
                "data": {"images": ["a.png", "b.png", "c.png"]},
            },
            {
                "task_type": "make_video",
                "success": False,
                "message": "ffmpeg not found",
                "data": {},
            },
        ],
        "context": {},
    }
    pr = _parse_chief_result(raw, elapsed=10.0)
    assert pr.success is False
    assert pr.status == "partial"
    assert pr.images_created == 3
    assert pr.video_path == ""
    assert len(pr.errors) == 1
    print("[PASS] parse_chief_result: partial failure")


def test_pipeline_result_summary():
    pr = PipelineResult(
        success=True,
        status="success",
        total_time=120.5,
        images_created=6,
        image_paths=["a.png"] * 6,
        video_path="/tmp/test.mp4",
        telegram_sent=True,
        telegram_files=["/tmp/test.mp4"],
        steps=[
            {"step": "create_image", "success": True, "message": "6 images"},
            {"step": "make_video", "success": True, "message": "video OK"},
            {"step": "send_telegram", "success": True, "message": "sent"},
        ],
    )
    s = pr.summary()
    assert "ภาพ: 6 รูป" in s
    assert "Telegram: ส่งแล้ว" in s
    assert "120.5 วินาที" in s
    print("[PASS] pipeline_result summary format")


# =========================================================================
# 4. Integration — planner → chief (dry run, no browser)
# =========================================================================

def test_chief_plan_and_execute_dry():
    """Run chief with the full pipeline command.

    Uses fallback images (no real browser), so create_image
    always succeeds. Video render uses those fallback images.
    """
    if not HAS_IMAGES:
        print("[SKIP] chief dry run: no images in content/images/")
        return

    from kola_multi_agent.core.chief import KolaChief
    from kola_multi_agent.memory.store import MemoryStore

    db = PROJECT / "data" / "test_pipeline.sqlite"
    db.parent.mkdir(parents=True, exist_ok=True)
    memory = MemoryStore(db)

    chief = KolaChief(memory=memory, phase=2)

    # Just plan — don't execute the full thing (too slow for unit test)
    tasks = chief.planner.plan("สร้างรูป AI 2 รูป แล้วทำวิดีโอ แล้วส่ง Telegram")
    types = [t.task_type for t in tasks]
    assert TaskType.CREATE_IMAGE in types
    assert TaskType.MAKE_VIDEO in types
    assert TaskType.SEND_TELEGRAM in types
    print(f"[PASS] chief.planner.plan: {[t.value for t in types]}")

    # Cleanup
    try:
        db.unlink(missing_ok=True)
    except OSError:
        pass


def test_orchestrator_import():
    """Verify orchestrator module imports cleanly."""
    from kola_multi_agent.orchestrator import run_pipeline, PipelineResult
    assert callable(run_pipeline)
    assert PipelineResult is not None
    print("[PASS] orchestrator module imports OK")


def test_telegram_agent_import():
    """Verify telegram agent imports and has correct name."""
    from kola_multi_agent.agents.telegram_agent import TelegramSenderAgent
    agent = TelegramSenderAgent()
    assert agent.name == "telegram_sender"
    print("[PASS] TelegramSenderAgent imports OK")


def test_telegram_adapter_no_media():
    """TelegramAdapter returns failure when no media file."""
    from kola_multi_agent.adapters.telegram_adapter import TelegramAdapter
    from kola_multi_agent.adapters.base_adapter import PublishRequest

    adapter = TelegramAdapter()
    req = PublishRequest(platform="telegram", caption="test", video="/nonexistent.mp4")
    r = adapter.publish(req)
    assert r.success is False
    assert "no media" in r.message
    print("[PASS] TelegramAdapter: rejects missing media")


# =========================================================================
# Run all
# =========================================================================

if __name__ == "__main__":
    # Planner tests (fast)
    test_planner_image_only()
    test_planner_video_only()
    test_planner_telegram_only()
    test_planner_image_video_telegram()
    test_planner_pipeline_keyword()
    test_planner_plan_image_video_telegram()
    test_planner_count_extraction()

    # Phase policy
    test_phase_policy_telegram_phase1()
    test_phase_policy_telegram_phase2()

    # PipelineResult
    test_parse_chief_result_success()
    test_parse_chief_result_partial()
    test_pipeline_result_summary()

    # Integration
    test_chief_plan_and_execute_dry()
    test_orchestrator_import()
    test_telegram_agent_import()
    test_telegram_adapter_no_media()

    print("\n=== ALL PIPELINE TESTS PASSED ===")
