"""The tool rail: a slim vertical strip of icon buttons on the left edge.

Clicking an icon opens its panel; clicking the active icon again closes it. The active
icon gets an accent bar, and a small dot marks a tool that is still in effect while its
panel is closed (for example section planes that are switched on).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget

from cadviewer.ui.theme import METRICS, icon, palette, qcolor


class RailButton(QToolButton):
    """Icon button of the rail with an accent indicator and an optional status dot."""

    def __init__(self, key: str, role: str, tooltip: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self.role = role
        self.badge = False
        self.setProperty("kind", "rail")
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        self.setFixedSize(40, 40)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.refresh_icon()

    def refresh_icon(self) -> None:
        """Re-create the icon in the current theme colours."""
        self.setIcon(icon(self.role))

    def set_badge(self, on: bool) -> None:
        """Show or hide the small status dot."""
        if on != self.badge:
            self.badge = on
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        p = palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.isChecked():
            painter.setBrush(qcolor(p.accent_indicator))
            painter.drawRoundedRect(QRectF(0, 10, 3, self.height() - 20), 1.5, 1.5)
        if self.badge:
            painter.setBrush(qcolor(p.measure))
            painter.drawEllipse(QRectF(self.width() - 12, 7, 6, 6))
        painter.end()


class ToolRail(QWidget):
    """Vertical icon strip.

    Signals:
        activated(str): an icon was clicked (the key of its tool).
    """

    activated = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Rail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(METRICS.rail_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 8, 4, 8)
        self._layout.setSpacing(4)
        self._top = QVBoxLayout()
        self._top.setSpacing(4)
        self._bottom = QVBoxLayout()
        self._bottom.setSpacing(4)
        self._layout.addLayout(self._top)
        self._layout.addStretch(1)
        self._layout.addLayout(self._bottom)
        self.buttons: dict[str, RailButton] = {}

    def add(self, key: str, role: str, tooltip: str, bottom: bool = False) -> RailButton:
        """Add a tool icon."""
        button = RailButton(key, role, tooltip, self)
        button.clicked.connect(lambda checked=False, k=key: self.activated.emit(k))
        (self._bottom if bottom else self._top).addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.buttons[key] = button
        return button

    def set_active(self, key: Optional[str]) -> None:
        """Mark the tool whose panel is open (None: no panel open)."""
        for k, button in self.buttons.items():
            button.setChecked(k == key)

    def set_badge(self, key: str, on: bool) -> None:
        """Show the status dot of a tool."""
        if key in self.buttons:
            self.buttons[key].set_badge(on)

    def refresh_icons(self) -> None:
        """Re-create all icons (after a theme change)."""
        for button in self.buttons.values():
            button.refresh_icon()
