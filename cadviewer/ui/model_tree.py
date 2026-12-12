"""Model tree panel: assembly structure with search, colour dots and an eye button per row."""

from __future__ import annotations

from typing import Optional

import shiboken6
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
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
from cadviewer.ui.shell.widgets import EmptyState
from cadviewer.ui.theme import icon as theme_icon
from cadviewer.ui.theme import qcolor

REF_ROLE = Qt.ItemDataRole.UserRole
NAME_COL, DOT_COL, EYE_COL = 0, 1, 2
_DOTS: dict[str, QIcon] = {}


def _dot_icon(color: str) -> QIcon:
    """A small filled circle (cached per colour)."""
    cached = _DOTS.get(color)
    if cached is None:
        icon = QIcon()
        for size, dpr in ((16, 1.0), (32, 2.0)):
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(0, 0, 0, 60), size / 16))
            painter.setBrush(QColor(color))
            r = size * 0.28
            painter.drawEllipse(QRect(int(size / 2 - r), int(size / 2 - r), int(2 * r), int(2 * r)))
            painter.end()
            icon.addPixmap(pm)
        _DOTS[color] = cached = icon
    return cached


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
        self._hover: Optional[QTreeWidgetItem] = None
        self.setHeaderHidden(True)
        self.setColumnCount(3)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(NAME_COL, QHeaderView.ResizeMode.Stretch)
        for col in (DOT_COL, EYE_COL):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(col, 26)
        self.setMouseTracking(True)
        self.setIndentation(16)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setUniformRowHeights(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.contextMenuRequested.emit(self.viewport().mapToGlobal(pos))
        )
        self.itemClicked.connect(self._on_item_clicked)
        self.itemSelectionChanged.connect(self._on_tree_selection)
        self.itemDoubleClicked.connect(lambda *_: self.zoomRequested.emit())
        scene.visibilityChanged.connect(self.refresh_visibility)
        scene.selectionChanged.connect(self._on_scene_selection)
        scene.documentsChanged.connect(self.rebuild)
        scene.appearanceChanged.connect(self.refresh_colors)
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
        item = QTreeWidgetItem([node.name or self.tr("(unnamed)"), "", ""])
        item.setData(0, REF_ROLE, ref)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        item.setIcon(0, tool_icon(KIND_ICONS.get(node.kind, "box")))
        item.setToolTip(EYE_COL, self.tr("Show or hide  (H / Shift+H)"))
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
        """Update eye icons and grey out nodes that are hidden (themselves or by a parent)."""
        self._updating = True
        normal = QBrush(self.palette().color(QPalette.ColorRole.Text))
        dimmed = QBrush(qcolor("text_disabled"))
        for ref, item in self._items.items():
            item.setForeground(NAME_COL, normal if self.scene.is_visible(ref) else dimmed)
            self._update_eye(item)
        self.refresh_colors()
        self._updating = False

    def refresh_colors(self) -> None:
        """Colour dots of parts and bodies (the colour they have in the 3D view)."""
        for ref, item in self._items.items():
            if item.childCount():
                item.setIcon(DOT_COL, QIcon())
                continue
            objs = self.scene.objects([ref])
            if not objs:
                continue
            rgb = objs[0].color_override or objs[0].base_color
            item.setIcon(DOT_COL, _dot_icon(QColor.fromRgbF(*rgb).name()))

    def _update_eye(self, item: QTreeWidgetItem) -> None:
        ref = item.data(0, REF_ROLE)
        own = self.scene.own_visible(ref)
        if not own:
            item.setIcon(EYE_COL, theme_icon("hide"))
        elif item is self._hover:
            item.setIcon(EYE_COL, theme_icon("show"))
        else:
            item.setIcon(EYE_COL, QIcon())

    def toggle_visibility(self, ref: NodeRef) -> None:
        """Show a hidden node or hide a visible one (the eye button)."""
        self.scene.set_visible([ref], not self.scene.own_visible(ref))

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column == EYE_COL:
            self.toggle_visibility(item.data(0, REF_ROLE))

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        # a click on the eye must not change the selection
        index = self.indexAt(event.position().toPoint())
        if index.isValid() and index.column() == EYE_COL and event.button() == Qt.MouseButton.LeftButton:
            item = self.itemFromIndex(index)
            if item is not None:
                self.toggle_visibility(item.data(0, REF_ROLE))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt name
        item = self.itemAt(event.position().toPoint())
        if item is not self._hover:
            previous, self._hover = self._hover, item
            for it in (previous, item):
                if it is not None and shiboken6.isValid(it):
                    self._update_eye(it)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt name
        previous, self._hover = self._hover, None
        if previous is not None and shiboken6.isValid(previous):
            self._update_eye(previous)
        super().leaveEvent(event)

    def drawBranches(self, painter: QPainter, rect, index) -> None:  # noqa: N802 - Qt name
        """Thin indentation lines for every level, then the expand arrow."""
        level = 0
        parent = index.parent()
        while parent.isValid():
            level += 1
            parent = parent.parent()
        if level:
            painter.save()
            painter.setPen(QPen(qcolor("border"), 1))
            step = self.indentation()
            for i in range(level):
                x = rect.left() + i * step + step // 2
                painter.drawLine(x, rect.top(), x, rect.bottom())
            painter.restore()
        super().drawBranches(painter, rect, index)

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
        layout.setContentsMargins(12, 0, 8, 8)
        layout.setSpacing(8)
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
        self.match_label.setProperty("role", "caption")
        self.match_label.setVisible(False)
        layout.addWidget(self.match_label)
        self.stack = QStackedWidget()
        self.empty = EmptyState(
            "model",
            self.tr("No model open"),
            self.tr("Open a file or drop it on the window to see its parts."),
        )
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
        self.empty.refresh_icons()
        for view in self._views.values():
            for ref, item in view._items.items():
                item.setIcon(0, tool_icon(KIND_ICONS.get(view.scene.node(ref).kind, "box")))
            view.refresh_visibility()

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
