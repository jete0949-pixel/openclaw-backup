from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from kola_multi_agent.core.chief import KolaChief
from kola_multi_agent.memory.store import MemoryStore
from kola_multi_agent.utils.logging_config import setup_logging
from kola_multi_agent.utils.paths import data_dir, project_root


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Kola Multi-Agent Runner")
    p.add_argument("command", nargs="+", help="Natural language command")
    p.add_argument("--telegram-target", default="7418073962", help="Telegram chat id")
    p.add_argument("--phase", type=int, default=2, help="Rollout phase (1-4)")
    return p


def main() -> None:
    load_dotenv()
    args = build_parser().parse_args()
    command = " ".join(args.command).strip()

    setup_logging(data_dir() / "kola.log")
    memory = MemoryStore(data_dir() / "memory.sqlite")
    chief = KolaChief(memory=memory, phase=args.phase)

    result = chief.execute(command, runtime_context={"telegram_target": args.telegram_target})

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
