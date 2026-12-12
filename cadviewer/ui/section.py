"""Section view: up to three clipping planes with filled cut surfaces, a panel and dragging."""

from __future__ import annotations

import logging
import time
from typing import Optional

import numpy as np
from OCC.Core.AIS import AIS_Shape
from OCC.Core.Aspect import Aspect_HS_DIAGONAL_45_WIDE, Aspect_TOL_SOLID
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt
from OCC.Core.Graphic3d import (
    Graphic3d_ClipPlane,
    Graphic3d_MaterialAspect,
    Graphic3d_NameOfMaterial_Plastified,
)
from OCC.Core.Prs3d import Prs3d_LineAspect
from OCC.Core.TopAbs import TopAbs_FACE
from PySide6.QtCore import QCoreApplication, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core import measure as M
from cadviewer.core.geometry import BBox, bounding_box
from cadviewer.core.model import ModelKind
from cadviewer.core.section import MAX_PLANES, SectionPlane, cut_outline, plane_rectangle
from cadviewer.core.units import from_unit, to_unit
from cadviewer.ui.measure.tool import Pick
from cadviewer.ui.shell.widgets import EmptyState, icon_button, panel_layout, refresh_icon_buttons
from cadviewer.ui.theme import icon
from cadviewer.ui.viewer import SceneObject, ViewerTool, ViewerWidget, qcolor_to_occ

log = logging.getLogger(__name__)

PLANE_COLOR = (0.95, 0.55, 0.1)
OUTLINE_COLOR = (0.1, 0.1, 0.1)
#: Colour of the cut surfaces when they are not shown in the part colours.
CAP_COLOR = (0.85, 0.2, 0.15)
#: Grab a plane's frame within this distance (screen pixels).
GRAB_PIXELS = 8
SLIDER_STEPS = 1000


