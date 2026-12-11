"""Measurement geometry: snapping, edges, faces, angles, distances, mesh fitting, sections.

Everything here works in millimetres and global coordinates and has no user interface
code. B-rep shapes (STEP, IGES, BREP) are measured exactly with OpenCASCADE; triangle
meshes (STL, OBJ, ...) are measured on their triangles, and radii of meshes are fitted
(those results are flagged as approximate).
"""

from __future__ import annotations

import csv
import math
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

import numpy as np
from OCC.Core.BRep import BRep_Tool
from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
from OCC.Core.BRepGProp import brepgprop
from OCC.Core.GCPnts import GCPnts_AbscissaPoint
from OCC.Core.GeomAbs import (
    GeomAbs_Circle,
    GeomAbs_Cone,
    GeomAbs_Cylinder,
    GeomAbs_Ellipse,
    GeomAbs_Line,
    GeomAbs_Plane,
    GeomAbs_Sphere,
    GeomAbs_Torus,
)
from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt
from OCC.Core.GProp import GProp_GProps
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_IN, TopAbs_REVERSED, TopAbs_VERTEX
from OCC.Core.TopExp import TopExp_Explorer, topexp
from OCC.Core.TopoDS import TopoDS_Shape, topods

from cadviewer.core.units import format_number, to_unit

Vec = tuple[float, float, float]

#: Smooth regions of a mesh are separated at edges sharper than this (degrees).
MESH_CREASE_ANGLE = 30.0


# ---------------------------------------------------------------------- small helpers
def vec(p: gp_Pnt | Sequence[float]) -> Vec:
    """Convert a gp_Pnt / gp_Dir / sequence to a plain (x, y, z) tuple."""
    if hasattr(p, "X"):
        return (p.X(), p.Y(), p.Z())
    x, y, z = p
    return (float(x), float(y), float(z))


def pnt(v: Sequence[float]) -> gp_Pnt:
    """Convert (x, y, z) to gp_Pnt."""
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-15 else v


# ---------------------------------------------------------------------- snapping
@dataclass(frozen=True)
class SnapPoint:
    """A special point offered for snapping.

    Attributes:
        kind: "vertex", "midpoint", "centre", "point" (on an edge/face), "cap" (on a
            section cut surface) or "mesh_vertex".
        point: Position in mm.
    """

    kind: str
    point: Vec


def snap_candidates(sub: TopoDS_Shape) -> list[SnapPoint]:
    """Vertices, edge midpoints and circle centres belonging to a picked sub-shape."""
    result: list[SnapPoint] = []
    if sub is None or sub.IsNull():
        return result
    kind = sub.ShapeType()
    if kind == TopAbs_VERTEX:
        return [SnapPoint("vertex", vec(BRep_Tool.Pnt(topods.Vertex(sub))))]
    edges: list[TopoDS_Shape] = []
    if kind == TopAbs_EDGE:
        edges = [sub]
    else:
        exp = TopExp_Explorer(sub, TopAbs_EDGE)
        while exp.More():
            edges.append(exp.Current())
            exp.Next()
    seen: set[tuple] = set()

    def add(kind_: str, p: Vec) -> None:
        key = (kind_, round(p[0], 6), round(p[1], 6), round(p[2], 6))
        if key not in seen:
            seen.add(key)
            result.append(SnapPoint(kind_, p))

    for e in edges:
        info = edge_info(topods.Edge(e))
        if info.centre is not None:
            add("centre", info.centre)
        if kind == TopAbs_EDGE:  # endpoints and midpoint only for a picked edge
            if not info.closed:
                add("vertex", info.start)
                add("vertex", info.end)
            add("midpoint", info.mid)
    if kind != TopAbs_EDGE:
        exp = TopExp_Explorer(sub, TopAbs_VERTEX)
        while exp.More():
            add("vertex", vec(BRep_Tool.Pnt(topods.Vertex(exp.Current()))))
            exp.Next()
    return result


