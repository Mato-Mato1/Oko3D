"""The "Saved Views" panel: store and restore named views with one click."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.sidecar import SavedView

UID_ROLE = Qt.ItemDataRole.UserRole


class SavedViewList(QObject):
    """The saved views of one tab.

    Signals:
        changed: a view was added, renamed, updated or deleted.
    """

    changed = Signal()

    def __init__(
        self,
        capture: Callable[[str], SavedView],
        restore: Callable[[SavedView], None],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.capture = capture
        self.restore = restore
        self.items: list[SavedView] = []

    def get(self, uid: str) -> Optional[SavedView]:
        """View by id."""
        return next((v for v in self.items if v.uid == uid), None)

    def next_name(self) -> str:
        """Default name for a new view."""
        names = {v.name for v in self.items}
        n = len(self.items) + 1
        while self.tr("View %1").replace("%1", str(n)) in names:
            n += 1
        return self.tr("View %1").replace("%1", str(n))

    def save_current(self, name: str) -> SavedView:
        """Store the current view under ``name``."""
        view = self.capture(name)
        self.items.append(view)
        self.changed.emit()
        return view

    def update(self, uid: str) -> None:
        """Replace a stored view with the current view (keeps its name)."""
        old = self.get(uid)
        if old is None:
            return
        new = self.capture(old.name)
        new.uid = old.uid
        self.items[self.items.index(old)] = new
        self.changed.emit()

    def rename(self, uid: str, name: str) -> None:
        """Change a view's name."""
        view = self.get(uid)
        if view is not None and name and view.name != name:
            view.name = name
            self.changed.emit()

    def remove(self, uid: str) -> None:
        """Delete a view."""
        view = self.get(uid)
        if view is not None:
            self.items.remove(view)
            self.changed.emit()

    def set_items(self, views: list[SavedView]) -> None:
        """Replace all views (loading a sidecar)."""
        self.items = list(views)
        self.changed.emit()


class SavedViewsPanel(QWidget):
    """Dock contents for saved views."""

    statusMessage = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.views: Optional[SavedViewList] = None
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.save_button = QPushButton(self.tr("Save Current View…"))
        self.save_button.setToolTip(
            self.tr("Store camera, visible parts, colours, section planes and exploded state")
        )
        self.save_button.clicked.connect(self.save_current)
        layout.addWidget(self.save_button)
        hint = QLabel(self.tr("Click a view to restore it. Double-click to rename."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.list.itemClicked.connect(self._restore_item)
        self.list.itemChanged.connect(self._renamed)
        layout.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        self.update_button = QPushButton(self.tr("Update"))
        self.update_button.setToolTip(self.tr("Replace the selected view with the current view"))
        self.update_button.clicked.connect(self.update_selected)
        self.delete_button = QPushButton(self.tr("Delete"))
        self.delete_button.clicked.connect(self.delete_selected)
        buttons.addWidget(self.update_button)
        buttons.addWidget(self.delete_button)
        layout.addLayout(buttons)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.set_views(None)

    def set_views(self, views: Optional[SavedViewList]) -> None:
        """Show the saved views of the current tab."""
        if self.views is not None:
            try:
                self.views.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
        self.views = views
        if views is not None:
            views.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Show the current list (rows are updated in place when possible)."""
        self._updating = True
        try:
            items = self.views.items if self.views is not None else []
            rows = [self.list.item(i) for i in range(self.list.count())]
            if [r.data(UID_ROLE) for r in rows] != [v.uid for v in items]:
                self.list.clear()
                rows = []
                for v in items:
                    item = QListWidgetItem()
                    item.setData(UID_ROLE, v.uid)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    self.list.addItem(item)
                    rows.append(item)
            for item, v in zip(rows, items):
                if item.text() != v.name:
                    item.setText(v.name)
        finally:
            self._updating = False
        self.save_button.setEnabled(self.views is not None)
        self._update_buttons()

    def _update_buttons(self) -> None:
        selected = bool(self.list.selectedItems())
        self.update_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)

    def _selected_uid(self) -> Optional[str]:
        items = self.list.selectedItems()
        return items[0].data(UID_ROLE) if items else None

    def save_current(self) -> None:
        """Ask for a name and store the current view."""
        if self.views is None:
            return
        name, ok = QInputDialog.getText(
            self, self.tr("Save View"), self.tr("Name:"), text=self.views.next_name()
        )
        if ok and name.strip():
            self.views.save_current(name.strip())
            self.statusMessage.emit(self.tr("View “%1” saved.").replace("%1", name.strip()))

    def _restore_item(self, item: QListWidgetItem) -> None:
        if self.views is None:
            return
        view = self.views.get(item.data(UID_ROLE))
        if view is not None:
            self.views.restore(view)
            self.statusMessage.emit(self.tr("View “%1” restored.").replace("%1", view.name))

    def _renamed(self, item: QListWidgetItem) -> None:
        if not self._updating and self.views is not None:
            uid, name = item.data(UID_ROLE), item.text().strip()
            self.views.rename(uid, name)

    def update_selected(self) -> None:
        """Overwrite the selected view with the current view."""
        uid = self._selected_uid()
        if uid is not None and self.views is not None:
            self.views.update(uid)
            self.statusMessage.emit(self.tr("View updated."))

    def delete_selected(self) -> None:
        """Delete the selected view (asks first)."""
        uid = self._selected_uid()
        if uid is None or self.views is None:
            return
        view = self.views.get(uid)
        answer = QMessageBox.question(
            self, self.tr("Delete View"), self.tr("Delete the view “%1”?").replace("%1", view.name)
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.views.remove(uid)
