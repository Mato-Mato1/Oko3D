"""Annotations: notes with a leader line, arrows and markup (circle, highlight).

Annotations are attached to a part: their points are stored relative to the part's
original position and follow it in the exploded view. They are drawn on top of
the model so they stay readable from every direction.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional, Sequence

import numpy as np
from OCC.Core.AIS import AIS_Shape, AIS_TextLabel
from OCC.Core.Aspect import Aspect_TODT_SUBTITLE
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from OCC.Core.Graphic3d import Graphic3d_HTA_LEFT, Graphic3d_TOSM_UNLIT, Graphic3d_VTA_BOTTOM
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core import measure as M
from cadviewer.core.sidecar import Annotation
from cadviewer.ui.measure.presentation import make_line, make_marker
from cadviewer.ui.viewer import ViewerTool, ViewerWidget, qcolor_to_occ

log = logging.getLogger(__name__)

UID_ROLE = Qt.ItemDataRole.UserRole
#: Annotation creation modes (and the kinds they create).
MODES = ("note", "arrow", "circle", "highlight")
GRAB_PIXELS = 10
LABEL_TEXT_COLOR = (0.08, 0.08, 0.08)

Offsets = Callable[[str], tuple[float, float, float]]


def _p(v: Sequence[float]) -> gp_Pnt:
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def world_points(a: Annotation, offset: Sequence[float]) -> list[np.ndarray]:
    """The annotation's points where they are shown (part offset applied)."""
    return [np.add(p, offset) for p in a.points]


def label_position(a: Annotation, offset: Sequence[float]) -> Optional[np.ndarray]:
    """Where a note's text (or an arrow's text) is drawn."""
    pts = world_points(a, offset)
    if not pts:
        return None
    if a.kind == "note":
        return pts[0] + np.asarray(a.label_offset)
    return pts[0]


class AnnotationPresentation:
    """The 3D objects of one annotation."""

    def __init__(self, viewer: ViewerWidget, annotation: Annotation) -> None:
        self.viewer = viewer
        self.annotation = annotation
        self.objects: list = []

    def build(self, offset: Sequence[float]) -> None:
        """(Re)create the objects at the part's current position."""
        self.remove()
        a = self.annotation
        pts = world_points(a, offset)
        objs: list = []
        color = tuple(a.color)
        try:
            if a.kind == "note" and pts:
                label = label_position(a, offset)
                objs.append(make_marker(pts[0], color, 3.0))
                objs.append(make_line(pts[0], label, color, 1.5))
                objs.append(_text_label(a.text or "…", label, color))
            elif a.kind == "arrow" and len(pts) >= 2:
                objs.append(make_line(pts[0], pts[1], color, 2.5))
                head = _arrow_head(pts[0], pts[1], color)
                if head is not None:
                    objs.append(head)
                if a.text:
                    objs.append(_text_label(a.text, pts[0], color))
            elif a.kind in ("circle", "highlight") and pts and a.radius > 0:
                objs.append(_circle(pts[0], a.normal, a.radius, color, 3.0))
                if a.kind == "highlight":
                    objs.append(_disc(pts[0], a.normal, a.radius, color))
                if a.text:
                    edge = pts[0] + _in_plane(a.normal) * a.radius
                    objs.append(_text_label(a.text, edge, color))
        except Exception:  # noqa: BLE001 - one broken annotation must not stop the program
            log.exception("Cannot draw annotation %s", a.uid)
        self.objects = [o for o in objs if o is not None]
        for obj in self.objects:
            self.viewer.add_overlay(obj)
        if not a.visible:
            for obj in self.objects:
                self.viewer.set_overlay_visible(obj, False)

    def set_visible(self, visible: bool) -> None:
        """Hide or show without recreating the objects."""
        for obj in self.objects:
            self.viewer.set_overlay_visible(obj, visible)

    def remove(self) -> None:
        """Take the objects out of the view."""
        for obj in self.objects:
            self.viewer.remove_overlay(obj)
        self.objects = []


def _in_plane(normal: Sequence[float]) -> np.ndarray:
    n = np.asarray(normal, float)
    n = n / (np.linalg.norm(n) or 1.0)
    helper = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(n, helper)
    return u / np.linalg.norm(u)


def _text_label(text: str, at: Sequence[float], color) -> AIS_TextLabel:
    label = AIS_TextLabel()
    label.SetText(text)
    label.SetPosition(_p(at))
    label.SetColor(qcolor_to_occ(LABEL_TEXT_COLOR))
    label.SetHeight(15)
    label.SetFont("sans-serif")
    label.SetHJustification(Graphic3d_HTA_LEFT)
    label.SetVJustification(Graphic3d_VTA_BOTTOM)
    label.SetDisplayType(Aspect_TODT_SUBTITLE)
    label.SetColorSubTitle(qcolor_to_occ(color))
    return label


