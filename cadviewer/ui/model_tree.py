"""Model tree panel: assembly structure with visibility checkboxes and search."""

from __future__ import annotations

from typing import Optional

import shiboken6
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QBrush, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.model import NodeKind
from cadviewer.ui.i18n import kind_name
from cadviewer.ui.icons import tool_icon
from cadviewer.ui.scene import NodeRef, Scene

REF_ROLE = Qt.ItemDataRole.UserRole

KIND_ICONS = {
    NodeKind.ASSEMBLY: "stack-2",
    NodeKind.PART: "box",
    NodeKind.BODY: "cube",
    NodeKind.LAYER: "layers-subtract",
}


class ModelTreeView(QTreeWidget):
    """Tree of one tab's models.

    Signals:
        nodesSelected: list[NodeRef] selected in the tree or in the 3D view.
        contextMenuRequested: global position of a right click.
        zoomRequested: a node was double-clicked (zoom to it).
    """

    nodesSelected = Signal(list)
    contextMenuRequested = Signal(QPoint)
    zoomRequested = Signal()

    def __init__(self, scene: Scene, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.scene = scene
        self._items: dict[NodeRef, QTreeWidgetItem] = {}
        self._updating = False
        self.setHeaderHidden(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setUniformRowHeights(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.contextMenuRequested.emit(self.viewport().mapToGlobal(pos))
        )
        self.itemChanged.connect(self._on_item_changed)
        self.itemSelectionChanged.connect(self._on_tree_selection)
        self.itemDoubleClicked.connect(lambda *_: self.zoomRequested.emit())
        scene.visibilityChanged.connect(self.refresh_visibility)
        scene.selectionChanged.connect(self._on_scene_selection)
        scene.documentsChanged.connect(self.rebuild)
        self.rebuild()

    # ------------------------------------------------------------------ building
    def rebuild(self) -> None:
        """Recreate all items from the scene (keeps the expansion of roots)."""
        self._updating = True
        self.clear()
        self._items.clear()
        for root in self.scene.root_refs():
            item = self._make_item(root)
            self.addTopLevelItem(item)
            item.setExpanded(True)
            for child in range(item.childCount()):
                if item.child(child).childCount() <= 20:
                    item.child(child).setExpanded(False)
        self._updating = False
        self.refresh_visibility()

    def _make_item(self, ref: NodeRef) -> QTreeWidgetItem:
        node = self.scene.node(ref)
        item = QTreeWidgetItem([node.name or self.tr("(unnamed)")])
        item.setData(0, REF_ROLE, ref)
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
        )
        item.setCheckState(0, Qt.CheckState.Checked)
        item.setIcon(0, tool_icon(KIND_ICONS.get(node.kind, "box")))
        if ref.uid == self.scene.document(ref).root.uid:
            doc = self.scene.document(ref)
            item.setToolTip(0, f"{doc.path}\n{doc.format_name}")
        else:
            item.setToolTip(0, f"{node.name} ({kind_name(node.kind)})")
        self._items[ref] = item
        for child in self.scene.children(ref):
            item.addChild(self._make_item(child))
        return item

    def item_for(self, ref: NodeRef) -> Optional[QTreeWidgetItem]:
        """The tree item of a node."""
        return self._items.get(ref)

    # ------------------------------------------------------------------ visibility
    def refresh_visibility(self) -> None:
        """Update checkboxes and grey out nodes hidden by a parent."""
        self._updating = True
        normal = QBrush(self.palette().color(QPalette.ColorRole.Text))
        dimmed = QBrush(self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text))
        for ref, item in self._items.items():
            own = self.scene.own_visible(ref)
            item.setCheckState(0, Qt.CheckState.Checked if own else Qt.CheckState.Unchecked)
            item.setForeground(0, normal if self.scene.is_visible(ref) else dimmed)
        self._updating = False

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating:
            return
        ref = item.data(0, REF_ROLE)
        visible = item.checkState(0) == Qt.CheckState.Checked
        if self.scene.own_visible(ref) != visible:
            self.scene.set_visible([ref], visible)

    # ------------------------------------------------------------------ selection
    def selected_refs(self) -> list[NodeRef]:
        """Nodes selected in the tree."""
        return [item.data(0, REF_ROLE) for item in self.selectedItems()]

    def _on_tree_selection(self) -> None:
        if self._updating:
            return
        refs = self.selected_refs()
        self.scene.select(refs)
        self.nodesSelected.emit(refs)

    def _on_scene_selection(self, refs: list[NodeRef]) -> None:
        """The user clicked in the 3D view: mirror the selection in the tree."""
        self.select_refs(refs)
        self.nodesSelected.emit(refs)

    def select_refs(self, refs: list[NodeRef]) -> None:
        """Select tree items without changing the 3D selection."""
        self._updating = True
        self.clearSelection()
        first = None
        for ref in refs:
            item = self._items.get(ref)
            if item is None:
                continue
            item.setSelected(True)
            parent = item.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()
            first = first or item
        if first is not None:
            self.scrollToItem(first)
        self._updating = False

    # ------------------------------------------------------------------ search
    def apply_filter(self, text: str) -> list[NodeRef]:
        """Show only nodes whose name contains ``text`` (and their parents).

        Returns the matching nodes. An empty text shows everything.
        """
        text = text.strip().lower()
        matches: list[NodeRef] = []
        it = QTreeWidgetItemIterator(self)
        while it.value():
            item = it.value()
            item.setHidden(bool(text))
            it += 1
        if not text:
            return matches
        for ref, item in self._items.items():
            if text in item.text(0).lower():
                matches.append(ref)
                item.setHidden(False)
                parent = item.parent()
                while parent is not None:
                    parent.setHidden(False)
                    parent.setExpanded(True)
                    parent = parent.parent()
                # keep the children of a matching node reachable
                stack = [item.child(i) for i in range(item.childCount())]
                while stack:
                    child = stack.pop()
                    child.setHidden(False)
                    stack.extend(child.child(i) for i in range(child.childCount()))
        return matches


