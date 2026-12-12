"""Short toast messages ("Exported to STL") at the top centre of the 3D view.

Like the floating toolbar, a toast is a native window so it shows on top of the OpenGL
view; its rounded corners come from a window mask.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from cadviewer.ui.theme import METRICS, icon, qcolor

KIND_ROLES = {"info": "info", "success": "success", "warning": "warning", "error": "error"}
KIND_COLORS = {"info": "accent", "success": "success", "warning": "measure", "error": "danger"}


class Toast(QFrame):
    """One toast that hides itself after a few seconds (a new message replaces the old one)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setProperty("floating", True)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 16, 8)
        layout.setSpacing(10)
        self.icon = QLabel()
        layout.addWidget(self.icon)
        self.text = QLabel()
        self.text.setMaximumWidth(520)
        self.text.setWordWrap(True)
        layout.addWidget(self.text)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, kind: str = "info", duration: Optional[int] = None) -> None:
        """Show ``text`` with an icon for ``kind`` (info, success, warning or error)."""
        color = qcolor(KIND_COLORS.get(kind, "accent")).name()
        self.icon.setPixmap(icon(KIND_ROLES.get(kind, "info"), color).pixmap(QSize(18, 18)))
        self.text.setText(text)
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self.timer.start(duration or (METRICS.toast_duration * (2 if kind == "error" else 1)))

    def place(self) -> None:
        """Top centre of the parent."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.move(max(8, (parent.width() - self.width()) // 2), METRICS.space_l)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        self.hide()  # click to dismiss

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), METRICS.radius_card, METRICS.radius_card)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))