def _circle(centre, normal, radius: float, color, width: float) -> Optional[AIS_Shape]:
    circ = gp_Circ(gp_Ax2(_p(centre), gp_Dir(*map(float, normal))), float(radius))
    edge = BRepBuilderAPI_MakeEdge(circ).Edge()
    ais = AIS_Shape(edge)
    ais.SetColor(qcolor_to_occ(color))
    ais.SetWidth(width)
    return ais


def _disc(centre, normal, radius: float, color) -> Optional[AIS_Shape]:
    circ = gp_Circ(gp_Ax2(_p(centre), gp_Dir(*map(float, normal))), float(radius))
    wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    BRepMesh_IncrementalMesh(face, radius * 0.01, False, 0.2)  # automatic meshing is off in the viewer
    ais = AIS_Shape(face)
    drawer = ais.Attributes()
    drawer.SetupOwnShadingAspect()
    drawer.ShadingAspect().Aspect().SetShadingModel(Graphic3d_TOSM_UNLIT)  # true colour, no glare
    ais.SetColor(qcolor_to_occ(color))
    ais.SetTransparency(0.6)
    ais.Attributes().SetFaceBoundaryDraw(False)
    return ais


def _arrow_head(tail, head, color) -> Optional[AIS_Shape]:
    direction = np.subtract(head, tail)
    length = float(np.linalg.norm(direction))
    if length < 1e-9:
        return None
    direction /= length
    size = max(length * 0.12, 0.5)
    base = np.asarray(head, float) - direction * size
    cone = BRepPrimAPI_MakeCone(gp_Ax2(_p(base), gp_Dir(*direction)), size * 0.4, 0.0, size).Shape()
    BRepMesh_IncrementalMesh(cone, size * 0.02, False, 0.3)
    ais = AIS_Shape(cone)
    ais.SetColor(qcolor_to_occ(color))
    return ais