class ModelTreePanel(QWidget):
    """Dock contents: search field and the tree of the current tab."""

    nodesSelected = Signal(list)
    contextMenuRequested = Signal(QPoint)
    zoomRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.tr("Search part name…"))
        self.search.setClearButtonEnabled(True)
        self._search_icon = self.search.addAction(
            tool_icon("search"), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.setToolTip(
            self.tr("Show only parts whose name contains this text and highlight them in the 3D view")
        )
        self.search.textChanged.connect(self._on_search)
        search_row.addWidget(self.search)
        layout.addLayout(search_row)
        self.match_label = QLabel()
        self.match_label.setVisible(False)
        layout.addWidget(self.match_label)
        self.stack = QStackedWidget()
        self.empty = QLabel(self.tr("No model open"))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setEnabled(False)
        self.stack.addWidget(self.empty)
        layout.addWidget(self.stack)
        self._views: dict[int, ModelTreeView] = {}

    def view_for(self, scene: Scene) -> ModelTreeView:
        """The tree of a scene (created on first use)."""
        key = id(scene)
        view = self._views.get(key)
        if view is None:
            view = ModelTreeView(scene)
            view.nodesSelected.connect(self.nodesSelected)
            view.contextMenuRequested.connect(self.contextMenuRequested)
            view.zoomRequested.connect(self.zoomRequested)
            self._views[key] = view
            self.stack.addWidget(view)
            scene.destroyed.connect(lambda *_, k=key: self._forget(k))
        return view

    def _forget(self, key: int) -> None:
        view = self._views.pop(key, None)
        if view is not None and shiboken6.isValid(self.stack) and shiboken6.isValid(view):
            self.stack.removeWidget(view)
            view.deleteLater()

    def remove_scene(self, scene: Scene) -> None:
        """Drop the tree of a closed tab."""
        self._forget(id(scene))

    def set_scene(self, scene: Optional[Scene]) -> None:
        """Show the tree of the current tab."""
        if scene is None:
            self.stack.setCurrentWidget(self.empty)
            self.match_label.setVisible(False)
            return
        view = self.view_for(scene)
        self.stack.setCurrentWidget(view)
        if self.search.text():
            self._on_search(self.search.text())

    def refresh_icons(self) -> None:
        """Redraw icons after the theme changed."""
        self._search_icon.setIcon(tool_icon("search"))
        for view in self._views.values():
            for ref, item in view._items.items():
                item.setIcon(0, tool_icon(KIND_ICONS.get(view.scene.node(ref).kind, "box")))

    def current_view(self) -> Optional[ModelTreeView]:
        """Tree of the visible tab."""
        widget = self.stack.currentWidget()
        return widget if isinstance(widget, ModelTreeView) else None

    def _on_search(self, text: str) -> None:
        view = self.current_view()
        if view is None:
            return
        matches = view.apply_filter(text)
        if text.strip():
            self.match_label.setText(
                self.tr("%n match(es)", "", len(matches)) if matches else self.tr("No matches")
            )
            self.match_label.setVisible(True)
            view.select_refs(matches)
            view.scene.select(matches)
            self.nodesSelected.emit(matches)
        else:
            self.match_label.setVisible(False)