# ---------------------------------------------------------------------- edges and faces
@dataclass
class EdgeInfo:
    """Geometry of an edge.

    Attributes:
        length: Length in mm.
        curve: "line", "circle", "ellipse" or "other".
        start, end, mid: End points and the point at half the length.
        closed: True for a full circle or other closed curve.
        radius, centre, axis: For circles and arcs.
        direction: Unit direction for straight lines.
    """

    length: float
    curve: str
    start: Vec
    end: Vec
    mid: Vec
    closed: bool = False
    radius: Optional[float] = None
    centre: Optional[Vec] = None
    axis: Optional[Vec] = None
    direction: Optional[Vec] = None


def edge_info(edge: TopoDS_Shape) -> EdgeInfo:
    """Length, type, radius/centre (circles) and direction (lines) of an edge."""
    edge = topods.Edge(edge)
    adaptor = BRepAdaptor_Curve(edge)
    first, last = adaptor.FirstParameter(), adaptor.LastParameter()
    length = GCPnts_AbscissaPoint.Length(adaptor)
    start, end = vec(adaptor.Value(first)), vec(adaptor.Value(last))
    try:
        mid_param = GCPnts_AbscissaPoint(adaptor, length / 2.0, first).Parameter()
    except Exception:  # pragma: no cover - degenerate curves
        mid_param = 0.5 * (first + last)
    mid = vec(adaptor.Value(mid_param))
    closed = float(np.linalg.norm(np.subtract(start, end))) < 1e-7 and length > 1e-7
    ctype = adaptor.GetType()
    info = EdgeInfo(length=length, curve="other", start=start, end=end, mid=mid, closed=closed)
    if ctype == GeomAbs_Line:
        info.curve = "line"
        info.direction = vec(adaptor.Line().Direction())
    elif ctype == GeomAbs_Circle:
        circ = adaptor.Circle()
        info.curve = "circle"
        info.radius = circ.Radius()
        info.centre = vec(circ.Location())
        info.axis = vec(circ.Axis().Direction())
    elif ctype == GeomAbs_Ellipse:
        info.curve = "ellipse"
        info.centre = vec(adaptor.Ellipse().Location())
    return info


_SURFACE_NAMES = {
    GeomAbs_Plane: "plane",
    GeomAbs_Cylinder: "cylinder",
    GeomAbs_Cone: "cone",
    GeomAbs_Sphere: "sphere",
    GeomAbs_Torus: "torus",
}


@dataclass
class FaceInfo:
    """Geometry of a face.

    Attributes:
        area: Area in mm².
        surface: "plane", "cylinder", "cone", "sphere", "torus" or "other".
        centroid: Centre of the face area.
        normal: Outward unit normal (planes only).
        radius: Radius (cylinders and spheres).
        axis, axis_point: Axis direction and a point on it (cylinders, cones).
        approximate: True when fitted on a triangle mesh.
    """

    area: float
    surface: str
    centroid: Vec
    normal: Optional[Vec] = None
    radius: Optional[float] = None
    axis: Optional[Vec] = None
    axis_point: Optional[Vec] = None
    approximate: bool = False


def face_info(face: TopoDS_Shape) -> FaceInfo:
    """Area, surface type, normal (planes) and radius/axis (cylinders, spheres)."""
    face = topods.Face(face)
    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    info = FaceInfo(area=props.Mass(), surface="other", centroid=vec(props.CentreOfMass()))
    surf = BRepAdaptor_Surface(face, True)
    stype = surf.GetType()
    info.surface = _SURFACE_NAMES.get(stype, "other")
    if stype == GeomAbs_Plane:
        n = np.array(vec(surf.Plane().Axis().Direction()))
        if face.Orientation() == TopAbs_REVERSED:
            n = -n
        info.normal = tuple(_unit(n))
    elif stype == GeomAbs_Cylinder:
        cyl = surf.Cylinder()
        info.radius = cyl.Radius()
        info.axis = vec(cyl.Axis().Direction())
        info.axis_point = vec(cyl.Location())
    elif stype == GeomAbs_Sphere:
        sph = surf.Sphere()
        info.radius = sph.Radius()
        info.axis_point = vec(sph.Location())
    elif stype == GeomAbs_Cone:
        cone = surf.Cone()
        info.axis = vec(cone.Axis().Direction())
        info.axis_point = vec(cone.Location())
    return info


