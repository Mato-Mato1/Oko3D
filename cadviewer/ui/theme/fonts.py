"""The interface font: Segoe UI Variable on Windows, the system font (SF Pro) on macOS,
Inter (bundled, SIL Open Font License) on Linux and wherever the others are missing."""

from __future__ import annotations

import logging
import sys
from functools import lru_cache

from PySide6.QtGui import QFont, QFontDatabase

from cadviewer.ui.theme.tokens import METRICS
from cadviewer.utils.paths import assets_dir

log = logging.getLogger(__name__)

BUNDLED = ("Inter-Regular.ttf", "Inter-SemiBold.ttf")


@lru_cache(maxsize=1)
def load_bundled_fonts() -> bool:
    """Register the bundled Inter font with Qt (once). True if it is available."""
    ok = False
    for name in BUNDLED:
        path = assets_dir() / "fonts" / name
        if path.exists() and QFontDatabase.addApplicationFont(str(path)) >= 0:
            ok = True
        elif path.exists():
            log.warning("Could not load font %s", path)
    return ok


@lru_cache(maxsize=1)
def ui_families() -> tuple[str, ...]:
    """Font families in order of preference for this platform."""
    load_bundled_fonts()
    available = set(QFontDatabase.families())
    if sys.platform == "win32":
        wanted = ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Inter"]
    elif sys.platform == "darwin":
        wanted = [QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family(), "Inter"]
    else:
        wanted = ["Inter", "Cantarell", "Noto Sans", "DejaVu Sans"]
    families = [f for f in wanted if f in available or f.startswith(".")]
    return tuple(families or [QFont().family()])


def ui_font(size: int = METRICS.font_body, semibold: bool = False) -> QFont:
    """The interface font at ``size`` logical pixels."""
    font = QFont()
    font.setFamilies(list(ui_families()))
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold if semibold else QFont.Weight.Normal)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def qss_family() -> str:
    """The font families as a stylesheet value."""
    return ", ".join(f'"{f}"' for f in ui_families())
