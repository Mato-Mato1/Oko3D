"""Logging to a rotating file in the user's app-data folder."""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

from cadviewer.app_info import APP_ID, APP_NAME, APP_VERSION

LOG_FILE_NAME = f"{APP_ID}.log"


def setup_logging(log_folder: Path, level: int = logging.INFO) -> Path:
    """Configure the root logger. Returns the log file path."""
    log_folder.mkdir(parents=True, exist_ok=True)
    log_file = log_folder / LOG_FILE_NAME
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if sys.stderr is not None:  # no console in windowed builds
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        console.setLevel(logging.WARNING)
        root.addHandler(console)
    logging.getLogger(__name__).info(
        "%s %s starting (Python %s) from %s",
        APP_NAME,
        APP_VERSION,
        sys.version.split()[0],
        Path(__file__).resolve().parents[2],
    )
    return log_file
