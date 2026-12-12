"""Interactive measuring in the 3D view: picking with snapping and the measuring modes."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from PySide6.QtCore import QObject, QPoint, Qt, Signal

from cadviewer.core import measure as M
from cadviewer.core.geometry import triangulation_arrays
from cadviewer.core.measure import MeasureKind, Measurement
from cadviewer.core.model import ModelKind
from cadviewer.ui.measure.measurement_set import MeasurementSet
from cadviewer.ui.measure.presentation import PreviewMarkers
from cadviewer.ui.viewer import SceneObject, ViewerTool, ViewerWidget

log = logging.getLogger(__name__)

#: Snap to special points closer than this to the cursor (screen pixels).
SNAP_PIXELS = 12

MODES = ("distance", "edge", "angle", "min_distance", "part")
#: Element types for the minimum distance tool.
MIN_DISTANCE_TARGETS = ("part", "face", "edge")


@dataclass
class Pick:
    """A picked point and the model element under it.

    Attributes:
        point: Snapped position (mm).
        snap: Kind of snap (see :class:`cadviewer.core.measure.SnapPoint`), or "point".
        obj: Picked model object (None for section outlines and cut surfaces).
        sub: Picked vertex, edge or face of a B-rep model.
        mesh: Mesh query and triangle index for mesh models.
    """

    point: tuple[float, float, float]
    snap: str
    obj: Optional[SceneObject] = None
    sub: Optional[object] = None
    mesh: Optional[tuple[M.MeshQuery, int]] = None


class MeasureTool(QObject, ViewerTool):
    """Measuring tool of one tab.

    Signals:
        hint: text for the status bar (what to do next, or the result).
        measured: a measurement was added.
    """

    hint = Signal(str)
    measured = Signal(object)
    wants_clicks = True

    def __init__(
        self,
        viewer: ViewerWidget,
        measurements: MeasurementSet,
        part_properties: Callable[[SceneObject], Optional[object]],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.measurements = measurements
        self.part_properties = part_properties
        self.mode = "distance"
        self.min_distance_target = "part"
        self.cap_picker: Optional[Callable[[QPoint], Optional[Pick]]] = None
        self.picks: list[Pick] = []
        self.preview = PreviewMarkers(viewer)
        self._mesh_queries: dict[int, tuple[int, M.MeshQuery]] = {}
        self.active = False

    # ------------------------------------------------------------------ activation
    def activate(self, mode: str) -> None:
        """Start measuring in ``mode`` (one of :data:`MODES`)."""
        self.mode = mode
        self.reset()
        # corners are only needed for point distances; elsewhere they hide edges
        self.viewer.set_subshape_picking(True, vertices=mode == "distance")
        if not self.active:
            self.active = True
            self.viewer.add_tool(self)
        self.hint.emit(self.step_hint())

    def deactivate(self) -> None:
        """Stop measuring."""
        if not self.active:
            return
        self.active = False
        self.reset()
        self.viewer.remove_tool(self)
        self.viewer.set_subshape_picking(False)

    def reset(self) -> None:
        """Forget picks of an unfinished measurement."""
        self.picks = []
        self.preview.clear()

    def step_hint(self) -> str:
        """What the user should click next."""
        n = len(self.picks)
        if self.mode == "distance":
            return (
                self.tr(
                    "Distance: click the first point (snaps to corners, edge midpoints and circle centres)"
                )
                if n == 0
                else self.tr("Distance: click the second point")
            )
        if self.mode == "edge":
            return self.tr("Click an edge (length, circle diameter) or a face (area, cylinder diameter)")
        if self.mode == "angle":
            return (
                self.tr("Angle: click the first straight edge or flat face")
                if n == 0
                else self.tr("Angle: click the second straight edge or flat face")
            )
        if self.mode == "min_distance":
            what = {
                "part": self.tr("part"),
                "face": self.tr("face"),
                "edge": self.tr("edge"),
            }[self.min_distance_target]
            return (
                self.tr("Minimum distance: click the first %1").replace("%1", what)
                if n == 0
                else self.tr("Minimum distance: click the second %1").replace("%1", what)
            )
        return self.tr("Click a part to show its volume, surface area, centre of mass and size")

    # ------------------------------------------------------------------ viewer events
    def hover(self, viewer: ViewerWidget, pos: QPoint) -> None:
        pick = self.resolve(pos, snap=self.mode == "distance")
        if pick is None:
            self.preview.show_hover(None)
            return
        rubber = self.picks[0].point if self.mode == "distance" and self.picks else None
        self.preview.show_hover(pick.point if self.mode == "distance" else None, rubber)

    def leave(self, viewer: ViewerWidget) -> None:
        self.preview.show_hover(None)

    def key_press(self, viewer: ViewerWidget, event) -> bool:
        if event.key() == Qt.Key.Key_Escape and self.picks:
            self.reset()
            self.hint.emit(self.step_hint())
            return True
        return False

    def click(self, viewer: ViewerWidget, pos: QPoint, modifiers) -> None:
        pick = self.resolve(pos, snap=self.mode == "distance")
        if pick is None:
            self.hint.emit(self.tr("Nothing to measure here. %1").replace("%1", self.step_hint()))
            return
        try:
            self._handle_pick(pick)
        except Exception as exc:  # noqa: BLE001 - geometry errors must not stop the program
            log.exception("Measurement failed")
            self.reset()
            self.hint.emit(self.tr("Could not measure: %1").replace("%1", str(exc)))

    # ------------------------------------------------------------------ picking
    def resolve(self, pos: QPoint, snap: bool = True) -> Optional[Pick]:
        """Turn a mouse position into a :class:`Pick` (with snapping for points)."""
        det = self.viewer.detect(pos)
        cap = self.cap_picker(pos) if self.cap_picker is not None else None
        if det is None or det.point is None:
            return cap
        if cap is not None and self._closer(cap.point, det.point):
            return cap
        obj = det.obj
        if obj is not None and obj.document.kind == ModelKind.MESH and obj.node.mesh is not None:
            query = self._mesh_query(obj)
            tri = query.nearest_face(det.point)
            point, kind = det.point, "point"
            if snap:
                vertex = query.nearest_vertex(det.point)
                if self._pixels(vertex, pos) <= SNAP_PIXELS:
                    point, kind = vertex, "mesh_vertex"
            return Pick(point=tuple(point), snap=kind, obj=obj, mesh=(query, tri))
        sub = det.sub
        point, kind = det.point, "point"
        if snap and sub is not None:
            point, kind = self._snap(sub, det.point, pos)
        return Pick(point=tuple(point), snap=kind, obj=obj, sub=sub)

    def _snap(self, sub, point, pos: QPoint) -> tuple[tuple, str]:
        candidates = M.snap_candidates(sub)
        best, best_px = None, float(SNAP_PIXELS) + 0.01
        for cand in candidates:
            px = self._pixels(cand.point, pos)
            if px < best_px or (
                best is not None and abs(px - best_px) < 1.0 and self._closer(cand.point, best.point)
            ):
                best, best_px = cand, px
        if best is not None:
            return best.point, best.kind
        if sub.ShapeType() == TopAbs_EDGE:
            info = M.edge_info(sub)
            if info.centre is not None and info.curve == "circle":
                return info.centre, "centre"  # clicking a circular edge measures from its centre
        return tuple(point), "point"

    def _pixels(self, point, pos: QPoint) -> float:
        screen = self.viewer.project(point)
        if screen is None:
            return float("inf")
        return float(np.hypot(screen.x() - pos.x(), screen.y() - pos.y()))

    def _closer(self, a, b) -> bool:
        """True if point a is closer to the viewer than point b."""
        d = np.array(self.viewer.view_direction())
        return float(np.dot(np.subtract(a, b), d)) < -1e-9

    def _mesh_query(self, obj: SceneObject) -> M.MeshQuery:
        key = id(obj.node)
        mesh = obj.node.mesh
        stamp = (id(mesh.vertices), tuple(obj.offset))
        cached = self._mesh_queries.get(key)
        if cached is None or cached[0] != stamp:
            vertices = mesh.vertices + np.asarray(obj.offset, float) if any(obj.offset) else mesh.vertices
            cached = (stamp, M.MeshQuery(vertices, mesh.faces))
            self._mesh_queries[key] = cached
        return cached[1]

    # ------------------------------------------------------------------ measuring
    def _handle_pick(self, pick: Pick) -> None:
        if self.mode == "edge":
            self._finish(self._measure_element(pick))
            return
        if self.mode == "part":
            self._finish(self._measure_part(pick))
            return
        if self.mode == "angle" and self._direction(pick) is None:
            self.hint.emit(self.tr("Please click a straight edge or a flat face."))
            return
        if self.mode == "min_distance" and self._element_shape(pick) is None:
            self.hint.emit(self.step_hint())
            return
        self.picks.append(pick)
        self.preview.add_picked(pick.point)
        if len(self.picks) < 2:
            self.hint.emit(self.step_hint())
            return
        a, b = self.picks
        if self.mode == "distance":
            values = M.point_distance(a.point, b.point)
            anchor = tuple(np.mean([a.point, b.point], axis=0))
            m = Measurement(
                MeasureKind.DISTANCE, self.measurements.next_name("D"), values, [a.point, b.point], anchor
            )
        elif self.mode == "angle":
            ang, sup = M.angle_between(self._direction(a), self._direction(b))
            anchor = tuple(np.mean([a.point, b.point], axis=0))
            m = Measurement(
                MeasureKind.ANGLE,
                self.measurements.next_name("α"),
                {"angle": ang, "supplement": sup},
                [a.point, b.point],
                anchor,
            )
        else:
            m = self._measure_min_distance(a, b)
        self._finish(m)

    def _finish(self, m: Optional[Measurement]) -> None:
        self.reset()
        if m is None:
            self.hint.emit(self.step_hint())
            return
        self.measurements.add(m)
        self.measured.emit(m)
        from cadviewer.core.measure import format_measurement

        value, details = format_measurement(m, self.measurements.unit, self.measurements.decimals)
        self.hint.emit(f"{m.name}: {value}" + (f"   ({details})" if details else ""))

    def _measure_element(self, pick: Pick) -> Optional[Measurement]:
        names = self.measurements
        if pick.mesh is not None:
            query, tri = pick.mesh
            info = query.region_info(tri)
            return self._face_measurement(info, pick.point, approximate_radius=True)
        sub = pick.sub
        if sub is None:
            return None
        kind = sub.ShapeType()
        if kind == TopAbs_VERTEX:
            self.hint.emit(self.tr("Please click an edge or a face (not a corner)."))
            return None
        if kind == TopAbs_EDGE:
            info = M.edge_info(sub)
            if info.radius is not None:
                values = {"radius": info.radius, "diameter": 2 * info.radius}
                if not info.closed:
                    values["length"] = info.length
                return Measurement(
                    MeasureKind.DIAMETER,
                    names.next_name("Ø"),
                    values,
                    [info.centre, info.mid],
                    info.mid,
                    extra={"circle": {"centre": info.centre, "axis": info.axis, "radius": info.radius}},
                )
            return Measurement(
                MeasureKind.EDGE,
                names.next_name("L"),
                {"length": info.length},
                [info.start, info.end],
                info.mid,
            )
        if kind == TopAbs_FACE:
            return self._face_measurement(M.face_info(sub), pick.point)
        return None

    def _face_measurement(self, info: M.FaceInfo, point, approximate_radius: bool = False) -> Measurement:
        names = self.measurements
        if info.radius is not None and info.surface in ("cylinder", "sphere"):
            centre = info.axis_point
            if info.axis is not None:  # foot of the picked point on the axis
                axis = np.array(info.axis)
                centre = tuple(
                    np.array(info.axis_point)
                    + axis * float(np.dot(np.subtract(point, info.axis_point), axis))
                )
            circle = None
            if info.axis is not None:
                circle = {"centre": centre, "axis": info.axis, "radius": info.radius}
            return Measurement(
                MeasureKind.DIAMETER,
                names.next_name("Ø"),
                {"radius": info.radius, "diameter": 2 * info.radius},
                [centre, tuple(point)],
                tuple(point),
                approximate=approximate_radius or info.approximate,
                extra={"circle": circle} if circle else {},
            )
        return Measurement(
            MeasureKind.AREA, names.next_name("A"), {"area": info.area}, [tuple(point)], tuple(point)
        )

    def _measure_part(self, pick: Pick) -> Optional[Measurement]:
        obj = pick.obj
        if obj is None:
            return None
        props = self.part_properties(obj)
        if props is None:
            return None
        values: dict[str, float] = {"area": props.area}
        if props.volume is not None:
            values["volume"] = props.volume
        com = props.center_of_mass
        if com is not None:
            com = tuple(float(c + o) for c, o in zip(com, obj.offset))  # where the part is shown
            values.update(cx=com[0], cy=com[1], cz=com[2])
        if props.size is not None:
            values.update(size_x=props.size[0], size_y=props.size[1], size_z=props.size[2])
        anchor = com or pick.point
        points = [com] if com is not None else []
        return Measurement(MeasureKind.PART, obj.node.name, values, points, tuple(anchor))

    def _direction(self, pick: Pick) -> Optional[M.Direction]:
        if pick.mesh is not None:
            query, tri = pick.mesh
            return query.as_direction(tri)
        sub = pick.sub
        if sub is None:
            return None
        if sub.ShapeType() == TopAbs_EDGE:
            return M.direction_of_edge(M.edge_info(sub))
        if sub.ShapeType() == TopAbs_FACE:
            return M.direction_of_face(M.face_info(sub))
        return None

    def _element_shape(self, pick: Pick):
        """The element for minimum distance: part, face or edge (B-rep shape or mesh arrays)."""
        target = self.min_distance_target
        if pick.mesh is not None:
            query, tri = pick.mesh
            if target == "edge":
                self.hint.emit(self.tr("Mesh files have no edges: choose parts or faces."))
                return None
            mesh = query.mesh
            if target == "part":
                return (mesh.vertices, mesh.faces)
            faces = query.region(tri)
            return (mesh.vertices, mesh.faces[faces])
        if target == "part":
            return self.viewer.placed_shape(pick.obj) if pick.obj is not None else None
        sub = pick.sub
        wanted = TopAbs_FACE if target == "face" else TopAbs_EDGE
        if sub is None or sub.ShapeType() != wanted:
            return None
        return sub

    def _measure_min_distance(self, a: Pick, b: Pick) -> Measurement:
        sa, sb = self._element_shape(a), self._element_shape(b)
        if isinstance(sa, tuple) or isinstance(sb, tuple):
            d, pa, pb = M.mesh_min_distance(self._as_mesh(sa), self._as_mesh(sb))
            approximate = True
        else:
            d, pa, pb = M.min_distance(sa, sb)
            approximate = False
        anchor = tuple(np.mean([pa, pb], axis=0))
        return Measurement(
            MeasureKind.MIN_DISTANCE,
            self.measurements.next_name("d"),
            {"distance": d},
            [pa, pb],
            anchor,
            approximate=approximate,
        )

    @staticmethod
    def _as_mesh(item) -> tuple[np.ndarray, np.ndarray]:
        if isinstance(item, tuple):
            return item
        return triangulation_arrays(item)
