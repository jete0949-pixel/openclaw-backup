from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from kola_multi_agent.agents.base import BaseAgent
from kola_multi_agent.core.models import Task, TaskResult, TaskType
from kola_multi_agent.utils.paths import images_dir
from kola_multi_agent.utils.shell import run_command

CDP_PORT = 18800
_CDP_STARTUP_TIMEOUT = 30  # seconds to wait for browser to become ready
_DOWNLOAD_ATTEMPTS = 2
_DOWNLOAD_TIMEOUT_SEC = 90
_DOWNLOAD_RETRY_DELAY_SEC = 3

logger = logging.getLogger(__name__)


class ArtistAgent(BaseAgent):
    name = "artist"
    _DEFAULT_GENERATOR_STYLE = "Anime"

    def run(self, task: Task, context: dict) -> TaskResult:
        prompt = str(task.payload.get("prompt", "beautiful cinematic portrait"))
        count = int(task.payload.get("count", 6))
        count = max(1, min(count, 30))
        style_tags = task.payload.get("style_tags", [])
        style = self._resolve_generator_style(style_tags)

        logger.info("[TRACE][artist] run() prompt='%s' count=%d style=%s", prompt, count, style)

        # Try batch generation (perchance generates 6 images per batch)
        ok, paths_or_errors = self._generate_batch(prompt, count, style)
        if ok:
            logger.info("[TRACE][artist] batch OK: %d images", len(paths_or_errors))
            return TaskResult(
                task_type=TaskType.CREATE_IMAGE,
                success=True,
                data={"images": paths_or_errors, "errors": [], "prompt": prompt},
                message=f"generated {len(paths_or_errors)} images",
            )

        # Batch failed — report failure honestly (no fake placeholders)
        logger.error("[TRACE][artist] batch FAILED: %s", paths_or_errors)
        return TaskResult(
            task_type=TaskType.CREATE_IMAGE,
            success=False,
            data={"images": [], "errors": paths_or_errors, "prompt": prompt},
            message=f"image generation failed: {paths_or_errors}",
        )

    @classmethod
    def _resolve_generator_style(cls, style_tags: object) -> str:
        """Map planner style tags to supported generator styles."""
        if not isinstance(style_tags, list) or not style_tags:
            return cls._DEFAULT_GENERATOR_STYLE

        normalized = [str(tag).strip().lower() for tag in style_tags if str(tag).strip()]
        if any(tag in ("nsfw",) for tag in normalized):
            return "NSFW"
        if any(tag in ("bright",) for tag in normalized):
            return "Bright"
        if any(tag in ("anime",) for tag in normalized):
            return "Anime"
        return cls._DEFAULT_GENERATOR_STYLE

    @staticmethod
    def _check_cdp_port() -> bool:
        """Return True if CDP port is accepting connections."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        try:
            sock.connect(("127.0.0.1", CDP_PORT))
            return True
        except (ConnectionRefusedError, OSError):
            return False
        finally:
            sock.close()

    def _ensure_cdp_browser(self) -> tuple[bool, str]:
        """Check CDP browser health; auto-start Chrome directly if down.

        Returns (True, "") on success, or (False, error_message) on failure.
        """
        if self._check_cdp_port():
            logger.info("[artist] CDP browser healthy on port %d", CDP_PORT)
            return True, ""

        logger.warning("[artist] CDP port %d unreachable — launching Chrome", CDP_PORT)

        chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        if not os.path.isfile(chrome_path):
            msg = (
                f"CDP browser not running on port {CDP_PORT} and Chrome not found at "
                f"{chrome_path!r}. Start Chrome manually with --remote-debugging-port={CDP_PORT}"
            )
            logger.error("[artist] %s", msg)
            return False, msg

        profile_dir = str(Path.home() / ".openclaw" / "browser-profile")
        try:
            subprocess.Popen(
                [
                    chrome_path,
                    f"--remote-debugging-port={CDP_PORT}",
                    f"--user-data-dir={profile_dir}",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )
            logger.info("[artist] Chrome launched, waiting for port %d", CDP_PORT)
        except Exception as exc:  # noqa: BLE001
            msg = f"Failed to launch Chrome: {exc}"
            logger.error("[artist] %s", msg)
            return False, msg

        # Poll until the port opens or timeout
        deadline = time.monotonic() + _CDP_STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self._check_cdp_port():
                logger.info("[artist] CDP browser is now ready on port %d", CDP_PORT)
                return True, ""
            time.sleep(1)

        msg = (
            f"CDP browser failed to start on port {CDP_PORT} within "
            f"{_CDP_STARTUP_TIMEOUT}s. Ensure Chrome can open with "
            f"--remote-debugging-port={CDP_PORT}"
        )
        logger.error("[artist] %s", msg)
        return False, msg

    def _generate_batch(self, prompt: str, count: int, style: str) -> tuple[bool, list[str]]:
        """Generate images via Perchance and download all from embed iframes."""
        # ── Pre-flight: ensure CDP browser is reachable ──────────────
        cdp_ok, cdp_err = self._ensure_cdp_browser()
        if not cdp_ok:
            return False, [cdp_err]

        # Translate Thai prompt to English for Perchance (LLM-powered + dict fallback)
        from kola_multi_agent.agents.translator_agent import get_translator
        en_prompt = get_translator().translate(prompt)
        logger.info("[artist] Prompt translation: '%s' -> '%s'", prompt, en_prompt)

        openclaw_root = Path(__file__).resolve().parents[5]
        workspace_dir = openclaw_root / "workspace"

        generate_script = workspace_dir / "beautiful-generate.js"
        wait_script = workspace_dir / "wait-screenshot.js"
        download_script = workspace_dir / "download-all-images.js"

        if not (generate_script.exists() and download_script.exists()):
            logger.error("[TRACE][artist] Scripts not found: gen=%s dl=%s", generate_script, download_script)
            return False, ["generation scripts not found"]

        logger.info("[TRACE][artist] Scripts OK: gen=%s dl=%s", generate_script, download_script)

        out_dir = images_dir()
        before_snapshot = self._snapshot_ai_images(out_dir)

        # Step 1: Trigger image generation on perchance
        logger.info("[artist] Step 1: Generating images with prompt: %s (style=%s)", en_prompt, style)
        gen = run_command(
            ["node", str(generate_script), en_prompt, style],
            cwd=openclaw_root,
            timeout=120,
        )
        if gen.code != 0:
            logger.error("[artist] Generate failed: %s", gen.stderr[:300])
            return False, [f"generate failed: {gen.stderr[:200]}"]
        logger.info("[artist] Generate OK: %s", gen.stdout[:200])

        # Step 2: Wait for generation to complete
        logger.info("[artist] Step 2: Waiting 90s for generation...")
        if wait_script.exists():
            wait = run_command(
                ["node", str(wait_script), "90"],
                cwd=openclaw_root,
                timeout=150,
            )
            if wait.code != 0:
                logger.warning("Wait script failed, proceeding anyway: %s", wait.stderr[:200])

        # Step 3: Download all images from embed iframes
        logger.info("[artist] Step 3: Downloading images from embed iframes (with retries)...")
        saved_paths: list[str] = []
        last_stdout = ""
        download_errors: list[str] = []

        for attempt in range(1, _DOWNLOAD_ATTEMPTS + 1):
            logger.info("[artist] Download attempt %d/%d", attempt, _DOWNLOAD_ATTEMPTS)
            try:
                dl = run_command(
                    ["node", str(download_script), str(out_dir)],
                    cwd=openclaw_root,
                    timeout=_DOWNLOAD_TIMEOUT_SEC,
                )
                last_stdout = dl.stdout

                if dl.code == 0:
                    saved_paths = self._extract_download_paths(dl.stdout, out_dir)
                    if not saved_paths:
                        # Fallback when JSON is malformed/missing: use newly created or updated ai-image files.
                        saved_paths = self._find_new_or_updated_ai_images(out_dir, before_snapshot)
                        if saved_paths:
                            logger.warning(
                                "[artist] Download fallback used: recovered %d image(s) from filesystem snapshot",
                                len(saved_paths),
                            )

                    if saved_paths:
                        break

                    download_errors.append(
                        f"attempt {attempt}: no images extracted from download output"
                    )
                else:
                    msg = (dl.stderr or dl.stdout or "download command failed")[:200]
                    download_errors.append(f"attempt {attempt}: {msg}")
                    logger.warning("[artist] Download attempt %d failed: %s", attempt, msg)

            except subprocess.TimeoutExpired:
                msg = f"attempt {attempt}: download timed out after {_DOWNLOAD_TIMEOUT_SEC}s"
                download_errors.append(msg)
                logger.warning("[artist] %s", msg)
            except Exception as exc:  # noqa: BLE001
                msg = f"attempt {attempt}: download error: {exc}"
                download_errors.append(msg)
                logger.warning("[artist] %s", msg)

            if attempt < _DOWNLOAD_ATTEMPTS:
                self._ensure_cdp_browser()
                time.sleep(_DOWNLOAD_RETRY_DELAY_SEC)

        if last_stdout:
            logger.info("[artist] Download output: %s", last_stdout[:300])

        if not saved_paths:
            if not download_errors:
                download_errors = ["no images extracted from download output"]
            return False, download_errors

        # Rename to unique timestamped filenames to prevent overwrites
        saved_paths = self._rename_to_unique(saved_paths)

        # Limit to requested count
        saved_paths = saved_paths[:count]
        return True, saved_paths

    def _snapshot_ai_images(self, out_dir: Path) -> dict[str, float]:
        """Capture existing ai-image files and their mtime for fallback diffing."""
        snapshot: dict[str, float] = {}
        for pattern in ("ai-image-*.jpg", "ai-image-*.jpeg", "ai-image-*.png", "ai-image-*.webp"):
            for p in out_dir.glob(pattern):
                try:
                    snapshot[str(p.resolve())] = p.stat().st_mtime
                except OSError:
                    continue
        return snapshot

    def _find_new_or_updated_ai_images(self, out_dir: Path, before_snapshot: dict[str, float]) -> list[str]:
        """Return ai-image files that are newly created or updated since the snapshot."""
        candidates: list[Path] = []
        for pattern in ("ai-image-*.jpg", "ai-image-*.jpeg", "ai-image-*.png", "ai-image-*.webp"):
            candidates.extend(list(out_dir.glob(pattern)))

        fresh: list[Path] = []
        for p in candidates:
            try:
                key = str(p.resolve())
                current_mtime = p.stat().st_mtime
            except OSError:
                continue

            prev_mtime = before_snapshot.get(key)
            if prev_mtime is None or current_mtime > (prev_mtime + 0.5):
                fresh.append(p)

        fresh_sorted = sorted(fresh, key=lambda item: item.stat().st_mtime)
        return [str(p) for p in fresh_sorted]

    def _extract_download_paths(self, output: str, out_dir: Path) -> list[str]:
        """Parse download-all-images.js JSON output to get saved file paths."""
        for line in reversed(output.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                    paths = data.get("saved", [])
                    if paths:
                        return [p for p in paths if Path(p).exists()]
                except json.JSONDecodeError:
                    pass

        # Fallback: scan directory for ai-image-* files (any format)
        found = sorted(
            [p for ext in ("*.jpg", "*.png", "*.webp", "*.jpeg")
             for p in out_dir.glob(f"ai-image-*{ext[1:]}")],
            key=lambda p: p.name,
        )
        if found:
            return [str(p) for p in found]
        return []

    def _rename_to_unique(self, paths: list[str]) -> list[str]:
        """Rename downloaded files to unique timestamped names to avoid overwrites."""
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        renamed = []
        for idx, p in enumerate(paths, 1):
            src = Path(p)
            if not src.exists():
                continue
            new_name = f"{ts}-kola-{idx:02d}{src.suffix}"
            dest = src.parent / new_name
            src.rename(dest)
            renamed.append(str(dest))
            logger.debug("[artist] Renamed %s -> %s", src.name, new_name)
        return renamed

    def _create_placeholder(self, prompt: str, index: int) -> Path:
        out_dir = images_dir()
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        out_file = out_dir / f"{ts}-fallback-{index:02d}.png"

        img = Image.new("RGB", (1024, 1024), color=(32, 38, 51))
        draw = ImageDraw.Draw(img)
        lines = [
            "Kola Artist Fallback",
            f"Prompt: {prompt[:120]}",
            "Reason: browser pipeline unavailable",
        ]
        y = 60
        for line in lines:
            draw.text((40, y), line, fill=(230, 230, 240))
            y += 42
        img.save(out_file)
        logger.warning("Fallback image created: %s", out_file)
        return out_file
