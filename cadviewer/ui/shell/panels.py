"""The panel host next to the tool rail: shows one tool panel at a time.

Every panel follows the same pattern: a header with the title, optional header widgets
(such as a unit chip) and a "…" menu, then the panel's own content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.ui.theme import METRICS, icon


@dataclass
class PanelPage:
    """A tool panel registered with the host."""

    key: str
    title: str
    widget: QWidget
    menu: Optional[QMenu] = None
    header_widgets: list = field(default_factory=list)
    page: Optional[QWidget] = None
    menu_available: bool = True


class PanelHost(QWidget):
    """Container with a header and a stack of panels.

    Signals:
        closeRequested(): the user wants the panel closed (Esc in the header, × button).
    """

    closeRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelHost")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(METRICS.panel_min_width)
        self.setMaximumWidth(METRICS.panel_max_width)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setFixedHeight(METRICS.top_bar_height + 4)
        self._header_layout = QHBoxLayout(header)
        self._header_layout.setContentsMargins(METRICS.panel_padding, 8, 8, 4)
        self._header_layout.setSpacing(4)
        self.title = QLabel()
        self.title.setProperty("role", "title")
        self._header_layout.addWidget(self.title, 1)
        self._extra = QHBoxLayout()
        self._extra.setSpacing(4)
        self._header_layout.addLayout(self._extra)
        self.more_button = QToolButton()
        self.more_button.setIcon(icon("more"))
        self.more_button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setToolTip(self.tr("More"))
        self._header_layout.addWidget(self.more_button)
        self.close_button = QToolButton()
        self.close_button.setIcon(icon("chevron-left"))
        self.close_button.setIconSize(QSize(METRICS.icon_size_small, METRICS.icon_size_small))
        self.close_button.setToolTip(self.tr("Collapse panel"))
        self.close_button.clicked.connect(self.closeRequested)
        self._header_layout.addWidget(self.close_button)
        layout.addWidget(header)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.pages: dict[str, PanelPage] = {}
        self.current: Optional[str] = None

    def add_page(
        self,
        key: str,
        title: str,
        widget: QWidget,
        menu: Optional[QMenu] = None,
        header_widgets: Optional[list] = None,
    ) -> PanelPage:
        """Register a tool panel."""
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(widget)
        self.stack.addWidget(page)
        entry = PanelPage(key, title, widget, menu, list(header_widgets or []), page)
        for w in entry.header_widgets:
            w.setParent(self)
            w.hide()
        self.pages[key] = entry
        return entry

    def show_page(self, key: str) -> None:
        """Show the panel ``key`` in the host."""
        entry = self.pages[key]
        if self.current and self.current in self.pages:
            for w in self.pages[self.current].header_widgets:
                self._extra.removeWidget(w)
                w.hide()
        self.current = key
        self.title.setText(entry.title)
        for w in entry.header_widgets:
            self._extra.addWidget(w)
            w.show()
        self.more_button.setMenu(entry.menu)
        self.more_button.setVisible(
            entry.menu is not None and not entry.menu.isEmpty() and entry.menu_available
        )
        self.stack.setCurrentWidget(entry.page)

    def set_menu_available(self, key: str, available: bool) -> None:
        """Show or hide the "…" button of a panel (hidden when its menu has nothing to offer)."""
        self.pages[key].menu_available = available
        if self.current == key:
            self.more_button.setVisible(available and self.pages[key].menu is not None)

    def set_title(self, key: str, title: str) -> None:
        """Change the title of a panel."""
        self.pages[key].title = title
        if self.current == key:
            self.title.setText(title)

    def refresh_icons(self) -> None:
        """Re-create header icons (after a theme change)."""
        self.more_button.setIcon(icon("more"))
        self.close_button.setIcon(icon("chevron-left"))

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().keyPressEvent(event)
