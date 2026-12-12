"""The top bar: app icon, ☰ menu, document tabs, "+", command palette button, settings."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSizePolicy, QTabBar, QToolButton, QWidget

from cadviewer.ui.icons import app_pixmap
from cadviewer.ui.theme import METRICS, icon


class TopBar(QWidget):
    """Compact bar replacing the classic menu bar and toolbar.

    Signals:
        newTabRequested(): the "+" button was clicked.
        paletteRequested(): the search / command palette button was clicked.
        settingsRequested(): the ⚙ button was clicked.
    """

    newTabRequested = Signal()
    paletteRequested = Signal()
    settingsRequested = Signal()

    def __init__(self, tab_bar: QTabBar, menu: Optional[QMenu], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(METRICS.top_bar_height)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(4)

        self.logo = QLabel()
        pix = app_pixmap(40)
        if not pix.isNull():
            pix.setDevicePixelRatio(2.0)
            self.logo.setPixmap(pix)
        self.logo.setFixedSize(24, 24)
        self.logo.setScaledContents(True)
        layout.addWidget(self.logo)

        self.menu_button = QToolButton()
        self.menu_button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setToolTip(self.tr("Menu"))
        self.menu_button.setAccessibleName(self.tr("Menu"))
        if menu is not None:
            self.menu_button.setMenu(menu)
        else:
            self.menu_button.hide()  # macOS: the system menu bar is used
        layout.addWidget(self.menu_button)

        divider = QWidget()
        divider.setFixedSize(1, 20)
        divider.setObjectName("TopBarDivider")
        layout.addWidget(divider)

        self.tab_bar = tab_bar
        tab_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(tab_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        self.add_button = QToolButton()
        self.add_button.setProperty("kind", "tab-add")
        self.add_button.setIconSize(QSize(METRICS.icon_size_small, METRICS.icon_size_small))
        self.add_button.clicked.connect(self.newTabRequested)
        layout.addWidget(self.add_button)
        layout.addStretch(1)

        self.palette_button = QToolButton()
        self.palette_button.setProperty("kind", "palette")
        self.palette_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.palette_button.setIconSize(QSize(METRICS.icon_size_small, METRICS.icon_size_small))
        shortcut = QKeySequence("Ctrl+K").toString(QKeySequence.SequenceFormat.NativeText)
        self.palette_button.setText(self.tr("Search commands…") + f"    {shortcut}")
        self.palette_button.setToolTip(
            self.tr("Find any command, panel, setting or recent file (%1)").replace("%1", shortcut)
        )
        self.palette_button.clicked.connect(self.paletteRequested)
        layout.addWidget(self.palette_button)

        self.settings_button = QToolButton()
        self.settings_button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
        self.settings_button.setToolTip(
            self.tr("Settings (%1)").replace(
                "%1", QKeySequence("Ctrl+,").toString(QKeySequence.SequenceFormat.NativeText)
            )
        )
        self.settings_button.clicked.connect(self.settingsRequested)
        layout.addWidget(self.settings_button)
        self.refresh_icons()

    def set_new_tab_tooltip(self, text: str) -> None:
        """Tooltip of the "+" button."""
        self.add_button.setToolTip(text)

    def refresh_icons(self) -> None:
        """Re-create icons in the current theme colours."""
        self.menu_button.setIcon(icon("menu"))
        self.add_button.setIcon(icon("new-tab"))
        self.palette_button.setIcon(icon("search"))
        self.settings_button.setIcon(icon("settings"))
