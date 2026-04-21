# Changelog — Kola Multi-Agent System

## v1.0.0-phase1-stable (2026-04-18)

### Phase 1: Core Content Pipeline

**Agents**
- ArtistAgent: Perchance browser generation + Pillow fallback
- EditorAgent: MoviePy v2 slideshow video from images
- WriterAgent: Thai caption/title/hashtags/SEO (social, informative, storytelling, engagement)
- PublisherAgent: Dry-run payload preparation + live Telegram send

**Core**
- CommandPlanner: Thai NLP intent parsing → structured `ParsedIntent`
- KolaChief: Orchestrator with retry logic (max 2 attempts per task)
- PhasePolicy: Task gating per phase (Phase 1 blocks PUBLISH)
- Pipeline: `สร้างภาพ → ทำคลิป → เขียนแคปชั่น` in single command

**Memory**
- SQLite store: history, assets, preferences
- Retrieval: `latest_file`, `latest_by_tag`, `latest_by_project`
- Auto-migrate columns for existing databases

**Logging**
- `[OK]` / `[ERROR]` / `[BLOCKED]` format via KolaFormatter

**Tests**
- `test_smoke.py`: 10 assertions — unit-level validation
- `test_acceptance.py`: 49 assertions — end-to-end user simulation

---

## v1.1.0-phase2a (in progress)

### Phase 2A: Manual Publish System
- Modular platform adapters: Facebook, TikTok, YouTube Shorts
- Publish result logging to memory
- Phase 2 policy unlock for PUBLISH task