def shape_properties(shape: TopoDS_Shape) -> dict[str, Any]:
    """Volume, surface area and centre of mass of a part (exact B-rep)."""
    vprops, sprops = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    brepgprop.SurfaceProperties(shape, sprops)
    volume = vprops.Mass()
    com = vprops.CentreOfMass() if volume > 1e-12 else sprops.CentreOfMass()
    return {"volume": volume, "area": sprops.Mass(), "centre_of_mass": vec(com)}


# ---------------------------------------------------------------------- distances and angles
def point_distance(a: Sequence[float], b: Sequence[float]) -> dict[str, float]:
    """Distance between two points plus its components dX, dY, dZ (b − a)."""
    d = np.subtract(b, a)
    return {"distance": float(np.linalg.norm(d)), "dx": float(d[0]), "dy": float(d[1]), "dz": float(d[2])}


def min_distance(a: TopoDS_Shape, b: TopoDS_Shape) -> tuple[float, Vec, Vec]:
    """Exact minimum distance between two shapes and the two closest points."""
    tool = BRepExtrema_DistShapeShape(a, b)
    tool.Perform()
    if not tool.IsDone() or tool.NbSolution() < 1:
        raise ValueError("minimum distance could not be computed")
    return tool.Value(), vec(tool.PointOnShape1(1)), vec(tool.PointOnShape2(1))


@dataclass(frozen=True)
class Direction:
    """Something that has a direction for angle measurement.

    Attributes:
        kind: "line" (direction along it) or "plane" (direction = normal).
        vector: Unit vector.
        point: A point on the line/plane (for labels, and to find a common vertex).
        ends: Line end points (lines only), used to orient two edges that meet.
    """

    kind: str
    vector: Vec
    point: Vec
    ends: tuple[Vec, ...] = ()


def angle_between(a: Direction, b: Direction) -> tuple[float, float]:
    """Angle in degrees between two lines, two planes or a line and a plane.

    Returns ``(angle, supplement)``. Two edges that share an end point give the angle
    between them seen from that point (0–180°); otherwise the smaller angle between the
    lines/planes is returned (0–90°). ``supplement`` is 180° − angle.
    """
    va, vb = _unit(np.array(a.vector)), _unit(np.array(b.vector))
    if a.kind == "line" and b.kind == "line" and a.ends and b.ends:
        common = _common_point(a.ends, b.ends)
        if common is not None:
            oa = _away_from(a.ends, common)
            ob = _away_from(b.ends, common)
            ang = math.degrees(math.acos(float(np.clip(np.dot(oa, ob), -1.0, 1.0))))
            return ang, 180.0 - ang
    cos = abs(float(np.clip(np.dot(va, vb), -1.0, 1.0)))
    ang = math.degrees(math.acos(cos))
    if (a.kind == "plane") != (b.kind == "plane"):  # line against plane: complement
        ang = 90.0 - ang
    return ang, 180.0 - ang


def _common_point(ends_a: Sequence[Vec], ends_b: Sequence[Vec], tol: float = 1e-6) -> Optional[np.ndarray]:
    for p in ends_a:
        for q in ends_b:
            if float(np.linalg.norm(np.subtract(p, q))) < tol:
                return np.array(p)
    return None


def _away_from(ends: Sequence[Vec], common: np.ndarray) -> np.ndarray:
    far = max(ends, key=lambda p: float(np.linalg.norm(np.subtract(p, common))))
    return _unit(np.subtract(far, common))


