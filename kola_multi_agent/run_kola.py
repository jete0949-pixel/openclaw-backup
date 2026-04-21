from __future__ import annotations

import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root / "src"))

    from kola_multi_agent.app import main as app_main

    app_main()


if __name__ == "__main__":
    main()
