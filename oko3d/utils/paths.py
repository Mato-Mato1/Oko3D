"""Locations of program resources and of per-user data folders.

No folder is hard coded: per-user folders come from Qt's QStandardPaths, and program
resources are found relative to the package (or the PyInstaller bundle).
"""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    """True when running from a PyInstaller build."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Folder that contains ``assets/`` (project folder, or the bundle folder)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def assets_dir() -> Path:
    """The ``assets`` folder."""
    return resource_root() / "assets"


def icon_file(kind: str = "png") -> Path:
    """Path of the application icon (``ico``, ``icns``, ``png`` or ``svg``).

    Icon files that still have the program's earlier name (``cadviewer.*``) are used
    until ``tools/rename_icons.py`` has renamed them.
    """
    from oko3d.app_info import APP_ID, LEGACY_ICON_PREFIX

    folder = assets_dir() / "icon"
    path = folder / f"{APP_ID}.{kind}"
    legacy = folder / f"{LEGACY_ICON_PREFIX}.{kind}"
    return legacy if not path.exists() and legacy.exists() else path


def package_resources() -> Path:
    """Folder with the package's own resources (toolbar icons, translations)."""
    return Path(__file__).resolve().parents[1] / "resources"


def app_data_dir() -> Path:
    """Per-user writable folder for logs and other data (created if missing)."""
    from PySide6.QtCore import QStandardPaths

    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    if not location:  # pragma: no cover - very unusual systems
        from oko3d.app_info import APP_ID

        location = str(Path.home() / f".{APP_ID}")
    path = Path(location)
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_dir() -> Path:
    """Folder for log files (created if missing)."""
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