def direction_of_edge(info: EdgeInfo) -> Optional[Direction]:
    """Direction of a straight edge (None for curves)."""
    if info.direction is None:
        return None
    return Direction("line", info.direction, info.mid, (info.start, info.end))


def direction_of_face(info: FaceInfo) -> Optional[Direction]:
    """Normal of a planar face (None for curved faces)."""
    if info.normal is None:
        return None
    return Direction("plane", info.normal, info.centroid)


# ---------------------------------------------------------------------- meshes
@dataclass
class MeshRegionInfo(FaceInfo):
    """A smooth region of a triangle mesh (between sharp edges), treated like a face."""

    faces: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    fit_error: float = 0.0


class MeshQuery:
    """Measurement queries on one triangle mesh (vertices in mm, global coordinates)."""

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        import trimesh

        self.mesh = trimesh.Trimesh(np.asarray(vertices, float), np.asarray(faces, np.int64), process=False)
        self._labels: Optional[np.ndarray] = None

    def nearest_face(self, point: Sequence[float]) -> int:
        """Index of the triangle closest to ``point``."""
        _, _, tri = self.mesh.nearest.on_surface([point])
        return int(tri[0])

    def nearest_vertex(self, point: Sequence[float]) -> Vec:
        """Mesh vertex closest to ``point``."""
        _, idx = self.mesh.nearest.vertex([point])
        return vec(self.mesh.vertices[int(idx[0])])

    def _region_labels(self) -> np.ndarray:
        if self._labels is None:
            import trimesh

            m = self.mesh
            adjacency = m.face_adjacency
            if len(adjacency):
                smooth = adjacency[m.face_adjacency_angles < math.radians(MESH_CREASE_ANGLE)]
            else:
                smooth = adjacency
            self._labels = trimesh.graph.connected_component_labels(smooth, node_count=len(m.faces))
        return self._labels

    def region(self, face_index: int) -> np.ndarray:
        """Triangles of the smooth region that contains ``face_index``."""
        labels = self._region_labels()
        return np.nonzero(labels == labels[face_index])[0]

    def region_info(self, face_index: int) -> MeshRegionInfo:
        """Area, plane normal or fitted cylinder of the smooth region at a triangle."""
        faces = self.region(face_index)
        m = self.mesh
        areas = m.area_faces[faces]
        area = float(areas.sum())
        centroid = vec((m.triangles_center[faces] * areas[:, None]).sum(axis=0) / max(area, 1e-300))
        info = MeshRegionInfo(area=area, surface="other", centroid=centroid, approximate=True, faces=faces)
        normals = m.face_normals[faces]
        mean_n = (normals * areas[:, None]).sum(axis=0)
        if np.linalg.norm(mean_n) > 1e-12 and float(np.min(normals @ _unit(mean_n))) > math.cos(
            math.radians(2.0)
        ):
            info.surface = "plane"
            info.normal = vec(_unit(mean_n))
            info.approximate = False  # a flat region of a mesh is exactly flat
            return info
        fit = fit_cylinder(m.vertices[np.unique(m.faces[faces])], normals, areas)
        if fit is not None:
            radius, axis, axis_point, error = fit
            info.surface = "cylinder"
            info.radius, info.axis, info.axis_point, info.fit_error = radius, axis, axis_point, error
        return info

    def as_direction(self, face_index: int) -> Optional[Direction]:
        """Normal of a flat region (for angles)."""
        info = self.region_info(face_index)
        return direction_of_face(info)


