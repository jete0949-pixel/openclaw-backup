import logging
from pathlib import Path


class KolaFormatter(logging.Formatter):
    """Readable log format: [OK] / [ERROR] / [BLOCKED] prefix based on level + message."""

    TAG_MAP = {
        logging.DEBUG:    "[DEBUG]",
        logging.INFO:     "[OK]",
        logging.WARNING:  "[BLOCKED]",
        logging.ERROR:    "[ERROR]",
        logging.CRITICAL: "[ERROR]",
    }

    def format(self, record: logging.LogRecord) -> str:
        tag = self.TAG_MAP.get(record.levelno, "[INFO]")
        # Allow explicit override via record.tag attribute
        if hasattr(record, "tag"):
            tag = record.tag  # type: ignore[attr-defined]
        ts = self.formatTime(record, "%Y-%m-%d %H:%M:%S")
        return f"{ts} {tag} {record.name} | {record.getMessage()}"


def setup_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = KolaFormatter()
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[file_handler, stream_handler])
