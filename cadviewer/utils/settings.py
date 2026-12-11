"""Typed access to the user's settings, stored with QSettings in the OS standard place."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings

from cadviewer.core.io.base import ImportOptions

MAX_RECENT = 10

DEFAULTS: dict[str, Any] = {
    "ui/theme": "system",  # system | light | dark
    "ui/language": "system",  # "system", "en", "de" or "sl"
    "view/mouse_preset": "left_rotate",  # see MOUSE_PRESETS in ui.viewer
    "view/default_projection": "orthographic",
    "view/display_mode": "shaded_edges",
    "import/tessellation_quality": "normal",  # coarse | normal | fine
    "units/length": "mm",
    "units/decimals": 3,
}

TESSELLATION_QUALITY = {
    # relative chord tolerance, angular tolerance (rad)
    "coarse": (0.003, 0.5),
    "normal": (0.001, 0.35),
    "fine": (0.0003, 0.2),
}


class Settings:
    """Thin wrapper around QSettings with defaults and typed getters."""

    def __init__(self, qsettings: QSettings | None = None) -> None:
        self.q = qsettings or QSettings()

    def get(self, key: str, default: Any = None) -> Any:
        """Read a value; falls back to :data:`DEFAULTS`, then ``default``."""
        fallback = DEFAULTS.get(key, default)
        value = self.q.value(key, fallback)
        if isinstance(fallback, bool) and isinstance(value, str):
            return value.lower() in ("1", "true", "yes")
        if isinstance(fallback, int) and not isinstance(fallback, bool):
            try:
                return int(value)
            except (TypeError, ValueError):
                return fallback
        if isinstance(fallback, float):
            try:
                return float(value)
            except (TypeError, ValueError):
                return fallback
        return value

    def set(self, key: str, value: Any) -> None:
        """Store a value."""
        self.q.setValue(key, value)

    def sync(self) -> None:
        """Write pending changes to disk."""
        self.q.sync()

    # -- recent files ------------------------------------------------------------------
    def recent_files(self) -> list[str]:
        """Most recently opened files, newest first (only files that still exist)."""
        value = self.q.value("recent_files", [])
        if isinstance(value, str):
            value = [value]
        return [v for v in (value or []) if v and Path(v).exists()][:MAX_RECENT]

    def add_recent_file(self, path: Path) -> None:
        """Put ``path`` at the top of the recent files list."""
        p = str(Path(path).resolve())
        files = [f for f in self.recent_files() if f != p]
        files.insert(0, p)
        self.q.setValue("recent_files", files[:MAX_RECENT])

    def clear_recent_files(self) -> None:
        """Empty the recent files list."""
        self.q.setValue("recent_files", [])

    # -- derived settings -----------------------------------------------------------------
    def import_options(self) -> ImportOptions:
        """Import options from the tessellation quality setting."""
        quality = self.get("import/tessellation_quality")
        linear, angular = TESSELLATION_QUALITY.get(quality, TESSELLATION_QUALITY["normal"])
        return ImportOptions(linear_deflection=linear, angular_deflection=angular)
