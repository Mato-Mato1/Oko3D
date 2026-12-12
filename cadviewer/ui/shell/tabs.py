"""Document tabs: a tab strip in the top bar plus a stack of document pages below.

:class:`DocumentTabs` offers the parts of the ``QTabWidget`` interface the main window
uses, while the tab bar itself can sit in the top bar, away from the pages.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QStackedWidget, QTabBar, QWidget


class DocumentTabs(QObject):
    """Tab bar and page stack kept in step.

    Signals:
        currentChanged(int): another tab became current (-1 when none is left).
        tabCloseRequested(int): the close button of a tab was clicked.
    """

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.bar = QTabBar()
        self.bar.setObjectName("DocumentTabBar")
        self.bar.setTabsClosable(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setDocumentMode(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.bar.setUsesScrollButtons(True)
        self.bar.setDrawBase(False)
        self.stack = QStackedWidget()
        self._pages: list[QWidget] = []
        self.bar.currentChanged.connect(self._on_bar_current)
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.bar.tabMoved.connect(self._on_moved)

    # ------------------------------------------------------------------ QTabWidget-like API
    def count(self) -> int:
        """Number of tabs."""
        return len(self._pages)

    def widget(self, index: int) -> Optional[QWidget]:
        """Page at ``index`` (None if out of range)."""
        return self._pages[index] if 0 <= index < len(self._pages) else None

    def indexOf(self, widget: QWidget) -> int:  # noqa: N802 - Qt naming
        """Index of a page (-1 if it is not here)."""
        return self._pages.index(widget) if widget in self._pages else -1

    def currentIndex(self) -> int:  # noqa: N802
        """Index of the current tab (-1 if none)."""
        return self.bar.currentIndex()

    def currentWidget(self) -> Optional[QWidget]:  # noqa: N802
        """The current page."""
        return self.widget(self.currentIndex())

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        """Make tab ``index`` current."""
        self.bar.setCurrentIndex(index)

    def addTab(self, widget: QWidget, text: str) -> int:  # noqa: N802
        """Add a page with a tab; returns its index."""
        self._pages.append(widget)
        self.stack.addWidget(widget)
        return self.bar.addTab(text)

    def removeTab(self, index: int) -> None:  # noqa: N802
        """Remove a tab (the page widget is not deleted)."""
        widget = self.widget(index)
        if widget is None:
            return
        self._pages.pop(index)
        self.stack.removeWidget(widget)
        self.bar.removeTab(index)

    def tabText(self, index: int) -> str:  # noqa: N802
        """Text of a tab."""
        return self.bar.tabText(index)

    def setTabText(self, index: int, text: str) -> None:  # noqa: N802
        """Change the text of a tab."""
        self.bar.setTabText(index, text)

    def setTabToolTip(self, index: int, text: str) -> None:  # noqa: N802
        """Change the tooltip of a tab."""
        self.bar.setTabToolTip(index, text)

    # ------------------------------------------------------------------ internals
    def _on_bar_current(self, index: int) -> None:
        widget = self.widget(index)
        if widget is not None:
            self.stack.setCurrentWidget(widget)
        self.currentChanged.emit(index)

    def _on_moved(self, src: int, dst: int) -> None:
        self._pages.insert(dst, self._pages.pop(src))
