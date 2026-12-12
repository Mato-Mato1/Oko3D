"""The "Saved Views" panel: store and restore named views with one click."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QInputDialog,
    QMenu,
    QMessageBox,
    QPushButton,
    QWidget,
)

from cadviewer.core.sidecar import SavedView
from cadviewer.ui.shell.widgets import CardData, CardList, EmptyState, panel_layout, section_label
from cadviewer.ui.theme import icon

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
    """Panel contents for saved views: one click on a card restores the view."""

    statusMessage = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.views: Optional[SavedViewList] = None
        layout = panel_layout(self)
        self.save_button = QPushButton(icon("save-view"), self.tr("Save Current View…"))
        self.save_button.setProperty("primary", "true")
        self.save_button.setToolTip(
            self.tr("Store camera, visible parts, colours, section planes and exploded state")
        )
        self.save_button.clicked.connect(self.save_current)
        layout.addWidget(self.save_button)
        self.list_label = section_label(self.tr("Views"))
        layout.addWidget(self.list_label)
        empty = EmptyState(
            "views",
            self.tr("No saved views"),
            self.tr("Set up the camera, hidden parts, sections or explosion, then save it as a view."),
        )
        self.cards = CardList(empty, has_visibility=False)
        self.cards.clicked.connect(self.restore)
        self.cards.renamed.connect(lambda uid, name: self.views and self.views.rename(uid, name))
        self.cards.deleteRequested.connect(lambda uids: uids and self.delete(uids[0]))
        self.cards.contextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.cards, 1)
        self.set_views(None)

    def describe(self, view) -> str:
        """Short summary of what a view stores, e.g. "2 hidden · section · exploded"."""
        parts = []
        if view.hidden:
            parts.append(self.tr("%n hidden", "", len(view.hidden)))
        if view.section.get("planes"):
            parts.append(self.tr("section"))
        if view.explode.get("factor") or view.explode.get("manual"):
            parts.append(self.tr("exploded"))
        if view.colors:
            parts.append(self.tr("colours"))
        return " · ".join(parts) or self.tr("Camera only")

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
        """Show the current list (cards are updated in place)."""
        items = self.views.items if self.views is not None else []
        self.cards.set_items(CardData(v.uid, v.name, "", self.describe(v)) for v in items)
        self.list_label.setVisible(bool(items))
        self.save_button.setVisible(self.views is not None)

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.save_button.setIcon(icon("save-view"))
        self.cards.refresh_icons()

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

    def restore(self, uid: str) -> None:
        """Restore a saved view."""
        if self.views is None:
            return
        view = self.views.get(uid)
        if view is not None:
            self.views.restore(view)
            self.statusMessage.emit(self.tr("View “%1” restored.").replace("%1", view.name))

    def update_view(self, uid: str) -> None:
        """Overwrite a view with the current view."""
        if self.views is not None:
            self.views.update(uid)
            self.statusMessage.emit(self.tr("View updated."))

    def delete(self, uid: str) -> None:
        """Delete a view (asks first)."""
        if self.views is None or self.views.get(uid) is None:
            return
        view = self.views.get(uid)
        answer = QMessageBox.question(
            self, self.tr("Delete View"), self.tr("Delete the view “%1”?").replace("%1", view.name)
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.views.remove(uid)

    def _context_menu(self, uids: list, pos) -> None:
        if self.views is None or not uids:
            return
        uid = uids[0]
        menu = QMenu(self)
        menu.addAction(self.tr("Restore"), lambda: self.restore(uid))
        menu.addAction(self.tr("Update with Current View"), lambda: self.update_view(uid))
        menu.addAction(self.tr("Rename"), lambda: self.cards.request_edit(uid))
        menu.addSeparator()
        menu.addAction(self.tr("Delete…"), lambda: self.delete(uid))
        menu.exec(pos)