def fit_cylinder(
    points: np.ndarray, normals: np.ndarray, weights: Optional[np.ndarray] = None
) -> Optional[tuple[float, Vec, Vec, float]]:
    """Fit a cylinder to surface points with their normals.

    The axis is the direction the normals are perpendicular to; the radius comes from
    a least-squares circle fit of the points projected along the axis.

    Returns ``(radius, axis, point_on_axis, rms_error)`` or None if the region is not
    curved like a cylinder.
    """
    if len(points) < 4 or len(normals) < 2:
        return None
    w = np.ones(len(normals)) if weights is None else np.asarray(weights, float)
    cov = (normals * w[:, None]).T @ normals
    evals, evecs = np.linalg.eigh(cov)  # ascending
    if evals[1] < 0.02 * evals.sum():  # normals nearly parallel: no curvature
        return None
    axis = _unit(evecs[:, 0])
    # 2D coordinates in the plane perpendicular to the axis
    u = _unit(np.cross(axis, [1.0, 0.0, 0.0] if abs(axis[0]) < 0.9 else [0.0, 1.0, 0.0]))
    v = np.cross(axis, u)
    x, y = points @ u, points @ v
    a_mat = np.column_stack([x, y, np.ones_like(x)])
    rhs = -(x**2 + y**2)
    (d, e, f), *_ = np.linalg.lstsq(a_mat, rhs, rcond=None)
    cx, cy = -d / 2.0, -e / 2.0
    r2 = cx * cx + cy * cy - f
    if r2 <= 0:
        return None
    radius = math.sqrt(r2)
    error = float(np.sqrt(np.mean((np.hypot(x - cx, y - cy) - radius) ** 2)))
    if error > 0.05 * radius:  # not round enough to be called a cylinder
        return None
    h = float(np.mean(points @ axis))
    centre = cx * u + cy * v + h * axis
    return radius, vec(axis), vec(centre), error


def mesh_min_distance(
    a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]
) -> tuple[float, Vec, Vec]:
    """Minimum distance between two triangle meshes (vertex-to-surface in both directions)."""
    import trimesh

    ma = trimesh.Trimesh(a[0], a[1], process=False)
    mb = trimesh.Trimesh(b[0], b[1], process=False)
    best = (math.inf, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    for src, dst, flip in ((ma, mb, False), (mb, ma, True)):
        used = src.vertices[np.unique(src.faces)]  # only vertices of the given triangles
        closest, dist, _ = trimesh.proximity.closest_point(dst, used)
        i = int(np.argmin(dist))
        if dist[i] < best[0]:
            p, q = vec(used[i]), vec(closest[i])
            best = (float(dist[i]), q, p) if flip else (float(dist[i]), p, q)
    return best


# ---------------------------------------------------------------------- sections
def section_edges(
    shape: TopoDS_Shape, origin: Sequence[float], normal: Sequence[float]
) -> Optional[TopoDS_Shape]:
    """Edges where a plane cuts a B-rep shape (None if it does not cut it)."""
    plane = gp_Pln(pnt(origin), gp_Dir(*normal))
    section = BRepAlgoAPI_Section(shape, plane, False)
    section.ComputePCurveOn1(True)
    section.Approximation(True)
    section.Build()
    if not section.IsDone():
        return None
    result = section.Shape()
    if result.IsNull():
        return None
    exp = TopExp_Explorer(result, TopAbs_EDGE)
    return result if exp.More() else None


def mesh_section_segments(
    vertices: np.ndarray, faces: np.ndarray, origin: Sequence[float], normal: Sequence[float]
) -> np.ndarray:
    """Line segments (k, 2, 3) where a plane cuts a triangle mesh."""
    import trimesh

    mesh = trimesh.Trimesh(vertices, faces, process=False)
    segments = trimesh.intersections.mesh_plane(mesh, np.asarray(normal, float), np.asarray(origin, float))
    return np.asarray(segments, float).reshape(-1, 2, 3)


def point_inside(shape: TopoDS_Shape, point: Sequence[float], tolerance: float = 1e-6) -> bool:
    """True if the point lies inside one of the solids of the shape."""
    from cadviewer.core.geometry import solids

    p = pnt(point)
    for solid in solids(shape):
        classifier = BRepClass3d_SolidClassifier(solid, p, tolerance)
        if classifier.State() == TopAbs_IN:
            return True
    return False


def ray_plane(
    origin: Sequence[float], direction: Sequence[float], plane_point: Sequence[float], normal: Sequence[float]
) -> Optional[Vec]:
    """Intersection of a ray with a plane (None if parallel or behind the ray start)."""
    o, d, p, n = (np.asarray(x, float) for x in (origin, direction, plane_point, normal))
    denom = float(d @ n)
    if abs(denom) < 1e-12:
        return None
    t = float((p - o) @ n) / denom
    return vec(o + t * d)


def count_subshapes(shape: TopoDS_Shape, kind: int) -> int:
    """Number of distinct sub-shapes of a type (e.g. TopAbs_FACE)."""
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    m = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, kind, m)
    return m.Size()


