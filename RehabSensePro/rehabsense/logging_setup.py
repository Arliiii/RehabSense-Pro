"""
Logging configuration: console + rotating log file (data/logs/rehabsense.log).

When something goes wrong on a Windows PC, the log file contains the full
error history (including tracebacks) even after the console window is closed.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from rehabsense.config import LOG_FILE, LOGS_DIR

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_HANDLER_NAME = "rehabsense-file"


def setup_logging(level: int = logging.INFO) -> None:
    """Idempotent: safe to call more than once (e.g. with --reload)."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("rehabsense")
    logger.setLevel(level)
    if any(getattr(h, "name", "") == _HANDLER_NAME for h in logger.handlers):
        return

    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3,
                                       encoding="utf-8", delay=True)
    file_handler.set_name(_HANDLER_NAME)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logger.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    logger.addHandler(console)
