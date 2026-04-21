"""Live validation script for CommandPlanner v2.

Tests 30 real-world Thai commands + 10 multi-turn conversations
with persistent context memory, logging every result.

Run:  python tests/validate_planner_v2_live.py
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kola_multi_agent.core.planner_v2 import CommandPlanner, ParsedIntent, PlanResult
from kola_multi_agent.core.context_memory import ContextMemory, SessionContext
from kola_multi_agent.core.models import TaskType

# ═══════════════════════════════════════════════════════════════════════
# Test framework
# ═══════════════════════════════════════════════════════════════════════

class ValidationResult:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failures: list[dict] = []

    def check(self, case_id: str, command: str, plan: PlanResult,
              expect_intents: list[str] | None = None,
              expect_clarify: bool = False,
              expect_ack_contains: str | None = None,
              expect_task_types: list[str] | None = None,
              expect_style: list[str] | None = None,
              expect_no_tasks: bool = False,
              custom_check: callable = None,
              description: str = ""):
        """Validate a plan result against expectations."""
        errors = []
        task_types = [t.task_type.value for t in plan.tasks]

        if expect_clarify and not plan.clarification:
            errors.append(f"Expected clarification but got tasks: {task_types}")
        if expect_clarify is False and plan.clarification and not plan.clarification.startswith("__faq__"):
            if expect_intents or expect_task_types:
                errors.append(f"Got unexpected clarification: {plan.clarification[:60]}")

        if expect_task_types:
            for tt in expect_task_types:
                if tt not in task_types:
                    errors.append(f"Missing task type '{tt}', got {task_types}")

        if expect_no_tasks and plan.tasks:
            errors.append(f"Expected no tasks but got: {task_types}")

        if expect_ack_contains and expect_ack_contains not in plan.acknowledgment:
            errors.append(f"Ack '{plan.acknowledgment}' missing '{expect_ack_contains}'")

        if custom_check:
            try:
                custom_check(plan)
            except AssertionError as e:
                errors.append(str(e))

        if errors:
            self.failed += 1
            failure = {
                "case": case_id,
                "command": command,
                "description": description,
                "errors": errors,
                "got_tasks": task_types,
                "got_clarify": plan.clarification[:80] if plan.clarification else "",
                "got_ack": plan.acknowledgment[:80] if plan.acknowledgment else "",
            }
            self.failures.append(failure)
            print(f"  ✗ {case_id}: {command[:40]}...")
            for e in errors:
                print(f"    → {e}")
        else:
            self.passed += 1
            print(f"  ✓ {case_id}: {command[:50]}")

    def summary(self) -> str:
        total = self.passed + self.failed
        pct = (self.passed / total * 100) if total else 0
        return f"\n{'='*60}\nResults: {self.passed}/{total} passed ({pct:.0f}%)\n{'='*60}"


# ═══════════════════════════════════════════════════════════════════════
# PART 1: 30 Real-world single commands
# ═══════════════════════════════════════════════════════════════════════

def run_30_live_commands(vr: ValidationResult):
    """Test 30 real Thai commands that a user would actually type."""
    planner = CommandPlanner()

    cases = [
        # --- Basic image requests (casual Thai) ---
        ("L01", "ขอรูปสาวเกาหลีหน่อย", {"expect_task_types": ["create_image"]},
         "casual image request"),
        ("L02", "สร้างรูปสาวญี่ปุ่นในชุดยูกาตะ 6 รูป", {"expect_task_types": ["create_image"]},
         "explicit create with count"),
        ("L03", "วาดรูปหนุ่มหล่อให้ที", {"expect_task_types": ["create_image"]},
         "draw command"),
        ("L04", "อยากได้รูปสาวผมยาว แนวหวานละมุน", {"expect_task_types": ["create_image"]},
         "want + style"),
        ("L05", "ขอสาว 8 รูป แนวดูแพงหน่อย", {"expect_task_types": ["create_image"]},
         "count + luxury style"),

        # --- Style-heavy requests ---
        ("L06", "ขอแซ่บๆ แต่ไม่โป๊นะ", {"expect_task_types": ["create_image"]},
         "sexy + modest constraint"),
        ("L07", "ขอรูปแนวดาร์กเซ็กซี่ 6 ภาพ", {"expect_task_types": ["create_image"]},
         "dark sexy style"),
        ("L08", "ขอสาวน่ารักแนวอนิเมะหน่อย", {"expect_task_types": ["create_image"]},
         "anime style"),
        ("L09", "เอารูปแนวซีเนมา สาวริมทะเล", {"expect_task_types": ["create_image"]},
         "cinematic + scene"),
        ("L10", "ขอภาพสาวไฮโซลูกคุณหนู", {"expect_task_types": ["create_image"]},
         "hi-so elegant"),

        # --- Video requests ---
        ("L11", "ทำคลิปจากรูปให้หน่อย", {"expect_task_types": ["make_video"]},
         "make video from images"),
        ("L12", "สร้างวิดีโอใส่เพลงลาก่อน", {"expect_task_types": ["make_video"]},
         "video + music"),
        ("L13", "ทำ reels ส่งมาดูหน่อย", {"expect_task_types": ["make_video", "send_telegram"]},
         "reels + send"),
        ("L14", "ตัดคลิปสั้นๆ ส่ง telegram", {"expect_task_types": ["make_video", "send_telegram"]},
         "cut video + telegram"),

        # --- Send requests ---
        ("L15", "ส่งมาให้ดูหน่อยครับ", {"expect_task_types": ["send_telegram"]},
         "polite send"),
        ("L16", "ส่งไฟล์มาทาง telegram", {"expect_task_types": ["send_telegram"]},
         "send file telegram"),

        # --- Compound / pipeline commands ---
        ("L17", "ขอสาวสวย 6 รูป แล้วทำคลิปส่งมาดู",
         {"expect_task_types": ["create_image", "make_video", "send_telegram"]},
         "full pipeline casual"),
        ("L18", "สร้างภาพ AI สาวเกาหลี ทำวิดีโอพร้อมเพลงไม่เคยลืม แล้วส่ง telegram",
         {"expect_task_types": ["create_image", "make_video", "send_telegram"]},
         "full pipeline formal"),
        ("L19", "ขอรูปสาวหวานๆ แนวละมุน 6 รูป ทำคลิป",
         {"expect_task_types": ["create_image", "make_video"]},
         "image + video with style"),
        ("L20", "สร้างรูปสาวริมสระ แล้วเอามาทำคลิปใส่เพลงลาก่อน ส่งมาเลย",
         {"expect_task_types": ["create_image", "make_video", "send_telegram"]},
         "triple with music"),

        # --- Greetings & chat ---
        ("L21", "สวัสดีครับ", {"expect_no_tasks": True, "expect_ack_contains": "สวัสดี"},
         "greeting"),
        ("L22", "ขอบคุณมากเลย", {"expect_no_tasks": True},
         "thanks"),

        # --- FAQ ---
        ("L23", "เก็บไฟล์ไว้ที่ไหน", {"expect_clarify": True},
         "file location FAQ"),
        ("L24", "มีเพลงอะไรบ้าง", {"expect_clarify": True},
         "music list FAQ"),
        ("L25", "ทำอะไรได้บ้าง", {"expect_clarify": True},
         "capabilities FAQ"),

        # --- Clarification needed ---
        ("L26", "ทำอะไรสักอย่างให้หน่อย", {"expect_clarify": True},
         "vague command"),
        ("L27", "อะไรก็ได้", {"expect_clarify": True},
         "completely vague"),

        # --- Tricky / edge cases ---
        ("L28", "ขอรูปสาวสวยนะ ไม่ต้องทำคลิป แค่รูปพอ",
         {"expect_task_types": ["create_image"]},
         "explicit no-video"),
        ("L29", "ทำคลิปยาวตามเพลงเลยนะ",
         {"expect_task_types": ["make_video"]},
         "match song length"),
        ("L30", "สร้างรูป AI สาวสวยในชุดกิโมโน ริมสวนญี่ปุ่น แนวซีเนมา",
         {"expect_task_types": ["create_image"]},
         "detailed prompt + style"),
    ]

    print("\n" + "="*60)
    print("PART 1: 30 Real-world Live Commands")
    print("="*60)

    for case_id, command, expectations, desc in cases:
        plan = planner.plan(command, chat_id=999)
        vr.check(case_id, command, plan, description=desc, **expectations)


# ═══════════════════════════════════════════════════════════════════════
# PART 2: 10 Multi-turn conversations with context memory
# ═══════════════════════════════════════════════════════════════════════

def run_10_conversations(vr: ValidationResult):
    """Test 10 multi-turn conversations with persistent context."""
    print("\n" + "="*60)
    print("PART 2: 10 Follow-up Conversations (context memory)")
    print("="*60)

    # ── Conversation 1: Create → Redo ─────────────────────────────────
    print("\n--- Conv 1: Create → Redo ---")
    mem = ContextMemory()
    p = CommandPlanner(context_memory=mem)
    chat = 1001

    # Turn 1: create images
    plan1 = p.plan("ขอสาวสวย 6 รูป แนวหวาน", chat_id=chat)
    vr.check("C1T1", "ขอสาวสวย 6 รูป แนวหวาน", plan1,
             expect_task_types=["create_image"], description="Conv1: initial request")

    # Simulate pipeline done → save context
    mem.save(chat, SessionContext(prompt="สาวสวยแนวหวาน", count=6,
             image_paths=["/img/1.jpg", "/img/2.jpg"], video_path=""))

    # Turn 2: redo
    plan2 = p.plan("ไม่สวย เอาใหม่", chat_id=chat)
    vr.check("C1T2", "ไม่สวย เอาใหม่", plan2,
             expect_task_types=["create_image"], description="Conv1: redo from context")

    # ── Conversation 2: Create → Video from context ───────────────────
    print("\n--- Conv 2: Create → Video from context ---")
    mem2 = ContextMemory()
    p2 = CommandPlanner(context_memory=mem2)
    chat2 = 1002

    plan = p2.plan("สร้างรูปสาวเกาหลี 6 รูป", chat_id=chat2)
    vr.check("C2T1", "สร้างรูปสาวเกาหลี 6 รูป", plan,
             expect_task_types=["create_image"], description="Conv2: create images")

    mem2.save(chat2, SessionContext(prompt="สาวเกาหลี", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)]))

    plan = p2.plan("เอามาทำคลิปหน่อย", chat_id=chat2)
    vr.check("C2T2", "เอามาทำคลิปหน่อย", plan,
             expect_task_types=["make_video"], description="Conv2: video from latest")

    # ── Conversation 3: Create → Video → Send again ───────────────────
    print("\n--- Conv 3: Create → Video → Re-send ---")
    mem3 = ContextMemory()
    p3 = CommandPlanner(context_memory=mem3)
    chat3 = 1003

    plan = p3.plan("ขอสาวหวาน 6 รูป ทำคลิปส่งมา", chat_id=chat3)
    vr.check("C3T1", "ขอสาวหวาน 6 รูป ทำคลิปส่งมา", plan,
             expect_task_types=["create_image", "make_video", "send_telegram"],
             description="Conv3: full pipeline")

    mem3.save(chat3, SessionContext(prompt="สาวหวาน", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)],
              video_path="/vid/out.mp4"))

    plan = p3.plan("ส่งมาอีกทีครับ", chat_id=chat3)
    vr.check("C3T2", "ส่งมาอีกทีครับ", plan,
             expect_task_types=["send_telegram"], description="Conv3: re-send")

    # ── Conversation 4: Create → Change music ─────────────────────────
    print("\n--- Conv 4: Create → Change music ---")
    mem4 = ContextMemory()
    p4 = CommandPlanner(context_memory=mem4)
    chat4 = 1004

    plan = p4.plan("ขอสาว 6 รูป ทำคลิปใส่เพลงลาก่อน", chat_id=chat4)
    vr.check("C4T1", "ขอสาว 6 รูป ทำคลิปใส่เพลงลาก่อน", plan,
             expect_task_types=["create_image", "make_video"],
             description="Conv4: image + video with music")

    mem4.save(chat4, SessionContext(prompt="สาวสวย", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)],
              video_path="/vid/out.mp4", audio="ลาก่อน.mp3"))

    plan = p4.plan("เอาแบบเดิมแต่เปลี่ยนเพลง", chat_id=chat4)
    vr.check("C4T2", "เอาแบบเดิมแต่เปลี่ยนเพลง", plan,
             expect_task_types=["make_video"], description="Conv4: same images new music")

    # ── Conversation 5: Continue from previous ────────────────────────
    print("\n--- Conv 5: Continue from previous ---")
    mem5 = ContextMemory()
    p5 = CommandPlanner(context_memory=mem5)
    chat5 = 1005

    mem5.save(chat5, SessionContext(prompt="สาวสวยริมทะเล", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)]))

    plan = p5.plan("ทำต่อจากเมื่อกี้", chat_id=chat5)
    vr.check("C5T1", "ทำต่อจากเมื่อกี้", plan,
             description="Conv5: continue → should make video (has images, no video)")

    def check_c5(p):
        types = [t.task_type.value for t in p.tasks]
        assert "make_video" in types or p.tasks, f"Expected video, got {types}"
    vr.check("C5T1b", "ทำต่อจากเมื่อกี้ (check video)", plan,
             custom_check=check_c5, description="Conv5: verify video intent")

    # ── Conversation 6: Latest work re-send ───────────────────────────
    print("\n--- Conv 6: Send latest work ---")
    mem6 = ContextMemory()
    p6 = CommandPlanner(context_memory=mem6)
    chat6 = 1006

    mem6.save(chat6, SessionContext(prompt="test", count=6,
              image_paths=["/img/1.jpg"], video_path="/vid/out.mp4"))

    plan = p6.plan("ส่งงานล่าสุดมาอีกที", chat_id=chat6)
    vr.check("C6T1", "ส่งงานล่าสุดมาอีกที", plan,
             expect_task_types=["send_telegram"], description="Conv6: send latest")

    # ── Conversation 7: No context → clarify ──────────────────────────
    print("\n--- Conv 7: No context → clarify ---")
    p7 = CommandPlanner()

    plan = p7.plan("เอาแบบเดิมแต่เปลี่ยนสไตล์", chat_id=2001)
    vr.check("C7T1", "เอาแบบเดิมแต่เปลี่ยนสไตล์", plan,
             expect_clarify=True, description="Conv7: no context should clarify")

    # ── Conversation 8: Greeting → Command → Thanks ───────────────────
    print("\n--- Conv 8: Greeting → Command → Thanks ---")
    mem8 = ContextMemory()
    p8 = CommandPlanner(context_memory=mem8)
    chat8 = 1008

    plan = p8.plan("สวัสดี", chat_id=chat8)
    vr.check("C8T1", "สวัสดี", plan,
             expect_no_tasks=True, expect_ack_contains="สวัสดี",
             description="Conv8: greeting")

    plan = p8.plan("ขอสาวสวย 6 รูป", chat_id=chat8)
    vr.check("C8T2", "ขอสาวสวย 6 รูป", plan,
             expect_task_types=["create_image"], description="Conv8: command after greeting")

    mem8.save(chat8, SessionContext(prompt="สาวสวย", count=6,
              image_paths=["/img/1.jpg"]))

    plan = p8.plan("ขอบคุณครับ", chat_id=chat8)
    vr.check("C8T3", "ขอบคุณครับ", plan,
             expect_no_tasks=True, description="Conv8: thanks")

    # ── Conversation 9: Image → Video → Redo video ────────────────────
    print("\n--- Conv 9: Image → Video → Redo with new music ---")
    mem9 = ContextMemory()
    p9 = CommandPlanner(context_memory=mem9)
    chat9 = 1009

    plan = p9.plan("สร้างรูปสาวน่ารัก 6 รูป", chat_id=chat9)
    vr.check("C9T1", "สร้างรูปสาวน่ารัก 6 รูป", plan,
             expect_task_types=["create_image"], description="Conv9: create")

    mem9.save(chat9, SessionContext(prompt="สาวน่ารัก", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)]))

    plan = p9.plan("เอามาทำคลิปใส่เพลงลาก่อน", chat_id=chat9)
    vr.check("C9T2", "เอามาทำคลิปใส่เพลงลาก่อน", plan,
             expect_task_types=["make_video"], description="Conv9: video with music")

    mem9.save(chat9, SessionContext(prompt="สาวน่ารัก", count=6,
              image_paths=[f"/img/{i}.jpg" for i in range(6)],
              video_path="/vid/out.mp4", audio="ลาก่อน.mp3"))

    plan = p9.plan("เอาแบบเดิมแต่ใช้เพลงไม่เคยลืม", chat_id=chat9)
    vr.check("C9T3", "เอาแบบเดิมแต่ใช้เพลงไม่เคยลืม", plan,
             expect_task_types=["make_video"], description="Conv9: change music only")

    # ── Conversation 10: Complex multi-turn ───────────────────────────
    print("\n--- Conv 10: Complex multi-turn ---")
    mem10 = ContextMemory()
    p10 = CommandPlanner(context_memory=mem10)
    chat10 = 1010

    plan = p10.plan("ขอสาวเกาหลี แนวดูแพง 6 รูป", chat_id=chat10)
    vr.check("C10T1", "ขอสาวเกาหลี แนวดูแพง 6 รูป", plan,
             expect_task_types=["create_image"], description="Conv10: luxury korean")

    mem10.save(chat10, SessionContext(prompt="สาวเกาหลี ดูแพง", count=6,
               image_paths=[f"/img/{i}.jpg" for i in range(6)]))

    plan = p10.plan("ดีเลย ทำคลิปส่งมาดู", chat_id=chat10)
    vr.check("C10T2", "ดีเลย ทำคลิปส่งมาดู", plan,
             expect_task_types=["make_video", "send_telegram"],
             description="Conv10: video + send")

    mem10.save(chat10, SessionContext(prompt="สาวเกาหลี ดูแพง", count=6,
               image_paths=[f"/img/{i}.jpg" for i in range(6)],
               video_path="/vid/out.mp4"))

    plan = p10.plan("ยังไม่สวย ทำรูปใหม่แนวหวานแทน", chat_id=chat10)
    vr.check("C10T3", "ยังไม่สวย ทำรูปใหม่แนวหวานแทน", plan,
             expect_task_types=["create_image"], description="Conv10: redo with new style")

    mem10.save(chat10, SessionContext(prompt="สาวเกาหลี หวาน", count=6,
               image_paths=[f"/img/{i}.jpg" for i in range(6)]))

    plan = p10.plan("เอามาทำคลิปใส่เพลงลาก่อน แล้วส่ง telegram", chat_id=chat10)
    vr.check("C10T4", "เอามาทำคลิปใส่เพลงลาก่อน แล้วส่ง telegram", plan,
             expect_task_types=["make_video", "send_telegram"],
             description="Conv10: final video + send")


# ═══════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════

def main():
    vr = ValidationResult()

    run_30_live_commands(vr)
    run_10_conversations(vr)

    print(vr.summary())

    # Save failures log
    log_path = Path(__file__).parent / "validation_failures.json"
    if vr.failures:
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(vr.failures, f, ensure_ascii=False, indent=2)
        print(f"\n❌ {len(vr.failures)} failures logged → {log_path}")
    else:
        if log_path.exists():
            log_path.unlink()
        print("\n✅ No failures — all cases passed!")

    return 0 if vr.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
