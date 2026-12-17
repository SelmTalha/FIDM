"""Application-wide logging configuration.

Logs go to a rotating file in the data folder and to stderr. Every module
gets its logger with ``logging.getLogger(__name__)``.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)-7s [%(threadName)s] %(name)s: %(message)s"
_FILE_HANDLER_NAME = "fidm-file"
_CONSOLE_HANDLER_NAME = "fidm-console"


def configure_logging(log_dir: Path, level: str = "INFO", file_name: str = "fidm.log",
                      console: bool = True) -> Path:
    """Install FIDM's handlers on the root logger and return the log file path.

    Safe to call more than once: existing FIDM handlers are replaced rather
    than duplicated.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / file_name

    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() in (_FILE_HANDLER_NAME, _CONSOLE_HANDLER_NAME):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(LOG_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.set_name(_FILE_HANDLER_NAME)
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler(sys.stderr)
        stream.set_name(_CONSOLE_HANDLER_NAME)
        stream.setFormatter(formatter)
        root.addHandler(stream)

    set_log_level(level)
    return log_file


def set_log_level(level: str) -> None:
    logging.getLogger().setLevel(getattr(logging, level.upper(), logging.INFO))
