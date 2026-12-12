"""Floating toolbar at the bottom centre of the 3D view.

The 3D view is a native OpenGL window, so the toolbar is a native window too (otherwise
it would be drawn underneath). Rounded corners come from a window mask; a soft shadow is
not possible on top of OpenGL.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QPainterPath, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMenu, QStackedWidget, QToolButton, QWidget

from cadviewer.ui.theme import METRICS, icon


class FloatingToolbar(QFrame):
    """Rounded strip of icon buttons."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FloatingToolbar")
        self.setProperty("floating", True)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 4)
        self._layout.setSpacing(2)
        self.buttons: list[QToolButton] = []

    def add_action(self, action: QAction) -> QToolButton:
        """A button for ``action`` (icon only; tooltip with name and shortcut)."""
        button = QToolButton(self)
        button.setDefaultAction(action)
        button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._layout.addWidget(button)
        self.buttons.append(button)
        return button

    def add_menu_button(self, role: str, tooltip: str, menu: QMenu) -> QToolButton:
        """A button that opens ``menu``."""
        button = QToolButton(self)
        button.setIcon(icon(role))
        button.setProperty("icon_name", role)
        button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        button.setToolTip(tooltip)
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._layout.addWidget(button)
        self.buttons.append(button)
        return button

    def add_separator(self) -> None:
        """Thin vertical divider."""
        line = QFrame(self)
        line.setProperty("divider", "vertical")
        line.setFixedSize(1, 20)
        self._layout.addWidget(line)

    def refresh_icons(self) -> None:
        """Re-create menu button icons (action buttons follow their actions)."""
        for button in self.buttons:
            role = button.property("icon_name")
            if role:
                button.setIcon(icon(role))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), METRICS.radius_card, METRICS.radius_card)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))


class ViewportArea(QWidget):
    """The centre of the window: welcome page or document tabs, plus the floating toolbar."""

    def __init__(self, stack: QStackedWidget, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("AppBackground")
        self.stack = stack
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(stack)
        self.toolbar = FloatingToolbar(self)
        self.toolbar.hide()
        self.toolbar_wanted = False
        stack.installEventFilter(self)

    def set_toolbar_visible(self, visible: bool) -> None:
        """Show the toolbar (only when a model is shown)."""
        self.toolbar_wanted = visible
        self.toolbar.setVisible(visible)
        if visible:
            self.place_toolbar()

    def place_toolbar(self) -> None:
        """Keep the toolbar at the bottom centre."""
        tb = self.toolbar
        tb.adjustSize()
        x = max(8, (self.width() - tb.width()) // 2)
        y = self.height() - tb.height() - METRICS.space_l
        tb.move(x, max(8, y))
        tb.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self.place_toolbar()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.stack and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
        ):
            self.place_toolbar()
        return super().eventFilter(obj, event)
