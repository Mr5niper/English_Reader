"""One rotating log file. The exe has no console, so this is where messages go."""
import logging
import logging.handlers

from . import config

_configured = False


def _configure() -> None:
    global _configured
    if _configured:
        return
    _configured = True
    root = logging.getLogger("english_reader")
    root.setLevel(logging.INFO)
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            config.LOG_FILE, maxBytes=1_000_000, backupCount=1,
            encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(handler)
    except Exception:
        # Never stop the program over a log file it cannot open.
        root.addHandler(logging.NullHandler())


def get(name: str) -> logging.Logger:
    _configure()
    return logging.getLogger("english_reader." + name)
