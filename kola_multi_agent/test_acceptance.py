"""Acceptance Tests for Phase 1 — end-to-end, simulating real user behavior."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure src/ is on path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from kola_multi_agent.core.chief import KolaChief
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.core.planner import CommandPlanner, ParsedIntent
from kola_multi_agent.core.phase_policy import PhasePolicy
from kola_multi_agent.memory.store import MemoryStore
from kola_multi_agent.agents.base import BaseAgent

# ── result tracking ─────────────────────────────────────────────────

_results: list[dict] = []


def _record(group: str, name: str, passed: bool, detail: str = "") -> None:
    tag = "PASS" if passed else "FAIL"
    _results.append({"group": group, "name": name, "passed": passed, "detail": detail})
    icon = "✓" if passed else "✗"
    print(f"  [{tag}] {icon} {name}" + (f"  — {detail}" if detail else ""))


def _assert(group: str, name: str, condition: bool, detail: str = "") -> None:
    _record(group, name, condition, detail if not condition else "")


# ── helpers ─────────────────────────────────────────────────────────

def _tmp_memory() -> MemoryStore:
    return MemoryStore(Path(tempfile.mktemp(suffix=".sqlite")))


def _chief(phase: int = 1) -> KolaChief:
    return KolaChief(memory=_tmp_memory(), phase=phase)


# ====================================================================
# 1. Natural Language Commands
# ====================================================================

def test_natural_language() -> None:
    group = "NL Commands"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    planner = CommandPlanner()

    # 1a — "สร้างภาพรถซิ่ง 3 รูป"
    intents = planner.parse("สร้างภาพรถซิ่ง 3 รูป")
    _assert(group, "สร้างภาพ → CREATE_IMAGE", intents[0].intent == "create_image")
    _assert(group, "count=3", intents[0].count == 3)
    _assert(group, "prompt contains 'รถซิ่ง'", "รถซิ่ง" in intents[0].prompt)

    # 1b — "วาดรูปแมวอ้วน"
    intents = planner.parse("วาดรูปแมวอ้วน")
    _assert(group, "วาดรูป → CREATE_IMAGE", intents[0].intent == "create_image")
    _assert(group, "prompt contains 'แมวอ้วน'", "แมวอ้วน" in intents[0].prompt)

    # 1c — "เอาภาพล่าสุดมาทำคลิป"
    tasks = planner.plan("เอาภาพล่าสุดมาทำคลิป")
    types = [t.task_type for t in tasks]
    _assert(group, "ทำคลิป → MAKE_VIDEO", TaskType.MAKE_VIDEO in types)

    # 1d — "เขียนแคปชั่นสไตล์ข่าว"
    intents = planner.parse("เขียนแคปชั่นสไตล์ข่าว")
    _assert(group, "แคปชั่น → write_text", intents[0].intent == "write_text")
    _assert(group, "style=informative", intents[0].style == "informative")

    # 1e — fallback for unknown command
    intents = planner.parse("อะไรก็ได้ที่ไม่เคยมีมาก่อน")
    _assert(group, "unknown → fallback write_text", intents[0].intent == "write_text")

    # 1f — platform extraction
    intents = planner.parse("โพสต์ลงเฟส tiktok")
    _assert(group, "platforms extracted", "facebook" in intents[0].platforms and "tiktok" in intents[0].platforms)


# ====================================================================
# 2. Full Pipeline
# ====================================================================

def test_full_pipeline() -> None:
    group = "Full Pipeline"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    chief = _chief()
    result = chief.execute("สร้างภาพรถซิ่ง 2 รูป แล้วทำคอนเทนต์ตั้งแต่สร้างภาพ")

    _assert(group, "status=success", result["status"] == "success", f"got {result['status']}")
    _assert(group, "3 tasks planned", len(result["tasks"]) == 3, f"got {len(result['tasks'])}")

    task_types = [t["task_type"] for t in result["tasks"]]
    _assert(group, "order: image→video→text",
            task_types == ["create_image", "make_video", "write_text"],
            f"got {task_types}")

    # all results should be success
    for r in result["results"]:
        _assert(group, f"{r['task_type']} success", r["success"], r.get("message", ""))

    # context should carry images, video, caption
    ctx = result["context"]
    _assert(group, "context has images", len(ctx.get("images", [])) > 0)
    _assert(group, "context has video", bool(ctx.get("video")))
    _assert(group, "context has title", bool(ctx.get("title")))
    _assert(group, "context has caption", bool(ctx.get("caption")))
    _assert(group, "context has hashtags", len(ctx.get("hashtags", [])) > 0)

    # verify output files exist on disk
    for img in ctx.get("images", []):
        _assert(group, f"image file exists", Path(img).exists(), img)
    if ctx.get("video"):
        _assert(group, "video file exists", Path(ctx["video"]).exists(), ctx["video"])


# ====================================================================
# 3. Memory Retrieval
# ====================================================================

def test_memory_retrieval() -> None:
    group = "Memory"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    mem = _tmp_memory()

    # seed data
    mem.add_asset("image", "/img/a.png", {"prompt": "car"}, tag="car", project="proj-A")
    mem.add_asset("image", "/img/b.png", {"prompt": "cat"}, tag="cat", project="proj-A")
    mem.add_asset("video", "/vid/c.mp4", {}, tag="car", project="proj-B")
    mem.add_asset("image", "/img/d.png", {"prompt": "dog"}, tag="dog", project="proj-B")

    # latest file
    latest = mem.latest_file("image")
    _assert(group, "latest_file returns newest image",
            latest is not None and latest["path"] == "/img/d.png",
            f"got {latest}")

    latest_vid = mem.latest_file("video")
    _assert(group, "latest_file video",
            latest_vid is not None and latest_vid["path"] == "/vid/c.mp4")

    # latest by tag
    by_tag = mem.latest_by_tag("car")
    _assert(group, "latest_by_tag 'car' returns 2", len(by_tag) == 2, f"got {len(by_tag)}")
    paths = [r["path"] for r in by_tag]
    _assert(group, "tag results include image + video",
            "/img/a.png" in paths and "/vid/c.mp4" in paths)

    # latest by project
    by_proj = mem.latest_by_project("proj-A")
    _assert(group, "latest_by_project 'proj-A' returns 2", len(by_proj) == 2)

    by_proj_b = mem.latest_by_project("proj-B")
    _assert(group, "latest_by_project 'proj-B' returns 2", len(by_proj_b) == 2)

    # empty results
    empty = mem.latest_by_tag("nonexistent")
    _assert(group, "nonexistent tag returns empty", len(empty) == 0)

    empty_file = mem.latest_file("audio")
    _assert(group, "nonexistent type returns None", empty_file is None)


# ====================================================================
# 4. Error Handling
# ====================================================================

def test_error_handling() -> None:
    group = "Error Handling"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    # 4a — no images but asked to make video
    chief = _chief()
    result = chief.execute("ทำคลิปจากภาพล่าสุด")
    vid_results = [r for r in result["results"] if r["task_type"] == "make_video"]
    if vid_results:
        _assert(group, "no images → video fails gracefully",
                not vid_results[0]["success"],
                vid_results[0].get("message", ""))
    else:
        _record(group, "no images → video fails gracefully", False, "no make_video result found")

    # 4b — empty prompt
    planner = CommandPlanner()
    intents = planner.parse("")
    _assert(group, "empty string → fallback intent", len(intents) > 0)
    tasks = planner.plan("")
    _assert(group, "empty plan → at least 1 task", len(tasks) > 0)

    # 4c — prompt with only noise tokens
    intents = planner.parse("สร้างภาพ ให้หน่อย")
    prompt = intents[0].prompt if intents else ""
    _assert(group, "noise-only prompt → default prompt",
            prompt == "beautiful cinematic portrait" or len(prompt) > 0,
            f"got '{prompt}'")

    # 4d — full pipeline still completes even if video has no real images
    chief2 = _chief()
    result2 = chief2.execute("สร้างภาพ 1 รูป ครบชุด")
    _assert(group, "pipeline with fallback images completes",
            result2["status"] == "success",
            f"got {result2['status']}")


# ====================================================================
# 5. Retry Logic
# ====================================================================

class _FlakyAgent(BaseAgent):
    """Fails on first call, succeeds on second."""
    name = "flaky"

    def __init__(self) -> None:
        self._call_count = 0

    def run(self, task: Task, context: dict) -> TaskResult:
        self._call_count += 1
        if self._call_count == 1:
            return TaskResult(task_type=task.task_type, success=False, message="transient error")
        return TaskResult(task_type=task.task_type, success=True, data={"attempt": self._call_count}, message="ok")


class _CrashAgent(BaseAgent):
    """Throws exception on first call, succeeds on second."""
    name = "crash"

    def __init__(self) -> None:
        self._call_count = 0

    def run(self, task: Task, context: dict) -> TaskResult:
        self._call_count += 1
        if self._call_count == 1:
            raise RuntimeError("simulated crash")
        return TaskResult(task_type=task.task_type, success=True, data={"attempt": self._call_count}, message="recovered")


def test_retry_logic() -> None:
    group = "Retry Logic"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    # 5a — agent returns failure then success
    chief = _chief()
    flaky = _FlakyAgent()
    chief.agents[TaskType.WRITE_TEXT] = flaky
    result = chief.execute("เขียนแคปชั่น")

    write_results = [r for r in result["results"] if r["task_type"] == "write_text"]
    _assert(group, "flaky agent recovers on retry",
            write_results[0]["success"],
            f"calls={flaky._call_count}, msg={write_results[0].get('message')}")
    _assert(group, "flaky agent called 2 times", flaky._call_count == 2)

    # 5b — agent throws exception then succeeds
    chief2 = _chief()
    crash = _CrashAgent()
    chief2.agents[TaskType.WRITE_TEXT] = crash
    result2 = chief2.execute("เขียนแคปชั่น")

    write_results2 = [r for r in result2["results"] if r["task_type"] == "write_text"]
    _assert(group, "crash agent recovers after exception",
            write_results2[0]["success"],
            f"calls={crash._call_count}")

    # 5c — agent that always fails exhausts retries
    class AlwaysFail(BaseAgent):
        name = "always_fail"
        call_count = 0
        def run(self, task: Task, context: dict) -> TaskResult:
            self.call_count += 1
            return TaskResult(task_type=task.task_type, success=False, message=f"fail #{self.call_count}")

    chief3 = _chief()
    always = AlwaysFail()
    chief3.agents[TaskType.WRITE_TEXT] = always
    result3 = chief3.execute("เขียนแคปชั่น")

    write_results3 = [r for r in result3["results"] if r["task_type"] == "write_text"]
    _assert(group, "always-fail exhausts retries",
            not write_results3[0]["success"],
            f"calls={always.call_count}")
    _assert(group, "retried MAX_RETRIES times", always.call_count == 2)


# ====================================================================
# 6. Phase Guard
# ====================================================================

def test_phase_guard() -> None:
    group = "Phase Guard"
    print(f"\n{'=' * 55}")
    print(f"  {group}")
    print(f"{'=' * 55}")

    # 6a — publish blocked in phase 1
    chief = _chief(phase=1)
    result = chief.execute("โพสต์คลิปล่าสุดลง Facebook TikTok YouTube")

    pub_results = [r for r in result["results"] if r["task_type"] == "publish"]
    _assert(group, "publish blocked in phase 1",
            len(pub_results) > 0 and not pub_results[0]["success"],
            pub_results[0].get("message", "") if pub_results else "no publish result")

    _assert(group, "blocked message contains 'phase'",
            "phase" in pub_results[0].get("message", "").lower() if pub_results else False)

    _assert(group, "guidance provided",
            bool(pub_results[0].get("data", {}).get("guidance")) if pub_results else False)

    # 6b — create/video/write allowed in phase 1
    policy = PhasePolicy(phase=1)
    for tt in [TaskType.CREATE_IMAGE, TaskType.MAKE_VIDEO, TaskType.WRITE_TEXT]:
        _assert(group, f"{tt.value} allowed in phase 1", policy.can_run(tt))

    # 6c — publish allowed in phase 2
    policy2 = PhasePolicy(phase=2)
    _assert(group, "publish allowed in phase 2", policy2.can_run(TaskType.PUBLISH))


# ====================================================================
# Main
# ====================================================================

def main() -> None:
    print()
    print("╔══════════════════════════════════════════════════════╗")
    print("║   Kola Phase 1 — Acceptance Tests                   ║")
    print("╚══════════════════════════════════════════════════════╝")

    test_fns = [
        test_natural_language,
        test_full_pipeline,
        test_memory_retrieval,
        test_error_handling,
        test_retry_logic,
        test_phase_guard,
    ]

    for fn in test_fns:
        try:
            fn()
        except Exception as exc:
            _record(fn.__name__, "UNHANDLED EXCEPTION", False, str(exc))

    # ── summary ──────────────────────────────────────────────────
    total = len(_results)
    passed = sum(1 for r in _results if r["passed"])
    failed = total - passed

    print()
    print("╔══════════════════════════════════════════════════════╗")
    print(f"║  TOTAL: {total}   PASS: {passed}   FAIL: {failed}" + " " * (55 - 24 - len(str(total)) - len(str(passed)) - len(str(failed))) + "║")
    print("╚══════════════════════════════════════════════════════╝")

    if failed:
        print("\nFailed tests:")
        for r in _results:
            if not r["passed"]:
                print(f"  ✗ [{r['group']}] {r['name']}: {r['detail']}")

    if failed == 0:
        print("\n  ★ Phase 1 ACCEPTED — all tests passed ★\n")
    else:
        print(f"\n  ✗ Phase 1 NOT YET ACCEPTED — {failed} test(s) failed\n")

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
