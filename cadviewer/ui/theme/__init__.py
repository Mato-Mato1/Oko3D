"""The central theme: design tokens, generated stylesheet, font and icons.

``apply_theme(app, "system" | "light" | "dark")`` sets everything up; widgets read the
current palette with :func:`palette` and the sizes from :data:`METRICS`.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from cadviewer.ui.theme.fonts import ui_font
from cadviewer.ui.theme.icons import icon, set_icon_colors
from cadviewer.ui.theme.qss import build_stylesheet
from cadviewer.ui.theme.tokens import DARK, LIGHT, METRICS, Metrics, Palette, hex_to_rgb

log = logging.getLogger(__name__)

THEMES = ("system", "light", "dark")

_current: Palette = DARK

__all__ = [
    "THEMES",
    "METRICS",
    "Metrics",
    "Palette",
    "apply_theme",
    "hex_to_rgb",
    "icon",
    "is_dark",
    "palette",
    "resolve_dark",
    "set_native_title_bar",
    "system_prefers_dark",
    "ui_font",
]


def system_prefers_dark() -> bool:
    """True if the operating system uses a dark colour scheme (dark if it has no preference)."""
    hints = QGuiApplication.styleHints()
    try:
        scheme = hints.colorScheme()
    except AttributeError:  # Qt < 6.5: guess from the default palette
        return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return scheme != Qt.ColorScheme.Light


def resolve_dark(theme: str) -> bool:
    """Whether ``theme`` ("system", "light" or "dark") means dark right now."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return system_prefers_dark()


def palette() -> Palette:
    """The colours of the current theme."""
    return _current


def is_dark() -> bool:
    """True if the current theme is dark."""
    return _current.dark


def qcolor(value: str) -> QColor:
    """A colour as a QColor: a token name of the current palette (``"accent"``),
    ``#RRGGBB`` or ``rgba(r, g, b, a)``."""
    if not value.startswith(("#", "rgb")):
        value = getattr(palette(), value)
    if value.startswith("rgba"):
        parts = [float(x) for x in value[value.index("(") + 1 : value.index(")")].split(",")]
        c = QColor(int(parts[0]), int(parts[1]), int(parts[2]))
        c.setAlphaF(parts[3])
        return c
    return QColor(value)


def _qt_palette(p: Palette) -> QPalette:
    """A QPalette matching the tokens (for widgets and styles that ignore the stylesheet)."""
    q = QPalette()
    roles = {
        QPalette.ColorRole.Window: p.surface,
        QPalette.ColorRole.WindowText: p.text,
        QPalette.ColorRole.Base: p.raised,
        QPalette.ColorRole.AlternateBase: p.surface,
        QPalette.ColorRole.ToolTipBase: p.raised,
        QPalette.ColorRole.ToolTipText: p.text,
        QPalette.ColorRole.PlaceholderText: p.text2,
        QPalette.ColorRole.Text: p.text,
        QPalette.ColorRole.Button: p.raised,
        QPalette.ColorRole.ButtonText: p.text,
        QPalette.ColorRole.BrightText: p.danger,
        QPalette.ColorRole.Link: p.accent,
        QPalette.ColorRole.Highlight: p.accent,
        QPalette.ColorRole.HighlightedText: p.on_accent,
        QPalette.ColorRole.Mid: p.border,
        QPalette.ColorRole.Midlight: p.hover,
        QPalette.ColorRole.Dark: p.bg,
        QPalette.ColorRole.Light: p.hover,
        QPalette.ColorRole.Shadow: p.bg,
    }
    for role, value in roles.items():
        q.setColor(role, qcolor(value))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        q.setColor(QPalette.ColorGroup.Disabled, role, qcolor(p.text_disabled))
    return q


def apply_theme(app: QApplication, theme: str) -> bool:
    """Apply palette, font, icons and stylesheet for ``theme``. Returns True if dark."""
    global _current
    hints = QGuiApplication.styleHints()
    try:
        if theme in ("light", "dark"):
            hints.setColorScheme(Qt.ColorScheme.Dark if theme == "dark" else Qt.ColorScheme.Light)
        else:
            hints.unsetColorScheme()
    except AttributeError:
        pass
    dark = resolve_dark(theme)
    _current = DARK if dark else LIGHT
    p = _current
    app.setStyle("Fusion")
    app.setPalette(_qt_palette(p))
    app.setFont(ui_font())
    set_icon_colors(normal=p.icon, active=p.text, checked=p.accent, disabled=p.text_disabled)
    from cadviewer.utils.paths import app_data_dir

    app.setStyleSheet(build_stylesheet(p, METRICS, app_data_dir() / "theme-cache"))
    for window in app.topLevelWidgets():
        set_native_title_bar(window, dark)
    return dark


def set_native_title_bar(window: QWidget, dark: bool) -> None:
    """Ask Windows 10/11 to draw the window's title bar dark (no effect elsewhere)."""
    if sys.platform != "win32" or not window.isWindow():
        return
    try:
        import ctypes

        hwnd = int(window.winId())
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, then old Windows 10)
            if (
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
                == 0
            ):
                break
    except Exception as exc:  # pragma: no cover - Windows only
        log.debug("Dark title bar not available: %s", exc)


def rgb(token: str) -> tuple[float, float, float]:
    """A palette colour (``#RRGGBB``) as an (r, g, b) tuple in 0..1 for the 3D view."""
    return hex_to_rgb(token)


DARK_PALETTE, LIGHT_PALETTE = DARK, LIGHT
