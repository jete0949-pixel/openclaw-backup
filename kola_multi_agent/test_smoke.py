"""Smoke tests for Phase 1 – create image, make video, write caption, publish blocked."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Ensure src/ is on path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from kola_multi_agent.core.models import TaskType
from kola_multi_agent.core.phase_policy import PhasePolicy
from kola_multi_agent.core.planner import CommandPlanner
from kola_multi_agent.memory.store import MemoryStore

passed = 0
failed = 0


def _ok(label: str) -> None:
    global passed
    passed += 1
    print(f"  [OK]  {label}")


def _fail(label: str, detail: str = "") -> None:
    global failed
    failed += 1
    print(f"  [FAIL] {label} — {detail}")


# ── helpers ─────────────────────────────────────────────────────────

def _make_memory() -> MemoryStore:
    tmp = tempfile.mktemp(suffix=".sqlite")
    return MemoryStore(Path(tmp))


# ── 1. create image intent ──────────────────────────────────────────

def test_create_image() -> None:
    print("\n[TEST] create image")
    planner = CommandPlanner()

    tasks = planner.plan("สร้างภาพรถซิ่ง 3 รูป")
    assert len(tasks) >= 1, "expected at least 1 task"
    t = tasks[0]
    assert t.task_type == TaskType.CREATE_IMAGE, f"expected CREATE_IMAGE, got {t.task_type}"
    assert t.payload["count"] == 3, f"expected count=3, got {t.payload['count']}"
    assert "รถซิ่ง" in t.payload.get("prompt", ""), "prompt should contain subject"
    _ok("create image parsed correctly")

    # structured parse
    intents = planner.parse("วาดรูปแมวน่ารัก 2 ภาพ")
    assert intents[0].intent == "create_image"
    assert intents[0].count == 2
    _ok("create image structured parse OK")


# ── 2. make video intent ────────────────────────────────────────────

def test_make_video() -> None:
    print("\n[TEST] make video")
    planner = CommandPlanner()

    tasks = planner.plan("ทำคลิปจากภาพล่าสุด")
    assert len(tasks) >= 1
    t = tasks[0]
    assert t.task_type == TaskType.MAKE_VIDEO, f"expected MAKE_VIDEO, got {t.task_type}"
    _ok("make video parsed correctly")


# ── 3. write caption intent ─────────────────────────────────────────

def test_write_caption() -> None:
    print("\n[TEST] write caption")
    planner = CommandPlanner()

    tasks = planner.plan("เขียนแคปชั่นสไตล์ข่าว")
    assert len(tasks) >= 1
    t = tasks[0]
    assert t.task_type == TaskType.WRITE_TEXT, f"expected WRITE_TEXT, got {t.task_type}"
    assert t.payload.get("style") == "informative", f"expected informative, got {t.payload.get('style')}"
    _ok("write caption parsed correctly")


# ── 4. publish blocked in phase 1 ──────────────────────────────────

def test_publish_blocked() -> None:
    print("\n[TEST] publish blocked in phase 1")
    policy = PhasePolicy(phase=1)
    assert not policy.can_run(TaskType.PUBLISH), "PUBLISH should be blocked in phase 1"
    _ok("publish blocked in phase 1")

    policy2 = PhasePolicy(phase=2)
    assert policy2.can_run(TaskType.PUBLISH), "PUBLISH should be allowed in phase 2"
    _ok("publish allowed in phase 2")


# ── 5. pipeline command ─────────────────────────────────────────────

def test_pipeline() -> None:
    print("\n[TEST] pipeline command")
    planner = CommandPlanner()

    tasks = planner.plan("สร้างภาพรถซิ่ง 2 รูป แล้วทำคอนเทนต์ตั้งแต่สร้างภาพ")
    types = [t.task_type for t in tasks]
    assert types == [TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT], f"unexpected pipeline: {types}"
    _ok("pipeline 3-step parsed correctly")


# ── 6. memory retrieval ─────────────────────────────────────────────

def test_memory_retrieval() -> None:
    print("\n[TEST] memory retrieval")
    mem = _make_memory()

    mem.add_asset("image", "/img/a.png", tag="car", project="demo")
    mem.add_asset("image", "/img/b.png", tag="cat", project="demo")
    mem.add_asset("video", "/vid/c.mp4", tag="car", project="other")

    latest = mem.latest_file("image")
    assert latest is not None and latest["path"] == "/img/b.png", "latest_file should return newest"
    _ok("latest_file works")

    by_tag = mem.latest_by_tag("car")
    assert len(by_tag) == 2, f"expected 2 items for tag=car, got {len(by_tag)}"
    _ok("latest_by_tag works")

    by_proj = mem.latest_by_project("demo")
    assert len(by_proj) == 2, f"expected 2 items for project=demo, got {len(by_proj)}"
    _ok("latest_by_project works")


# ── run all ─────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 50)
    print("Kola Phase 1 Smoke Tests")
    print("=" * 50)

    for test_fn in [
        test_create_image,
        test_make_video,
        test_write_caption,
        test_publish_blocked,
        test_pipeline,
        test_memory_retrieval,
    ]:
        try:
            test_fn()
        except Exception as exc:
            _fail(test_fn.__name__, str(exc))

    print("\n" + "=" * 50)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 50)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
