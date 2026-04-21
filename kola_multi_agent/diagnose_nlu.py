"""Diagnose planner_v2 output for the 9 test commands."""
import sys; sys.path.insert(0, "src")
from kola_multi_agent.core.planner_v2 import CommandPlanner
from kola_multi_agent.core.context_memory import ContextMemory

cm = ContextMemory()
p = CommandPlanner(context_memory=cm)

tests = [
    "สร้างภาพสาวสวย 6 รูป",
    "ขอสาวหวาน ๆ ดูแพง 4 รูป",
    "เอาแบบเดิม แต่เปลี่ยนเพลง",
    "เมื่อกี้ยังไม่สวย เอาใหม่",
    "ส่งงานล่าสุดมาอีกที",
    "ใช้เพลงที่ไม่มีชื่อ xyz123",
    "ทำคลิปจากรูปที่ไม่มีอยู่",
    "แต่งเพลงลูกทุ่งชื่อ คิดถึงบ้าน",
    "สร้างรูป ทำคลิป ส่งให้ดู",
]
for i, t in enumerate(tests, 1):
    plan = p.plan(t, chat_id=999)
    ack = plan.acknowledgment[:60] if plan.acknowledgment else "NONE"
    cla = plan.clarification[:80] if plan.clarification else "NONE"
    print(f"{i}. [{t}]")
    print(f"   ack: {ack}")
    print(f"   clarify: {cla}")
    for x in plan.tasks:
        prompt = x.prompt[:40] if x.prompt else "NONE"
        print(f"   -> intent={x.intent} prompt={prompt} count={x.count} ctx={x.use_context} audio={x.audio_hint or 'NONE'} styles={x.style_tags}")
    if not plan.tasks:
        print("   -> NO TASKS")
    print()