class SectionManager(QObject):
    """The section planes of one tab and their 3D presentation.

    Signals:
        planesChanged: planes were added or removed (the panel rebuilds its rows).
        planeMoved: (index) offset, flip or enabled state of a plane changed.
    """

    planesChanged = Signal()
    planeMoved = Signal(int)

    def __init__(self, viewer: ViewerWidget, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.planes: list[SectionPlane] = []
        self._clips: list[Graphic3d_ClipPlane] = []
        self._frames: list[list] = []  # per plane: AIS objects of the plane rectangle
        self._outlines: list = []  # AIS objects of the cut edges
        self.show_planes = True
        self.hatch = False
        self.fill = True
        self.cap_color: Optional[tuple[float, float, float]] = CAP_COLOR
        self.dragging = False
        self.drag_tool = SectionDragTool(self)
        self._outline_timer = QTimer(self)
        self._outline_timer.setSingleShot(True)
        self._outline_timer.setInterval(200)
        self._outline_timer.timeout.connect(self.update_outlines)
        self._outline_jobs: list = []
        self._outline_step = QTimer(self)
        self._outline_step.setInterval(0)
        self._outline_step.timeout.connect(self._outline_batch)
        self._object_boxes: dict[int, tuple] = {}
        self._bbox: Optional[BBox] = None

    # ------------------------------------------------------------------ model extent
    def model_bbox(self) -> Optional[BBox]:
        """Bounding box of all models in the tab (cached until planes are rebuilt)."""
        if self._bbox is None:
            shapes = [self.viewer.placed_shape(o) for o in self.viewer.objects if o.node.shape is not None]
            self._bbox = bounding_box(shapes) if shapes else None
        return self._bbox

    def invalidate_bbox(self) -> None:
        """Forget the cached extent (after models were added or rescaled)."""
        self._bbox = None
        if self.planes:
            self._apply(rebuild_frames=True)

    def offset_range(self, index: int) -> tuple[float, float]:
        """Slider range of a plane (mm)."""
        return self.planes[index].offset_range(self.model_bbox())

    # ------------------------------------------------------------------ editing
    def add_axis_plane(self, axis: str) -> Optional[int]:
        """Add a plane perpendicular to x, y or z through the model centre."""
        if len(self.planes) >= MAX_PLANES:
            return None
        plane = SectionPlane.for_axis(axis)
        lo, hi = plane.offset_range(self.model_bbox())
        plane.offset = (lo + hi) / 2
        return self._add(plane)

    def add_custom_plane(self, point, normal) -> Optional[int]:
        """Add a plane through a point with a normal (from a flat face)."""
        if len(self.planes) >= MAX_PLANES:
            return None
        return self._add(SectionPlane.custom(point, normal))

    def _add(self, plane: SectionPlane) -> int:
        self.planes.append(plane)
        if self.drag_tool not in self.viewer.tools:
            self.viewer.add_tool(self.drag_tool)
        self._apply(rebuild_frames=True)
        self.planesChanged.emit()
        return len(self.planes) - 1

    def remove_plane(self, index: int) -> None:
        """Delete a plane."""
        if 0 <= index < len(self.planes):
            del self.planes[index]
            if not self.planes:
                self.viewer.remove_tool(self.drag_tool)
            self._apply(rebuild_frames=True)
            self.planesChanged.emit()

    def clear(self) -> None:
        """Delete all planes."""
        self.planes.clear()
        self.viewer.remove_tool(self.drag_tool)
        self._apply(rebuild_frames=True)
        self.planesChanged.emit()

    def set_planes(self, planes: list[SectionPlane]) -> None:
        """Replace all planes (e.g. when restoring a saved view)."""
        self.planes = [SectionPlane.from_dict(p.to_dict()) for p in planes[:MAX_PLANES]]
        if self.planes:
            self.viewer.add_tool(self.drag_tool)
        else:
            self.viewer.remove_tool(self.drag_tool)
        self._apply(rebuild_frames=True)
        self.planesChanged.emit()

    def set_offset(self, index: int, offset: float, interactive: bool = False) -> None:
        """Move a plane. ``interactive`` (dragging) postpones the cut outlines."""
        plane = self.planes[index]
        if abs(plane.offset - offset) < 1e-12:
            return
        plane.offset = offset
        self.dragging = interactive
        self._apply()
        self.planeMoved.emit(index)

    def set_flipped(self, index: int, flipped: bool) -> None:
        """Show the other side of a plane."""
        self.planes[index].flipped = flipped
        self._apply()
        self.planeMoved.emit(index)

    def set_enabled(self, index: int, enabled: bool) -> None:
        """Switch a plane on or off without deleting it."""
        self.planes[index].enabled = enabled
        self._apply(rebuild_frames=True)
        self.planeMoved.emit(index)

    def set_show_planes(self, show: bool) -> None:
        """Show or hide the orange plane frames."""
        self.show_planes = show
        self._apply(rebuild_frames=True)

    def set_cap_color(self, color: Optional[tuple[float, float, float]]) -> None:
        """Fill cut surfaces in one colour, or (None) in the colour of each part."""
        self.cap_color = color
        self._apply(rebuild_clips=True)

    def set_fill(self, fill: bool) -> None:
        """Fill the cut surfaces (off: faster drawing of very large assemblies)."""
        self.fill = fill
        self._apply(rebuild_clips=True)

    def set_hatch(self, hatch: bool) -> None:
        """Hatch the cut surfaces."""
        self.hatch = hatch
        self._apply(rebuild_clips=True)

    def shutdown(self) -> None:
        """Remove all 3D helper objects (before the view is closed)."""
        self._outline_timer.stop()
        self._outline_step.stop()
        self._outline_jobs = []
        self._clear_outlines()
        for objs in self._frames:
            for obj in objs:
                self.viewer.remove_overlay(obj)
        self._frames = []

    def active_planes(self) -> list[tuple[int, SectionPlane]]:
        """Enabled planes with their index."""
        return [(i, p) for i, p in enumerate(self.planes) if p.enabled]

    # ------------------------------------------------------------------ presentation
    def _apply(self, rebuild_frames: bool = False, rebuild_clips: bool = False) -> None:
        active = [p for _, p in self.active_planes()]
        if rebuild_clips or len(self._clips) != len(active):
            self._clips = [self._make_clip() for _ in active]
            for clip, plane in zip(self._clips, active):
                self._set_equation(clip, plane)
            self.viewer.set_clip_planes(self._clips)
        else:
            for clip, plane in zip(self._clips, active):
                self._set_equation(clip, plane)
            self.viewer.redraw()
        self._update_frames(rebuild_frames)
        self._outline_step.stop()
        self._outline_jobs = []
        self._clear_outlines()
        if active:
            self._outline_timer.start()

    def _make_clip(self) -> Graphic3d_ClipPlane:
        clip = Graphic3d_ClipPlane()
        clip.SetCapping(self.fill)
        clip.SetUseObjectTexture(False)
        if self.cap_color is None:
            clip.SetUseObjectMaterial(True)  # cut surfaces in the colour of each part
        else:
            clip.SetUseObjectMaterial(False)
            material = Graphic3d_MaterialAspect(Graphic3d_NameOfMaterial_Plastified)
            material.SetColor(qcolor_to_occ(self.cap_color))
            clip.SetCappingMaterial(material)
            clip.SetCappingColor(qcolor_to_occ(self.cap_color))
        if self.hatch:
            clip.SetCappingHatch(Aspect_HS_DIAGONAL_45_WIDE)
            clip.SetCappingHatchOn()
        else:
            clip.SetCappingHatchOff()
        return clip

    @staticmethod
    def _set_equation(clip: Graphic3d_ClipPlane, plane: SectionPlane) -> None:
        keep = -np.asarray(plane.cut_normal)
        clip.SetEquation(gp_Pln(gp_Pnt(*plane.origin), gp_Dir(*keep)))

    def _update_frames(self, rebuild: bool) -> None:
        for objs in self._frames:
            for obj in objs:
                self.viewer.remove_overlay(obj)
        self._frames = []
        if not self.show_planes:
            return
        bbox = self.model_bbox()
        for _, plane in self.active_planes():
            corners = plane_rectangle(plane, bbox)
            poly = BRepBuilderAPI_MakePolygon()
            for c in corners:
                poly.Add(gp_Pnt(*c))
            poly.Close()
            wire = poly.Wire()
            border = AIS_Shape(wire)
            border.SetColor(qcolor_to_occ(PLANE_COLOR))
            border.SetWidth(2.5)
            face = AIS_Shape(BRepBuilderAPI_MakeFace(wire, True).Face())
            face.SetColor(qcolor_to_occ(PLANE_COLOR))
            face.SetTransparency(0.85)
            face.Attributes().SetFaceBoundaryDraw(False)
            objs = [face, border]
            for obj in objs:
                self.viewer.add_overlay(obj, topmost=False)
            self._frames.append(objs)

    def frame_corners(self) -> list[tuple[int, list]]:
        """Plane index and rectangle corners of each shown plane frame."""
        if not self.show_planes:
            return []
        bbox = self.model_bbox()
        return [(i, plane_rectangle(p, bbox)) for i, p in self.active_planes()]

    def _clear_outlines(self) -> None:
        for obj in self._outlines:
            self.viewer.remove_overlay(obj)
        self._outlines = []

    def update_outlines(self, blocking: bool = False) -> None:
        """Draw the edges where the planes cut the visible parts (pickable for measuring).

        The outlines are computed a few parts at a time between other events, so the
        window stays responsive with large assemblies. ``blocking`` computes them all
        at once (tests).
        """
        self._clear_outlines()
        self._outline_jobs = []
        self._outline_step.stop()
        if self.dragging or not self.viewer.objects:
            return
        active = self.active_planes()
        for _, plane in active:
            others = [c for c, (_, p) in zip(self._clips, active) if p is not plane]
            for obj in self.viewer.objects:
                if obj.visible and obj.document.kind != ModelKind.DRAWING and self._bbox_hit(obj, plane):
                    self._outline_jobs.append((plane, obj, others))
        if blocking:
            while self._outline_jobs:
                self._outline_batch(budget=None)
        elif self._outline_jobs:
            self._outline_step.start()

    def _outline_batch(self, budget: Optional[float] = 0.04) -> None:
        """Compute outlines until ``budget`` seconds are used (None: one job)."""
        start = time.perf_counter()
        while self._outline_jobs:
            plane, obj, others = self._outline_jobs.pop(0)
            self._add_outline(plane, obj, others)
            if budget is None or time.perf_counter() - start > budget:
                break
        if not self._outline_jobs:
            self._outline_step.stop()
            self.viewer.redraw()  # one repaint when all outlines are ready

    def _add_outline(self, plane: SectionPlane, obj: SceneObject, others: list) -> None:
        try:
            if obj.node.mesh is not None:
                vertices = obj.node.mesh.vertices + np.asarray(obj.offset, float)
                edges = cut_outline(plane, mesh=(vertices, obj.node.mesh.faces))
            else:
                edges = cut_outline(plane, shape=self.viewer.placed_shape(obj))
        except Exception:  # noqa: BLE001 - a failed outline must not stop the program
            log.exception("Section outline failed for %s", obj.node.name)
            return
        if edges is None:
            return
        ais = AIS_Shape(edges)
        ais.SetColor(qcolor_to_occ(OUTLINE_COLOR))
        ais.SetWidth(2.0)
        aspect = Prs3d_LineAspect(qcolor_to_occ(OUTLINE_COLOR), Aspect_TOL_SOLID, 2.0)
        ais.Attributes().SetWireAspect(aspect)
        self.viewer.add_overlay(ais, pickable=True, topmost=False, redraw=False)
        if others:  # an outline is cut by the other planes, not by its own
            self.viewer.clip_overlay(ais, others)
        self._outlines.append(ais)

    def _bbox_hit(self, obj: SceneObject, plane: SectionPlane) -> bool:
        shape = obj.node.shape
        if shape is None:
            return False
        key = id(obj)
        cached = self._object_boxes.get(key)
        if cached is None or cached[0] is not shape or cached[2] != tuple(obj.offset):
            cached = (shape, bounding_box([self.viewer.placed_shape(obj)]), tuple(obj.offset))
            self._object_boxes[key] = cached
        box = cached[1]
        if box is None:
            return False
        (x0, y0, z0), (x1, y1, z1) = box
        corners = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
        d = (corners - np.asarray(plane.origin)) @ np.asarray(plane.normal)
        return bool(d.min() <= 1e-9 and d.max() >= -1e-9)

    # ------------------------------------------------------------------ measuring on cut surfaces
    def pick_cap(self, pos: QPoint) -> Optional[Pick]:
        """Point on a filled cut surface under the cursor (for the measuring tools)."""
        active = self.active_planes()
        if not active:
            return None
        ray = self.viewer.ray(pos)
        if ray is None:
            return None
        origin, direction = ray
        best: Optional[tuple[float, Pick]] = None
        for _, plane in active:
            hit = M.ray_plane(origin, direction, plane.origin, plane.normal)
            if hit is None:
                continue
            if not all(p.kept(hit) for _, p in active if p is not plane):
                continue
            depth = float(np.dot(np.subtract(hit, origin), direction))
            if best is not None and depth >= best[0]:
                continue
            for obj in self.viewer.objects:
                if not obj.visible or obj.node.mesh is not None or obj.document.kind != ModelKind.BREP:
                    continue
                if M.point_inside(self.viewer.placed_shape(obj), hit, 1e-4):
                    best = (depth, Pick(point=tuple(hit), snap="point", obj=obj))
                    break
        return best[1] if best else None


class SectionDragTool(ViewerTool):
    """Drag a section plane by its orange frame."""

    def __init__(self, manager: SectionManager) -> None:
        self.manager = manager
        self._drag: Optional[tuple[int, QPoint, float, np.ndarray, float]] = None

    def _grab(self, viewer: ViewerWidget, pos: QPoint) -> Optional[int]:
        best, best_px = None, float(GRAB_PIXELS)
        for index, corners in self.manager.frame_corners():
            pts = [viewer.project(c) for c in corners]
            if any(p is None for p in pts):
                continue
            screen = [np.array([p.x(), p.y()]) for p in pts]
            q = np.array([pos.x(), pos.y()], float)
            for a, b in zip(screen, screen[1:] + screen[:1]):
                ab = b - a
                t = 0.0 if ab @ ab < 1e-9 else float(np.clip((q - a) @ ab / (ab @ ab), 0, 1))
                px = float(np.linalg.norm(q - (a + t * ab)))
                if px < best_px:
                    best, best_px = index, px
        return best

    def hover(self, viewer: ViewerWidget, pos: QPoint) -> None:
        if self._grab(viewer, pos) is not None:
            viewer.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            viewer.unsetCursor()

    def leave(self, viewer: ViewerWidget) -> None:
        viewer.unsetCursor()

    def mouse_press(self, viewer: ViewerWidget, pos: QPoint, event) -> bool:
        index = self._grab(viewer, pos)
        if index is None:
            return False
        plane = self.manager.planes[index]
        # screen direction in which the plane moves: project a step along the normal
        step = max(viewer.pixel_size(plane.origin) * 50.0, 1e-6)
        a = viewer.project(plane.origin)
        b = viewer.project(np.add(plane.origin, np.multiply(plane.normal, step)))
        if a is None or b is None:
            return False
        screen = np.array([b.x() - a.x(), b.y() - a.y()])
        if float(screen @ screen) < 4.0:  # looking along the normal: cannot drag
            return False
        self._drag = (index, pos, plane.offset, screen, step)
        return True

    def mouse_move(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        if self._drag is None:
            return
        index, start, offset0, screen, step = self._drag
        delta = np.array([pos.x() - start.x(), pos.y() - start.y()], float)
        moved = float(delta @ screen / (screen @ screen)) * step
        lo, hi = self.manager.offset_range(index)
        self.manager.set_offset(index, float(np.clip(offset0 + moved, lo, hi)), interactive=True)

    def mouse_release(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        if self._drag is not None:
            self._drag = None
            self.manager.dragging = False
            self.manager.update_outlines()


class FacePickTool(QObject, ViewerTool):
    """One click on a flat face to create a custom section plane."""

    picked = Signal(object, object)  # point, outward normal
    rejected = Signal()
    wants_clicks = True

    def __init__(self, viewer: ViewerWidget, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer

    def start(self) -> None:
        """Wait for a click on a face."""
        self.viewer.set_subshape_picking(True)
        self.viewer.add_tool(self)

    def stop(self) -> None:
        """Stop waiting."""
        if self in self.viewer.tools:
            self.viewer.remove_tool(self)
            if not any(t.wants_clicks for t in self.viewer.tools):
                self.viewer.set_subshape_picking(False)

    def key_press(self, viewer: ViewerWidget, event) -> bool:
        if event.key() == Qt.Key.Key_Escape:
            self.stop()
            self.rejected.emit()
            return True
        return False

    def click(self, viewer: ViewerWidget, pos: QPoint, modifiers) -> None:
        det = viewer.detect(pos)
        if det is None or det.point is None:
            return
        direction = None
        if det.obj is not None and det.obj.node.mesh is not None:
            mesh = det.obj.node.mesh
            query = M.MeshQuery(mesh.vertices + np.asarray(det.obj.offset, float), mesh.faces)
            direction = query.as_direction(query.nearest_face(det.point))
            normal = direction.vector if direction is not None and direction.kind == "plane" else None
        elif det.sub is not None and det.sub.ShapeType() == TopAbs_FACE:
            info = M.face_info(det.sub)
            normal = info.normal if info.surface == "plane" else None
        else:
            normal = None
        if normal is None:
            self.rejected.emit()
            return
        self.stop()
        self.picked.emit(tuple(det.point), tuple(normal))


class _PlaneRow(QFrame):
    """A card with the controls of one section plane."""

    def __init__(self, panel: "SectionPanel", index: int) -> None:
        super().__init__()
        self.panel = panel
        self.index = index
        self._updating = False
        self.setProperty("card", "true")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 6, 10)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(4)
        plane = panel.manager.planes[index]
        self.title = QLabel(panel.plane_title(plane, index))
        self.title.setProperty("role", "emphasis")
        top.addWidget(self.title, 1)
        self.enabled = icon_button(
            "show", QCoreApplication.translate("SectionPanel", "Switch this plane on or off")
        )
        self.enabled.setCheckable(True)
        self.enabled.toggled.connect(lambda on: panel.manager.set_enabled(self.index, on))
        self.flip = icon_button(
            "flip", QCoreApplication.translate("SectionPanel", "Flip: show the other side")
        )
        self.flip.setCheckable(True)
        self.flip.toggled.connect(lambda on: panel.manager.set_flipped(self.index, on))
        remove = icon_button("delete", QCoreApplication.translate("SectionPanel", "Remove this plane"))
        remove.clicked.connect(lambda: QTimer.singleShot(0, lambda: panel.manager.remove_plane(self.index)))
        for b in (self.enabled, self.flip, remove):
            top.addWidget(b)
        layout.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, SLIDER_STEPS)
        self.slider.setToolTip(
            QCoreApplication.translate(
                "SectionPanel", "Move the plane (or drag its orange frame in the 3D view)"
            )
        )
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.sliderReleased.connect(lambda: panel.manager.set_offset(self.index, self._offset_mm()))
        self.slider.sliderReleased.connect(lambda: panel.manager.update_outlines())
        self.spin = QDoubleSpinBox()
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin.setMinimumWidth(96)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.spin.setToolTip(QCoreApplication.translate("SectionPanel", "Position of the plane"))
        self.spin.valueChanged.connect(self._spin_changed)
        row.addWidget(self.slider, 1)
        row.addWidget(self.spin)
        layout.addLayout(row)
        self.refresh()

    def _offset_mm(self) -> float:
        lo, hi = self.panel.manager.offset_range(self.index)
        return lo + (hi - lo) * self.slider.value() / SLIDER_STEPS

    def _slider_moved(self, value: int) -> None:
        if not self._updating:
            self.panel.manager.set_offset(
                self.index, self._offset_mm(), interactive=self.slider.isSliderDown()
            )

    def _spin_changed(self, value: float) -> None:
        if not self._updating:
            self.panel.manager.set_offset(self.index, from_unit(value, self.panel.unit))
            self.panel.manager.dragging = False

    def refresh(self) -> None:
        """Show the plane's current state."""
        manager = self.panel.manager
        plane = manager.planes[self.index]
        lo, hi = manager.offset_range(self.index)
        unit, decimals = self.panel.unit, self.panel.decimals
        self._updating = True
        self.enabled.setChecked(plane.enabled)
        role = "show" if plane.enabled else "hide"
        self.enabled.setProperty("icon_role", role)
        self.enabled.setIcon(icon(role))
        self.flip.setChecked(plane.flipped)
        self.spin.setDecimals(decimals)
        self.spin.setSuffix(f" {unit}")
        self.spin.setRange(to_unit(lo, unit), to_unit(hi, unit))
        self.spin.setSingleStep(max(to_unit((hi - lo) / 100.0, unit), 10.0**-decimals))
        self.spin.setValue(to_unit(plane.offset, unit))
        if hi > lo:
            self.slider.setValue(round((plane.offset - lo) / (hi - lo) * SLIDER_STEPS))
        for w in (self.slider, self.spin, self.flip):
            w.setEnabled(plane.enabled)
        dim = "false" if plane.enabled else "true"
        self.title.setProperty("dim", dim)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)
        self._updating = False


class SectionPanel(QWidget):
    """Panel contents for the section view of the current tab.

    Signals:
        statusMessage(str): short feedback for the status line.
    """

    statusMessage = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.manager: Optional[SectionManager] = None
        self.face_tool: Optional[FacePickTool] = None
        self.unit, self.decimals = "mm", 3
        self._rows: list[_PlaneRow] = []
        layout = panel_layout(self)

        self.add_row = QFrame()
        self.add_row.setObjectName("SegmentBar")
        add = QHBoxLayout(self.add_row)
        add.setContentsMargins(2, 2, 2, 2)
        add.setSpacing(2)
        self.add_buttons: dict[str, QToolButton] = {}
        for axis in ("x", "y", "z"):
            b = QToolButton()
            b.setText(axis.upper())
            b.setProperty("kind", "segment")
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setToolTip(
                self.tr("Add a section plane perpendicular to the %1 axis").replace("%1", axis.upper())
            )
            b.clicked.connect(lambda _=False, a=axis: self._add_axis(a))
            add.addWidget(b)
            self.add_buttons[axis] = b
        self.face_button = QToolButton()
        self.face_button.setText(self.tr("Face"))
        self.face_button.setProperty("kind", "segment")
        self.face_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.face_button.setToolTip(self.tr("Click a flat face in the 3D view to place a plane on it"))
        self.face_button.setCheckable(True)
        self.face_button.toggled.connect(self._pick_face)
        add.addWidget(self.face_button)
        self.add_caption = QLabel(self.tr("Add a plane"))
        self.add_caption.setProperty("role", "secondary")
        layout.addWidget(self.add_caption)
        layout.addWidget(self.add_row)
        self.full_label = QLabel(self.tr("Three planes is the maximum. Remove one to add another."))
        self.full_label.setProperty("role", "secondary")
        self.full_label.setWordWrap(True)
        layout.addWidget(self.full_label)

        self.rows_layout = QVBoxLayout()
        self.rows_layout.setSpacing(8)
        layout.addLayout(self.rows_layout)
        self.empty = EmptyState(
            "section",
            self.tr("No section planes"),
            self.tr("Add up to three planes to look inside the model. Drag a plane's frame to move it."),
        )
        layout.addWidget(self.empty)
        layout.addStretch(1)

        self.menu = QMenu(self)
        self.show_planes = self.menu.addAction(self.tr("Show Plane Frames"))
        self.show_planes.setCheckable(True)
        self.show_planes.setChecked(True)
        self.show_planes.toggled.connect(lambda on: self.manager and self.manager.set_show_planes(on))
        self.fill = self.menu.addAction(self.tr("Fill Cut Surfaces"))
        self.fill.setCheckable(True)
        self.fill.setChecked(True)
        self.fill.setToolTip(self.tr("Switch off if moving the view is slow with very large assemblies"))
        self.fill.toggled.connect(lambda on: self.manager and self.manager.set_fill(on))
        self.part_colors = self.menu.addAction(self.tr("Cut Surfaces in Part Colours"))
        self.part_colors.setCheckable(True)
        self.part_colors.toggled.connect(
            lambda on: self.manager and self.manager.set_cap_color(None if on else CAP_COLOR)
        )
        self.hatch = self.menu.addAction(self.tr("Hatch Cut Surfaces"))
        self.hatch.setCheckable(True)
        self.hatch.toggled.connect(lambda on: self.manager and self.manager.set_hatch(on))
        self.menu.addSeparator()
        self.clear_action = self.menu.addAction(self.tr("Remove All Planes"))
        self.clear_action.triggered.connect(lambda: self.manager and self.manager.clear())
        self.set_manager(None)

    def plane_title(self, plane: SectionPlane, index: int) -> str:
        """Name shown for a plane, e.g. "Z plane"."""
        if plane.axis == "custom":
            return self.tr("Plane from face")
        return self.tr("%1 plane").replace("%1", plane.axis.upper())

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit of the position fields."""
        self.unit, self.decimals = unit, decimals
        for row in self._rows:
            row.refresh()

    def set_manager(
        self, manager: Optional[SectionManager], face_tool: Optional[FacePickTool] = None
    ) -> None:
        """Show the planes of the current tab."""
        if self.manager is not None:
            for sig, slot in (
                (self.manager.planesChanged, self.rebuild),
                (self.manager.planeMoved, self._moved),
            ):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        if self.face_tool is not None:
            try:
                self.face_tool.picked.disconnect(self._face_picked)
                self.face_tool.rejected.disconnect(self._face_rejected)
            except (RuntimeError, TypeError):
                pass
            self.face_tool.stop()
        self.manager, self.face_tool = manager, face_tool
        if manager is not None:
            manager.planesChanged.connect(self.rebuild)
            manager.planeMoved.connect(self._moved)
            self.show_planes.setChecked(manager.show_planes)
            self.hatch.setChecked(manager.hatch)
            self.part_colors.setChecked(manager.cap_color is None)
            self.fill.setChecked(manager.fill)
        if face_tool is not None:
            face_tool.picked.connect(self._face_picked)
            face_tool.rejected.connect(self._face_rejected)
        self.face_button.setChecked(False)
        self.rebuild()

    def rebuild(self) -> None:
        """Recreate the plane cards."""
        for row in self._rows:
            self.rows_layout.removeWidget(row)
            row.hide()
            row.deleteLater()  # a card's own button may still be handling a click
        self._rows = []
        manager = self.manager
        planes = manager.planes if manager else []
        for i in range(len(planes)):
            row = _PlaneRow(self, i)
            self.rows_layout.addWidget(row)
            self._rows.append(row)
        full = len(planes) >= MAX_PLANES
        can_add = manager is not None and not full
        for b in (*self.add_buttons.values(), self.face_button):
            b.setEnabled(can_add)
        self.add_row.setVisible(can_add)
        self.add_caption.setVisible(can_add)
        self.full_label.setVisible(manager is not None and full)
        self.empty.setVisible(not planes)
        self.clear_action.setVisible(bool(planes))

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.empty.refresh_icons()
        refresh_icon_buttons(self)

    def _moved(self, index: int) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index].refresh()

    def _add_axis(self, axis: str) -> None:
        if self.manager is not None:
            self.manager.add_axis_plane(axis)

    def _pick_face(self, on: bool) -> None:
        if self.face_tool is None:
            return
        if on:
            self.face_tool.start()
            self.statusMessage.emit(self.tr("Click a flat face to place a section plane on it (Esc cancels)"))
        else:
            self.face_tool.stop()

    def _face_picked(self, point, normal) -> None:
        self.face_button.setChecked(False)
        if self.manager is not None:
            self.manager.add_custom_plane(point, normal)
            self.statusMessage.emit(self.tr("Plane placed. Move the slider to cut into the model."))

    def _face_rejected(self) -> None:
        if self.face_tool is not None and self.face_tool in self.face_tool.viewer.tools:
            self.statusMessage.emit(self.tr("Please click a flat face."))
        else:
            self.face_button.setChecked(False)
