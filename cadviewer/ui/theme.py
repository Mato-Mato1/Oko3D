"""Light and dark themes. "system" follows the operating system's colour scheme."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from cadviewer.ui.icons import set_icon_color

THEMES = ("system", "light", "dark")


def system_prefers_dark() -> bool:
    """True if the operating system uses a dark colour scheme."""
    hints = QGuiApplication.styleHints()
    try:
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5: guess from the default palette
        return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def resolve_dark(theme: str) -> bool:
    """Whether ``theme`` ("system", "light" or "dark") means dark right now."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return system_prefers_dark()


def _dark_palette() -> QPalette:
    p = QPalette()
    window, base, text = QColor(45, 47, 51), QColor(32, 34, 37), QColor(222, 224, 227)
    disabled = QColor(120, 123, 128)
    highlight = QColor(42, 130, 218)
    p.setColor(QPalette.ColorRole.Window, window)
    p.setColor(QPalette.ColorRole.WindowText, text)
    p.setColor(QPalette.ColorRole.Base, base)
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(40, 42, 46))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor(60, 63, 68))
    p.setColor(QPalette.ColorRole.ToolTipText, text)
    p.setColor(QPalette.ColorRole.PlaceholderText, disabled)
    p.setColor(QPalette.ColorRole.Text, text)
    p.setColor(QPalette.ColorRole.Button, QColor(55, 58, 63))
    p.setColor(QPalette.ColorRole.ButtonText, text)
    p.setColor(QPalette.ColorRole.BrightText, QColor(255, 90, 90))
    p.setColor(QPalette.ColorRole.Link, QColor(90, 160, 240))
    p.setColor(QPalette.ColorRole.Highlight, highlight)
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.ColorRole.Mid, QColor(70, 73, 78))
    p.setColor(QPalette.ColorRole.Dark, QColor(25, 26, 28))
    p.setColor(QPalette.ColorRole.Light, QColor(80, 83, 88))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    return p


def _light_palette() -> QPalette:
    p = QApplication.style().standardPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(243, 244, 246))
    p.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
    return p


def apply_theme(app: QApplication, theme: str) -> bool:
    """Apply the palette for ``theme`` and return True if it is dark."""
    hints = QGuiApplication.styleHints()
    # Tell Qt which scheme is wanted, so the Fusion style draws checkboxes, frames and
    # other outlines with enough contrast (Qt 6.8+; older versions ignore this).
    try:
        if theme in ("light", "dark"):
            hints.setColorScheme(Qt.ColorScheme.Dark if theme == "dark" else Qt.ColorScheme.Light)
        else:
            hints.unsetColorScheme()
    except AttributeError:
        pass
    dark = resolve_dark(theme)
    app.setStyle("Fusion")
    palette = _dark_palette() if dark else _light_palette()
    app.setPalette(palette)
    # Fusion draws checkbox frames in a darker shade of the window colour, which is
    # invisible on a dark background. Item views paint on Base, so a lighter Window
    # colour for them only makes the model tree's checkboxes visible.
    views = QPalette(palette)
    if dark:
        views.setColor(QPalette.ColorRole.Window, QColor(150, 154, 160))
    QApplication.setPalette(views, "QAbstractItemView")
    set_icon_color("#d6d8db" if dark else "#303438")
    return dark
