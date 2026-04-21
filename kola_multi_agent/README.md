Kola Multi-Agent (Python)

Overview
- Kola (Chief Agent): receives command, plans tasks, routes to specialist agents, combines output.
- Artist Agent: generates image files and stores in content/images.
- Editor Agent: makes videos from images and stores in content/videos.
- Writer Agent: writes caption, title, hashtags, SEO description.
- Publisher Agent: prepares publishing payload for Facebook, TikTok, YouTube and can run Telegram publish as a ready path.
- Memory System: saves command history, user style preferences, and asset records.

Project Structure
- src/kola_multi_agent/agents
- src/kola_multi_agent/core
- src/kola_multi_agent/memory
- src/kola_multi_agent/utils
- content/images
- content/videos
- data

Quick Start
1) Install dependencies
   pip install -r requirements.txt

2) Run commands
   python run_kola.py "สร้างภาพรถซิ่ง 10 รูป"
   python run_kola.py "เอาภาพล่าสุดมาทำคลิปลงติ๊กตอก"
   python run_kola.py "เขียนแคปชั่นสำหรับโพสต์โซเชียล"
   python run_kola.py "โพสต์คลิปล่าสุดลง Facebook TikTok YouTube"

Phased Rollout
- Phase 1 (default): create image, store files, make video, write social caption
- Phase 2: enable auto-publish and scheduling workflows
- Phase 3: multi-agent collaboration and analytics loops
- Phase 4: full autonomous business workflows

Phase examples
- Phase 1 pipeline command:
   python run_kola.py "สร้างภาพรถซิ่ง 5 รูป แล้วทำคอนเทนต์ตั้งแต่สร้างภาพ"
- Phase 2 publish command:
   python run_kola.py --phase 2 "โพสต์คลิปล่าสุดลง Facebook TikTok YouTube"

Notes
- Artist Agent is integrated with existing OpenClaw workspace scripts for immediate real-world use.
- If browser/gateway is unstable, artist agent falls back to simple placeholder image generation so pipeline does not stop.
- Publisher Agent starts with prepared connectors and dry-run payloads for Facebook/TikTok/YouTube; Telegram publish path is runnable now.
