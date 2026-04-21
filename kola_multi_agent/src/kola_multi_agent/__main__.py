"""Kola Multi-Agent — single entry point.

Usage:
    python -m kola_multi_agent          # starts Telegram bot (default)
    python -m kola_multi_agent --cli    # old CLI one-shot mode
"""
import sys

if __name__ == "__main__":
    if "--cli" in sys.argv:
        sys.argv.remove("--cli")
        from kola_multi_agent.app import main
    else:
        from kola_multi_agent.telegram_listener import main
    main()
