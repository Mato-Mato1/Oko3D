"""Per-tab scene state: which nodes are visible, selected, recoloured.

The :class:`Scene` sits between the model tree panel and the 3D viewer. It maps
model nodes to the objects displayed in the viewer and implements the visibility
commands (hide, show, isolate, invert) with the rule that hiding a parent hides
all of its children.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from PySide6.QtCore import QObject, Signal

from cadviewer.core.model import RGB, ModelDocument, ModelNode
from cadviewer.core.properties import NodeProperties, node_properties
from cadviewer.ui.viewer import SceneObject, ViewerWidget


@dataclass(frozen=True)
class NodeRef:
    """Identifies a node within a tab: document index and node uid."""

    doc: int
    uid: str

    def __str__(self) -> str:
        return f"{self.doc}:{self.uid}"


class Scene(QObject):
    """Visibility, selection and appearance of the nodes shown in one tab.

    Signals:
        visibilityChanged: node visibility changed (tree checkboxes need refreshing).
        selectionChanged: list[NodeRef] selected, emitted when the viewer selection
            changed by a click in the 3D view.
        documentsChanged: a document was added or its geometry changed.
    """

    visibilityChanged = Signal()
    selectionChanged = Signal(list)
    documentsChanged = Signal()
    appearanceChanged = Signal()

    def __init__(self, viewer: ViewerWidget, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.documents: list[ModelDocument] = []
        self._nodes: dict[NodeRef, ModelNode] = {}
        self._parents: dict[NodeRef, Optional[NodeRef]] = {}
        self._own_visible: dict[NodeRef, bool] = {}
        self._objects: dict[NodeRef, SceneObject] = {}
        self._refs_by_object: dict[int, NodeRef] = {}
        self._selected: list[NodeRef] = []
        self._props_cache: dict[int, dict] = {}
        viewer.selectionChanged.connect(self._on_viewer_selection)
        viewer.viewerReady.connect(self._map_objects)  # objects exist once the view is ready

    # ------------------------------------------------------------------ documents
    def add_document(self, document: ModelDocument) -> None:
        """Register a document and display it."""
        index = len(self.documents)
        self.documents.append(document)
        self._props_cache[index] = {}

        def visit(node: ModelNode, parent: Optional[NodeRef]) -> None:
            ref = NodeRef(index, node.uid)
            self._nodes[ref] = node
            self._parents[ref] = parent
            self._own_visible[ref] = True
            for child in node.children:
                visit(child, ref)

        visit(document.root, None)
        first = index == 0
        self.viewer.add_document(document, fit=first)
        self._map_objects()
        self.documentsChanged.emit()

    def _map_objects(self) -> None:
        refs_by_node = {id(node): ref for ref, node in self._nodes.items()}
        for obj in self.viewer.objects:
            ref = refs_by_node.get(id(obj.node))
            if ref is not None:
                self._objects[ref] = obj
                self._refs_by_object[id(obj)] = ref

    def root_refs(self) -> list[NodeRef]:
        """The root node of each document."""
        return [NodeRef(i, d.root.uid) for i, d in enumerate(self.documents)]

    def node(self, ref: NodeRef) -> ModelNode:
        """The model node for a reference."""
        return self._nodes[ref]

    def document(self, ref: NodeRef) -> ModelDocument:
        """The document a node belongs to."""
        return self.documents[ref.doc]

    def children(self, ref: NodeRef) -> list[NodeRef]:
        """References of the node's children."""
        return [NodeRef(ref.doc, c.uid) for c in self._nodes[ref].children]

    def parent(self, ref: NodeRef) -> Optional[NodeRef]:
        """Reference of the parent node, or None for a root."""
        return self._parents.get(ref)

    def all_refs(self) -> list[NodeRef]:
        """All nodes of all documents."""
        return list(self._nodes)

    def subtree(self, ref: NodeRef) -> list[NodeRef]:
        """The node and all its descendants."""
        result = [ref]
        for child in self.children(ref):
            result.extend(self.subtree(child))
        return result

    def leaves(self, refs: Iterable[NodeRef]) -> list[NodeRef]:
        """Nodes with geometry in the subtrees of ``refs`` (no duplicates, in order)."""
        seen: dict[NodeRef, None] = {}
        for ref in refs:
            for r in self.subtree(ref):
                if self._nodes[r].shape is not None:
                    seen[r] = None
        return list(seen)

    def ref_for_object(self, obj: SceneObject) -> Optional[NodeRef]:
        """Reverse lookup from a viewer object."""
        return self._refs_by_object.get(id(obj))

    def object_for_ref(self, ref: NodeRef) -> Optional[SceneObject]:
        """The viewer object of a part (None for assemblies and unknown references)."""
        return self._objects.get(ref)

    def objects(self, refs: Iterable[NodeRef]) -> list[SceneObject]:
        """Viewer objects of all geometry below ``refs``."""
        return [self._objects[r] for r in self.leaves(refs) if r in self._objects]

    # ------------------------------------------------------------------ visibility
    def own_visible(self, ref: NodeRef) -> bool:
        """The node's own checkbox state."""
        return self._own_visible.get(ref, True)

    def is_visible(self, ref: NodeRef) -> bool:
        """True if the node and all its ancestors are switched on."""
        r: Optional[NodeRef] = ref
        while r is not None:
            if not self._own_visible.get(r, True):
                return False
            r = self._parents.get(r)
        return True

    def set_visible(self, refs: Iterable[NodeRef], visible: bool) -> None:
        """Switch nodes on or off. Showing a node also switches on its ancestors."""
        for ref in refs:
            self._own_visible[ref] = visible
            if visible:
                p = self._parents.get(ref)
                while p is not None:
                    self._own_visible[p] = True
                    p = self._parents.get(p)
        self._apply_visibility()

    def hidden_refs(self) -> list[NodeRef]:
        """Nodes whose own checkbox is off (for saved views)."""
        return [r for r, v in self._own_visible.items() if not v]

    def restore_visibility(self, hidden: Iterable[NodeRef]) -> None:
        """Show everything except ``hidden`` (and their children)."""
        hidden = set(hidden)
        for ref in self._own_visible:
            self._own_visible[ref] = ref not in hidden
        self._apply_visibility()

    def show_all(self) -> None:
        """Switch every node on."""
        for ref in self._own_visible:
            self._own_visible[ref] = True
        self._apply_visibility()

    def isolate(self, refs: Iterable[NodeRef]) -> None:
        """Show only the given nodes (and what is below them)."""
        keep = set()
        for ref in refs:
            keep.update(self.subtree(ref))
            p = self._parents.get(ref)
            while p is not None:  # ancestors stay switched on
                keep.add(p)
                p = self._parents.get(p)
        if not keep:
            return
        for ref in self._own_visible:
            self._own_visible[ref] = ref in keep
        self._apply_visibility()

    def invert_visibility(self) -> None:
        """Show what is hidden and hide what is shown (part level)."""
        leaves = self.leaves(self.root_refs())
        was_visible = {ref: self.is_visible(ref) for ref in leaves}
        for ref in self._own_visible:
            self._own_visible[ref] = True
        for ref in leaves:
            self._own_visible[ref] = not was_visible[ref]
        self._apply_visibility()

    def _apply_visibility(self) -> None:
        show, hide = [], []
        for ref, obj in self._objects.items():
            (show if self.is_visible(ref) else hide).append(obj)
        self.viewer.set_visible(hide, False)
        self.viewer.set_visible(show, True)
        self._selected = [r for r in self._selected if self.is_visible(r)]
        self.visibilityChanged.emit()

    # ------------------------------------------------------------------ selection
    @property
    def selected(self) -> list[NodeRef]:
        """Currently selected nodes."""
        return list(self._selected)

    def select(self, refs: Iterable[NodeRef]) -> None:
        """Select nodes (highlights their geometry). Does not emit selectionChanged."""
        self._selected = list(dict.fromkeys(refs))
        self.viewer.select_objects(self.objects(self._selected))

    def _on_viewer_selection(self, objects: list[SceneObject]) -> None:
        refs = [r for r in (self.ref_for_object(o) for o in objects) if r is not None]
        self._selected = refs
        self.selectionChanged.emit(refs)

    # ------------------------------------------------------------------ appearance
    def set_color(self, refs: Iterable[NodeRef], rgb: Optional[RGB]) -> None:
        """Recolour nodes (None = colour from the file)."""
        self.viewer.set_color(self.objects(refs), rgb)
        self.appearanceChanged.emit()

    def set_transparent(self, refs: Iterable[NodeRef], transparent: bool) -> None:
        """Make nodes transparent or opaque."""
        self.viewer.set_transparent(self.objects(refs), transparent)

    def is_transparent(self, refs: Iterable[NodeRef]) -> bool:
        """True if all objects below ``refs`` are transparent."""
        objs = self.objects(refs)
        return bool(objs) and all(o.transparent for o in objs)

    # ------------------------------------------------------------------ properties
    def properties(self, ref: NodeRef) -> NodeProperties:
        """Geometric properties of a node (cached per part)."""
        return node_properties(self._nodes[ref], self.documents[ref.doc], self._props_cache[ref.doc])

    def uncached_part_count(self, ref: NodeRef) -> int:
        """How many parts below ``ref`` still need their properties computed."""
        cache = self._props_cache[ref.doc]
        return sum(1 for r in self.leaves([ref]) if r.uid not in cache)

    def geometry_changed(self, doc_index: int) -> None:
        """Refresh the display after a document's geometry changed (mesh units)."""
        self._props_cache[doc_index] = {}
        for ref, obj in self._objects.items():
            if ref.doc == doc_index:
                self.viewer.replace_shape(obj, self._nodes[ref].shape)
        self.viewer.fit_all()
        self.documentsChanged.emit()