class AnnotationSet(QObject):
    """The annotations of one tab.

    Signals:
        changed: annotations were added, edited or deleted.
    """

    changed = Signal()

    def __init__(self, viewer: ViewerWidget, offsets: Offsets, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.offsets = offsets
        self.items: list[Annotation] = []
        self._presentations: dict[str, AnnotationPresentation] = {}

    def get(self, uid: str) -> Optional[Annotation]:
        """Annotation by id."""
        return next((a for a in self.items if a.uid == uid), None)

    def offset(self, a: Annotation) -> tuple[float, float, float]:
        """Current displacement of the part an annotation is attached to."""
        return self.offsets(a.part) if a.part else (0.0, 0.0, 0.0)

    def anchor(self, a: Annotation) -> np.ndarray:
        """World position of the annotation's first point, where its part is shown now."""
        return np.add(a.points[0], self.offset(a))

    def add(self, a: Annotation) -> None:
        """Add and show an annotation."""
        self.items.append(a)
        pres = AnnotationPresentation(self.viewer, a)
        self._presentations[a.uid] = pres
        pres.build(self.offset(a))
        self.changed.emit()

    def update(self, a: Annotation) -> None:
        """Redraw after editing an annotation's fields."""
        pres = self._presentations.get(a.uid)
        if pres is not None:
            pres.build(self.offset(a))
            self.changed.emit()

    def remove(self, uid: str) -> None:
        """Delete an annotation."""
        a = self.get(uid)
        if a is None:
            return
        self.items.remove(a)
        pres = self._presentations.pop(uid, None)
        if pres is not None:
            pres.remove()
        self.changed.emit()

    def clear(self) -> None:
        """Delete all annotations."""
        for pres in self._presentations.values():
            pres.remove()
        self._presentations.clear()
        self.items.clear()
        self.changed.emit()

    def set_visible(self, uid: str, visible: bool) -> None:
        """Show or hide an annotation."""
        a = self.get(uid)
        if a is not None and a.visible != visible:
            a.visible = visible
            self._presentations[uid].set_visible(visible)
            self.changed.emit()

    def follow_parts(self) -> None:
        """Move annotations with their parts (after the exploded view changed)."""
        for a in self.items:
            if a.part:
                self._presentations[a.uid].build(self.offset(a))

    def remove_presentations(self) -> None:
        """Remove all 3D objects (before the view closes)."""
        for pres in self._presentations.values():
            pres.remove()

    # ------------------------------------------------------------------ dragging handles
    def handles(self) -> list[tuple[str, str, np.ndarray]]:
        """Draggable points: (annotation uid, handle name, world position)."""
        result = []
        for a in self.items:
            if not a.visible:
                continue
            offset = self.offset(a)
            pts = world_points(a, offset)
            if a.kind == "note" and pts:
                result.append((a.uid, "label", label_position(a, offset)))
            elif a.kind == "arrow":
                result.extend((a.uid, f"p{i}", p) for i, p in enumerate(pts))
            elif pts:
                result.append((a.uid, "p0", pts[0]))
        return result

    def move_handle(self, uid: str, handle: str, world: Sequence[float]) -> None:
        """Move a handle to a new world position."""
        a = self.get(uid)
        if a is None:
            return
        offset = np.asarray(self.offset(a), float)
        if handle == "label":
            a.label_offset = tuple(float(v) for v in np.subtract(world, np.add(a.points[0], offset)))
        else:
            index = int(handle[1:])
            a.points[index] = tuple(float(v) for v in np.subtract(world, offset))
        self.update(a)


def _view_plane_point(viewer: ViewerWidget, pos: QPoint, through: Sequence[float]) -> Optional[np.ndarray]:
    """Point under the cursor on the screen-parallel plane through ``through``."""
    ray = viewer.ray(pos)
    if ray is None:
        return None
    hit = M.ray_plane(ray[0], ray[1], through, viewer.view_direction())
    return None if hit is None else np.asarray(hit, float)


class AnnotationDragTool(ViewerTool):
    """Drag note texts, arrow ends and circle centres."""

    def __init__(self, annotations: AnnotationSet) -> None:
        self.annotations = annotations
        self._drag: Optional[tuple[str, str, np.ndarray, np.ndarray]] = None

    def _grab(self, viewer: ViewerWidget, pos: QPoint) -> Optional[tuple[str, str, np.ndarray]]:
        best, best_px = None, float(GRAB_PIXELS)
        for uid, handle, world in self.annotations.handles():
            screen = viewer.project(world)
            if screen is None:
                continue
            if handle == "label":  # the whole text box can be grabbed
                a = self.annotations.get(uid)
                lines = (a.text or "…").splitlines() or [""]
                width = 8 * max(len(line) for line in lines) + 10
                height = 19 * len(lines) + 6
                if (
                    screen.x() - 4 <= pos.x() <= screen.x() + width
                    and screen.y() - height <= pos.y() <= screen.y() + 4
                ):
                    return uid, handle, world
                continue
            px = float(np.hypot(screen.x() - pos.x(), screen.y() - pos.y()))
            if px < best_px:
                best, best_px = (uid, handle, world), px
        return best

    def hover(self, viewer: ViewerWidget, pos: QPoint) -> None:
        if self._grab(viewer, pos) is not None:
            viewer.setCursor(Qt.CursorShape.OpenHandCursor)
        elif viewer.cursor().shape() == Qt.CursorShape.OpenHandCursor:
            viewer.unsetCursor()

    def mouse_press(self, viewer: ViewerWidget, pos: QPoint, event) -> bool:
        grab = self._grab(viewer, pos)
        if grab is None:
            return False
        uid, handle, world = grab
        at = _view_plane_point(viewer, pos, world)
        # keep the distance between the cursor and the handle, so the text does not jump
        delta = np.asarray(world, float) - at if at is not None else np.zeros(3)
        self._drag = (uid, handle, np.asarray(world, float), delta)
        viewer.setCursor(Qt.CursorShape.ClosedHandCursor)
        return True

    def mouse_move(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        if self._drag is None:
            return
        uid, handle, start, delta = self._drag
        point = _view_plane_point(viewer, pos, start)
        if point is not None:
            self.annotations.move_handle(uid, handle, point + delta)

    def mouse_release(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        self._drag = None
        viewer.unsetCursor()


class AnnotationTool(QObject, ViewerTool):
    """Creates annotations by clicking in the 3D view.

    Signals:
        hint: status bar text.
    """

    hint = Signal(str)
    wants_clicks = True

    def __init__(
        self,
        viewer: ViewerWidget,
        annotations: AnnotationSet,
        part_key: Callable[[object], str],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.annotations = annotations
        self.part_key = part_key
        self.mode = "note"
        self.active = False
        self._first: Optional[tuple[np.ndarray, str, np.ndarray]] = None  # world, part, offset
        self.ask_text: Callable[[str, str], Optional[str]] = self._ask_text

    def activate(self, mode: str) -> None:
        """Start creating annotations of a kind (one of :data:`MODES`)."""
        self.mode = mode
        self._first = None
        if not self.active:
            self.active = True
            self.viewer.add_tool(self)
        self.hint.emit(self.step_hint())

    def deactivate(self) -> None:
        """Stop creating annotations."""
        if self.active:
            self.active = False
            self._first = None
            self.viewer.remove_tool(self)

    def reset(self) -> None:
        """Forget the first click of an unfinished arrow or circle."""
        self._first = None

    @property
    def pending(self) -> bool:
        """True after the first of two clicks."""
        return self._first is not None

    def step_hint(self) -> str:
        """What to click next."""
        if self.mode == "note":
            return self.tr("Note: click the point on the model the note refers to")
        if self.mode == "arrow":
            return (
                self.tr("Arrow: click the point on the model the arrow points to")
                if self._first is None
                else self.tr("Arrow: click where the arrow starts")
            )
        what = self.tr("Circle") if self.mode == "circle" else self.tr("Highlight")
        return (
            self.tr("%1: click the centre of the area").replace("%1", what)
            if self._first is None
            else self.tr("%1: click to set the size").replace("%1", what)
        )

    def key_press(self, viewer: ViewerWidget, event) -> bool:
        if event.key() == Qt.Key.Key_Escape and self._first is not None:
            self._first = None
            self.hint.emit(self.step_hint())
            return True
        return False

    def _ask_text(self, title: str, text: str) -> Optional[str]:
        value, ok = QInputDialog.getMultiLineText(self.viewer.window(), title, self.tr("Text:"), text)
        return value if ok else None

    def _model_point(self, pos: QPoint) -> Optional[tuple[np.ndarray, str, np.ndarray]]:
        det = self.viewer.detect(pos)
        if det is None or det.point is None:
            return None
        part = self.part_key(det.obj) if det.obj is not None else ""
        offset = np.asarray(det.obj.offset if det.obj is not None else (0.0, 0.0, 0.0), float)
        return np.asarray(det.point, float), part, offset

    def click(self, viewer: ViewerWidget, pos: QPoint, modifiers) -> None:
        if self._first is None:
            hit = self._model_point(pos)
            if hit is None:
                self.hint.emit(self.tr("Please click on the model. %1").replace("%1", self.step_hint()))
                return
            if self.mode == "note":
                self._create_note(*hit)
                return
            self._first = hit
            self.hint.emit(self.step_hint())
            return
        world, part, offset = self._first
        if self.mode == "arrow":
            # first click: the tip on the model; second click: the tail, usually in empty space
            tail = _view_plane_point(viewer, pos, world)
            if tail is None or np.linalg.norm(tail - world) < 1e-6:
                return
            a = Annotation("arrow", points=[tuple(tail - offset), tuple(world - offset)], part=part)
        else:
            edge = _view_plane_point(viewer, pos, world)
            if edge is None:
                return
            radius = float(np.linalg.norm(edge - world))
            if radius < 1e-6:
                return
            normal = tuple(-np.asarray(viewer.view_direction(), float))
            a = Annotation(self.mode, points=[tuple(world - offset)], part=part, radius=radius, normal=normal)
        self._first = None
        self.annotations.add(a)
        self.hint.emit(self.tr("Annotation added. %1").replace("%1", self.step_hint()))

    def _create_note(self, world: np.ndarray, part: str, offset: np.ndarray) -> None:
        text = self.ask_text(self.tr("New Note"), "")
        if text is None:
            self.hint.emit(self.step_hint())
            return
        screen = self.viewer.project(world)
        label = None
        if screen is not None:
            label = _view_plane_point(self.viewer, screen.toPoint() + QPoint(60, -50), world)
        label_offset = tuple(label - world) if label is not None else (10.0, 0.0, 10.0)
        a = Annotation(
            "note",
            text=text.strip(),
            points=[tuple(world - offset)],
            part=part,
            label_offset=label_offset,
        )
        self.annotations.add(a)
        self.hint.emit(self.tr("Note added. Drag its text to move it. %1").replace("%1", self.step_hint()))


class AnnotationsPanel(QWidget):
    """Dock contents: annotation tools and the list of annotations."""

    def __init__(self, tool_actions: list, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.aset: Optional[AnnotationSet] = None
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        tools = QGridLayout()
        for i, action in enumerate(tool_actions):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            tools.addWidget(button, i // 2, i % 2)
        layout.addLayout(tools)
        self.table = QTreeWidget()
        self.table.setColumnCount(2)
        self.table.setHeaderLabels([self.tr("Text"), self.tr("Type")])
        self.table.setRootIsDecorated(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.edit_button = QPushButton(self.tr("Edit Text…"))
        self.edit_button.clicked.connect(self.edit_text)
        self.color_button = QPushButton(self.tr("Colour…"))
        self.color_button.clicked.connect(self.change_color)
        self.delete_button = QPushButton(self.tr("Delete"))
        self.delete_button.clicked.connect(self.delete_selected)
        self.clear_button = QPushButton(self.tr("Delete All"))
        self.clear_button.clicked.connect(self.clear_all)
        for b in (self.edit_button, self.color_button, self.delete_button, self.clear_button):
            buttons.addWidget(b)
        layout.addLayout(buttons)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.set_annotations(None)

    def kind_names(self) -> dict[str, str]:
        """Translated names of the annotation kinds."""
        return {
            "note": self.tr("Note"),
            "arrow": self.tr("Arrow"),
            "circle": self.tr("Circle"),
            "highlight": self.tr("Highlight"),
        }

    def set_annotations(self, aset: Optional[AnnotationSet]) -> None:
        """Show the annotations of the current tab."""
        if self.aset is not None:
            try:
                self.aset.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
        self.aset = aset
        if aset is not None:
            aset.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Show the current list (rows are updated in place when possible)."""
        self._updating = True
        try:
            items = self.aset.items if self.aset is not None else []
            rows = [self.table.topLevelItem(i) for i in range(self.table.topLevelItemCount())]
            if [r.data(0, UID_ROLE) for r in rows] != [a.uid for a in items]:
                self.table.clear()
                rows = []
                for a in items:
                    item = QTreeWidgetItem()
                    item.setData(0, UID_ROLE, a.uid)
                    item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsEditable
                        | Qt.ItemFlag.ItemIsUserCheckable
                    )
                    self.table.addTopLevelItem(item)
                    rows.append(item)
            names = self.kind_names()
            for item, a in zip(rows, items):
                text = a.text.replace("\n", " ")
                if item.text(0) != text:
                    item.setText(0, text)
                if item.text(1) != names[a.kind]:
                    item.setText(1, names[a.kind])
                state = Qt.CheckState.Checked if a.visible else Qt.CheckState.Unchecked
                if item.checkState(0) != state:
                    item.setCheckState(0, state)
                item.setToolTip(0, a.text)
        finally:
            self._updating = False
        self._update_buttons()

    def _update_buttons(self) -> None:
        has = bool(self.aset and self.aset.items)
        selected = bool(self.table.selectedItems())
        self.edit_button.setEnabled(len(self.table.selectedItems()) == 1)
        self.color_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)
        self.clear_button.setEnabled(has)

    def _selected(self) -> list[Annotation]:
        if self.aset is None:
            return []
        return [a for a in (self.aset.get(i.data(0, UID_ROLE)) for i in self.table.selectedItems()) if a]

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating or self.aset is None or column != 0:
            return
        uid = item.data(0, UID_ROLE)
        text = item.text(0)
        visible = item.checkState(0) == Qt.CheckState.Checked
        a = self.aset.get(uid)
        if a is None:
            return
        if text != a.text.replace("\n", " "):
            a.text = text
            self.aset.update(a)
        self.aset.set_visible(uid, visible)

    def edit_text(self) -> None:
        """Edit the text of the selected annotation (several lines possible)."""
        sel = self._selected()
        if len(sel) != 1:
            return
        a = sel[0]
        value, ok = QInputDialog.getMultiLineText(self, self.tr("Edit Text"), self.tr("Text:"), a.text)
        if ok:
            a.text = value.strip()
            self.aset.update(a)

    def change_color(self) -> None:
        """Choose a colour for the selected annotations."""
        sel = self._selected()
        if not sel:
            return
        color = QColorDialog.getColor(QColor.fromRgbF(*sel[0].color), self, self.tr("Annotation Colour"))
        if color.isValid():
            for a in sel:
                a.color = (color.redF(), color.greenF(), color.blueF())
                self.aset.update(a)

    def delete_selected(self) -> None:
        """Delete the selected annotations."""
        for a in self._selected():
            self.aset.remove(a.uid)

    def clear_all(self) -> None:
        """Delete all annotations of the tab (asks first)."""
        if self.aset is None or not self.aset.items:
            return
        answer = QMessageBox.question(
            self, self.tr("Delete All"), self.tr("Delete all annotations of this tab?")
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.aset.clear()