# ---------------------------------------------------------------------- measurement records
class MeasureKind(str, Enum):
    """Type of a stored measurement."""

    DISTANCE = "distance"  # point to point
    EDGE = "edge"  # edge length
    DIAMETER = "diameter"  # circle / cylinder radius and diameter
    AREA = "area"  # face area
    ANGLE = "angle"
    MIN_DISTANCE = "min_distance"
    PART = "part"  # volume, area, centre of mass, bounding box


@dataclass
class Measurement:
    """One result in the measurement list (stored in the sidecar file later).

    Attributes:
        kind: What was measured.
        name: User-editable name.
        values: Numbers in mm / mm² / mm³ / degrees (keys depend on the kind).
        points: Points used to draw the result (mm).
        anchor: Where the label is placed.
        approximate: True for values fitted on a mesh.
        visible: Whether the result is drawn in the 3D view.
        uid: Unique id.
    """

    kind: MeasureKind
    name: str
    values: dict[str, float]
    points: list[Vec] = field(default_factory=list)
    anchor: Vec = (0.0, 0.0, 0.0)
    approximate: bool = False
    visible: bool = True
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """JSON-compatible representation."""
        return {
            "kind": self.kind.value,
            "name": self.name,
            "values": dict(self.values),
            "points": [list(p) for p in self.points],
            "anchor": list(self.anchor),
            "approximate": self.approximate,
            "visible": self.visible,
            "uid": self.uid,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Measurement":
        """Inverse of :meth:`to_dict`."""
        return cls(
            kind=MeasureKind(data["kind"]),
            name=str(data.get("name", "")),
            values={k: float(v) for k, v in data.get("values", {}).items()},
            points=[tuple(map(float, p)) for p in data.get("points", [])],
            anchor=tuple(map(float, data.get("anchor", (0, 0, 0)))),
            approximate=bool(data.get("approximate", False)),
            visible=bool(data.get("visible", True)),
            uid=str(data.get("uid") or uuid.uuid4().hex[:12]),
            extra=dict(data.get("extra", {})),
        )


def _len(v: float, unit: str, d: int) -> str:
    return f"{format_number(to_unit(v, unit), d)} {unit}"


def format_area_value(v: float, unit: str, d: int) -> str:
    """Area (input mm²) in ``unit``²."""
    factor = to_unit(1.0, unit) ** 2
    return f"{format_number(v * factor, d)} {unit}²"


def format_volume_value(v: float, unit: str, d: int) -> str:
    """Volume (input mm³) in ``unit``³."""
    factor = to_unit(1.0, unit) ** 3
    return f"{format_number(v * factor, d)} {unit}³"


def format_measurement(m: Measurement, unit: str = "mm", decimals: int = 3) -> tuple[str, str]:
    """Main value and details as language-neutral text (symbols only).

    Examples: ("12.000 mm", "dX 12.000 · dY 0.000 · dZ 0.000 mm"), ("Ø 10.000 mm", "R 5.000 mm").
    """
    v, d = m.values, decimals
    approx = "≈ " if m.approximate else ""
    if m.kind == MeasureKind.DISTANCE:
        details = (
            " · ".join(
                f"{k} {format_number(to_unit(v[key], unit), d)}"
                for k, key in (("dX", "dx"), ("dY", "dy"), ("dZ", "dz"))
            )
            + f" {unit}"
        )
        return approx + _len(v["distance"], unit, d), details
    if m.kind == MeasureKind.EDGE:
        return approx + "L " + _len(v["length"], unit, d), ""
    if m.kind == MeasureKind.DIAMETER:
        details = "R " + _len(v["radius"], unit, d)
        if "length" in v:
            details += " · L " + _len(v["length"], unit, d)
        return approx + "Ø " + _len(v["diameter"], unit, d), details
    if m.kind == MeasureKind.AREA:
        return approx + "A " + format_area_value(v["area"], unit, d), ""
    if m.kind == MeasureKind.ANGLE:
        ad = min(d, 3)
        return (
            f"{approx}{format_number(v['angle'], ad)}°",
            f"180° − α = {format_number(v['supplement'], ad)}°",
        )
    if m.kind == MeasureKind.MIN_DISTANCE:
        return approx + "d " + _len(v["distance"], unit, d), ""
    if m.kind == MeasureKind.PART:
        parts = []
        if "volume" in v:
            parts.append("A " + format_area_value(v["area"], unit, d))
        if all(k in v for k in ("size_x", "size_y", "size_z")):
            parts.append(
                "□ "
                + " × ".join(format_number(to_unit(v[k], unit), d) for k in ("size_x", "size_y", "size_z"))
                + f" {unit}"
            )
        if all(k in v for k in ("cx", "cy", "cz")):
            parts.append(
                "CoM ("
                + ", ".join(format_number(to_unit(v[k], unit), d) for k in ("cx", "cy", "cz"))
                + f") {unit}"
            )
        main = (
            "V " + format_volume_value(v["volume"], unit, d)
            if "volume" in v
            else ("A " + format_area_value(v.get("area", 0.0), unit, d))
        )
        return approx + main, " · ".join(parts)
    return "", ""  # pragma: no cover


def primary_value(m: Measurement, unit: str = "mm") -> tuple[float, str]:
    """The main number of a measurement in the display unit, with its unit text (for CSV)."""
    v = m.values
    lin = {
        MeasureKind.DISTANCE: "distance",
        MeasureKind.EDGE: "length",
        MeasureKind.DIAMETER: "diameter",
        MeasureKind.MIN_DISTANCE: "distance",
    }
    if m.kind in lin:
        return to_unit(v[lin[m.kind]], unit), unit
    if m.kind == MeasureKind.AREA:
        return v["area"] * to_unit(1.0, unit) ** 2, f"{unit}²"
    if m.kind == MeasureKind.ANGLE:
        return v["angle"], "°"
    if "volume" in v:
        return v["volume"] * to_unit(1.0, unit) ** 3, f"{unit}³"
    return v.get("area", 0.0) * to_unit(1.0, unit) ** 2, f"{unit}²"


def write_measurements_csv(
    path: Path,
    measurements: Iterable[Measurement],
    headers: Sequence[str],
    kind_names: dict[MeasureKind, str],
    approximate_text: str,
    unit: str = "mm",
    decimals: int = 3,
    delimiter: str = ";",
    decimal_comma: bool = False,
) -> None:
    """Write the measurement list as CSV (UTF-8 with BOM so Excel shows Ø, ² and ° correctly).

    Columns (``headers`` gives their names): name, type, value, unit, details,
    approximate.
    """

    def num(x: float) -> str:
        text = format_number(x, decimals)
        return text.replace(".", ",") if decimal_comma else text

    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(list(headers))
        for m in measurements:
            value, value_unit = primary_value(m, unit)
            _, details = format_measurement(m, unit, decimals)
            if decimal_comma:
                details = details.replace(".", ",")
            writer.writerow(
                [
                    m.name,
                    kind_names.get(m.kind, m.kind.value),
                    num(value),
                    value_unit,
                    details,
                    approximate_text if m.approximate else "",
                ]
            )
