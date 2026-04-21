from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from kola_multi_agent.agents.base import BaseAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.utils.paths import captions_dir

logger = logging.getLogger(__name__)


class WriterAgent(BaseAgent):
    name = "writer"

    def run(self, task: Task, context: dict) -> TaskResult:
        style = str(task.payload.get("style", "social"))
        prompt = str(context.get("prompt", "content"))
        platform_tags = self._platform_tags(prompt)

        if style == "informative":
            title = f"อัปเดตคอนเทนต์: {prompt[:45]}"
            caption = (
                "สรุปประเด็นสำคัญของงานชิ้นนี้ให้ครบในโพสต์เดียว พร้อมแนวทางนำไปใช้งานต่อ "
                "ถ้าชอบสไตล์นี้ เดี๋ยวรอบถัดไปทำเป็นซีรีส์ให้ต่อเนื่อง"
            )
            hashtags = ["#ContentUpdate", "#SocialMediaTips", "#CreatorWorkflow", "#AIContent"]
        elif style == "storytelling":
            title = f"เบื้องหลังงานนี้: {prompt[:45]}"
            caption = (
                "ไอเดียนี้เริ่มจากคอนเซปต์เล็กๆ แล้วค่อยต่อยอดจนเป็นชิ้นงานที่พร้อมโพสต์จริง "
                "ถ้าอยากดู process แบบละเอียด บอกไว้ใต้โพสต์ได้เลย"
            )
            hashtags = ["#BehindTheScenes", "#CreativeProcess", "#StoryDriven", "#ContentCreator"]
        elif style == "engagement":
            title = f"ช่วยเลือกให้หน่อย: {prompt[:45]}"
            caption = (
                "ถ้าให้เลือกโทนต่อไปสำหรับคอนเทนต์นี้ คุณอยากเห็นแบบไหนมากที่สุด "
                "คอมเมนต์คำตอบไว้ได้เลย เดี๋ยวทำเวอร์ชันตามเสียงโหวต"
            )
            hashtags = ["#ชวนคุย", "#คอมเมนต์หน่อย", "#CommunityPost", "#Engagement"]
        else:
            title = f"ผลงานใหม่: {prompt[:50]}"
            caption = (
                "คอนเทนต์ใหม่พร้อมเสิร์ฟ งานภาพและสตอรี่ถูกออกแบบให้ใช้งานได้ทันที "
                "บอกได้เลยว่าต้องการโทนไหน เดี๋ยวจัดให้ครบ"
            )
            hashtags = ["#คอนเทนต์", "#AIcreator", "#digitalcontent", "#socialmedia"]

        hashtags = hashtags + platform_tags

        seo_description = (
            f"โซเชียลโพสต์เกี่ยวกับ {prompt[:80]} พร้อม title caption hashtag และคำอธิบายที่เหมาะกับหลายแพลตฟอร์ม"
        )

        # Save caption to file
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        caption_file = captions_dir() / f"{ts}-caption.txt"
        lines = [
            f"Title: {title}",
            "",
            caption,
            "",
            " ".join(hashtags),
            "",
            f"SEO: {seo_description}",
        ]
        caption_file.write_text("\n".join(lines), encoding="utf-8")
        logger.info("Caption saved: %s", caption_file)

        data = {
            "title": title,
            "caption": caption,
            "hashtags": hashtags,
            "seo_description": seo_description,
            "caption_file": str(caption_file),
        }
        return TaskResult(
            task_type=TaskType.WRITE_TEXT,
            success=True,
            data=data,
            message="text package generated",
        )

    def _platform_tags(self, prompt: str) -> list[str]:
        lowered = prompt.lower()
        tags: list[str] = []
        if "tiktok" in lowered or "ติ๊กต" in lowered:
            tags.append("#TikTokTH")
        if "youtube" in lowered or "ยูทูป" in lowered:
            tags.append("#YouTubeShorts")
        if "facebook" in lowered or "เฟส" in lowered or "เพจ" in lowered:
            tags.append("#FacebookPage")
        return tags
