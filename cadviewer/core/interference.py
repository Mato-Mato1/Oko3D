"""Interference check: which parts of an assembly overlap, touch or come too close.

For every pair of parts whose bounding boxes are close enough, the exact overlap
volume is computed with a boolean intersection (B-rep: OpenCASCADE
``BRepAlgoAPI_Common``; meshes: manifold3d), and otherwise the minimum distance
(``BRepExtrema_DistShapeShape`` / closest points on the triangles).

Result types:

* overlap: the parts share volume (overlap volume > :data:`MIN_VOLUME`),
* touch: no shared volume but the distance is at most the touch tolerance,
* clearance: the distance is smaller than the requested clearance.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.model import MeshData
from cadviewer.core.units import format_number, to_unit

#: Overlaps smaller than this (mm³) count as touching (numerical noise of booleans).
MIN_VOLUME = 1e-6

OVERLAP, TOUCH, CLEARANCE = "overlap", "touch", "clearance"
KIND_NAMES = {
    OVERLAP: QT_TRANSLATE_NOOP("core", "Overlap"),
    TOUCH: QT_TRANSLATE_NOOP("core", "Touch"),
    CLEARANCE: QT_TRANSLATE_NOOP("core", "Clearance"),
}


@dataclass
class InterferenceOptions:
    """What to report.

    Attributes:
        include_touching: Also report parts that touch without overlapping.
        clearance: Also report parts closer than this (mm); 0 = off.
        touch_tolerance: Distances up to this count as touching (mm).
    """

    include_touching: bool = True
    clearance: float = 0.0
    touch_tolerance: float = 1e-3


@dataclass
class PartInput:
    """One part to check.

    Attributes:
        key: (document index, node uid) to find the part in the scene again.
        name: Part name for the result table.
        shape: OpenCASCADE shape in global coordinates (mm).
        mesh: Triangle mesh for mesh files (None for B-rep).
    """

    key: tuple[int, str]
    name: str
    shape: object
    mesh: Optional[MeshData] = None


@dataclass
class InterferenceResult:
    """A pair of parts that overlap, touch or are too close.

    Attributes:
        a, b: Part keys.
        name_a, name_b: Part names.
        kind: :data:`OVERLAP`, :data:`TOUCH` or :data:`CLEARANCE`.
        volume: Overlap volume in mm³ (overlap only).
        distance: Minimum distance in mm (touch and clearance; 0 for overlap).
        overlap_shape: The shared volume as a shape (B-rep) for display, or None.
        overlap_mesh: The shared volume as a mesh (mesh parts), or None.
        points: Closest points (touch/clearance) for display.
    """

    a: tuple[int, str]
    b: tuple[int, str]
    name_a: str
    name_b: str
    kind: str
    volume: Optional[float] = None
    distance: float = 0.0
    overlap_shape: object = None
    overlap_mesh: Optional[MeshData] = None
    points: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None


# ---------------------------------------------------------------------- geometry helpers
def _box(part: PartInput) -> Optional[np.ndarray]:
    if part.mesh is not None and len(part.mesh.vertices):
        v = part.mesh.vertices
        return np.array([v.min(axis=0), v.max(axis=0)])
    box = geometry.bounding_box([part.shape], use_triangulation=False)
    return None if box is None else np.array(box, float)


def _boxes_gap(a: np.ndarray, b: np.ndarray) -> float:
    """Distance between two axis aligned boxes (0 if they overlap)."""
    d = np.maximum(0.0, np.maximum(a[0] - b[1], b[0] - a[1]))
    return float(np.linalg.norm(d))


def _boxes_overlap(a: np.ndarray, b: np.ndarray) -> bool:
    return bool(np.all(a[0] < b[1]) and np.all(b[0] < a[1]))


def candidate_pairs(boxes: Sequence[Optional[np.ndarray]], reach: float) -> list[tuple[int, int]]:
    """Pairs of indices whose boxes are at most ``reach`` apart (sweep along X)."""
    items = [(b[0][0] - reach, b[1][0] + reach, i) for i, b in enumerate(boxes) if b is not None]
    items.sort()
    result = []
    active: list[tuple[float, int]] = []
    for lo, hi, i in items:
        active = [(h, j) for h, j in active if h >= lo]
        for _, j in active:
            if _boxes_gap(boxes[i], boxes[j]) <= reach:
                result.append((min(i, j), max(i, j)))
        active.append((hi, i))
    return sorted(result)


def _as_mesh(part: PartInput, deflection: float) -> tuple[np.ndarray, np.ndarray]:
    if part.mesh is not None:
        return part.mesh.vertices, part.mesh.faces
    geometry.tessellate(part.shape, deflection)
    return geometry.triangulation_arrays(part.shape)


def _is_solid(shape) -> bool:
    return bool(geometry.solids(shape))


def _brep_common(a, b) -> tuple[float, object]:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    op = BRepAlgoAPI_Common(a, b)
    op.SetFuzzyValue(1e-6)
    op.Build()
    if not op.IsDone():
        return 0.0, None
    shape = op.Shape()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return abs(props.Mass()), shape


def _mesh_common(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]):
    """Overlap volume and mesh of two closed meshes (None if they are not closed)."""
    try:
        import manifold3d as m3
    except ImportError:  # pragma: no cover - optional library
        return None

    def manifold(v, f):
        mesh = m3.Mesh(vert_properties=np.asarray(v, np.float32), tri_verts=np.asarray(f, np.uint32))
        man = m3.Manifold(mesh)
        return man if man.status() == m3.Error.NoError and not man.is_empty() else None

    ma, mb = manifold(*a), manifold(*b)
    if ma is None or mb is None:
        return None
    common = ma ^ mb
    volume = float(common.volume())
    out = common.to_mesh()
    verts = np.asarray(out.vert_properties, float)[:, :3]
    faces = np.asarray(out.tri_verts, np.int64)
    return volume, MeshData(verts, faces) if len(faces) else None


def _distance(pa: PartInput, pb: PartInput, deflection: float):
    if pa.mesh is None and pb.mesh is None:
        from cadviewer.core.measure import min_distance

        return min_distance(pa.shape, pb.shape)
    from cadviewer.core.measure import mesh_min_distance

    return mesh_min_distance(_as_mesh(pa, deflection), _as_mesh(pb, deflection))


def check_pair(
    pa: PartInput, pb: PartInput, box_a, box_b, options: InterferenceOptions, deflection: float
) -> Optional[InterferenceResult]:
    """Check one pair of parts; None if there is nothing to report."""
    base = dict(a=pa.key, b=pb.key, name_a=pa.name, name_b=pb.name)
    if _boxes_overlap(box_a, box_b):
        if pa.mesh is None and pb.mesh is None and _is_solid(pa.shape) and _is_solid(pb.shape):
            volume, shape = _brep_common(pa.shape, pb.shape)
            if volume > MIN_VOLUME:
                return InterferenceResult(**base, kind=OVERLAP, volume=volume, overlap_shape=shape)
        elif pa.mesh is not None or pb.mesh is not None:
            common = _mesh_common(_as_mesh(pa, deflection), _as_mesh(pb, deflection))
            if common is not None and common[0] > MIN_VOLUME:
                return InterferenceResult(**base, kind=OVERLAP, volume=common[0], overlap_mesh=common[1])
    distance, p, q = _distance(pa, pb, deflection)
    points = (tuple(map(float, p)), tuple(map(float, q)))
    if distance <= options.touch_tolerance:
        if options.include_touching:
            return InterferenceResult(**base, kind=TOUCH, distance=float(distance), points=points)
        return None
    if options.clearance > 0 and distance < options.clearance:
        return InterferenceResult(**base, kind=CLEARANCE, distance=float(distance), points=points)
    return None


def check_interference(
    report, parts: list[PartInput], options: InterferenceOptions
) -> list[InterferenceResult]:
    """Job function (see :mod:`cadviewer.core.jobs`): check all pairs of ``parts``.

    Results are sorted: overlaps (largest volume first), then touches, then clearances.
    """
    report.progress(-1, Text(QT_TRANSLATE_NOOP("core", "Finding parts that are close to each other")))
    boxes = [_box(p) for p in parts]
    reach = max(options.touch_tolerance, options.clearance)
    pairs = candidate_pairs(boxes, reach)
    diag = max((float(np.linalg.norm(b[1] - b[0])) for b in boxes if b is not None), default=1.0)
    deflection = max(diag * 0.002, 0.01)
    results: list[InterferenceResult] = []
    for n, (i, j) in enumerate(pairs):
        report.progress(
            n / max(len(pairs), 1),
            Text(
                QT_TRANSLATE_NOOP("core", "Checking pair {n} of {total}"),
                n=n + 1,
                total=len(pairs),
            ),
        )
        result = check_pair(parts[i], parts[j], boxes[i], boxes[j], options, deflection)
        if result is not None:
            results.append(result)
    order = {OVERLAP: 0, TOUCH: 1, CLEARANCE: 2}
    results.sort(key=lambda r: (order[r.kind], -(r.volume or 0.0), r.distance))
    report.progress(1.0, "")
    return results


# ---------------------------------------------------------------------- export
CSV_COLUMNS = (
    QT_TRANSLATE_NOOP("core", "Part A"),
    QT_TRANSLATE_NOOP("core", "Part B"),
    QT_TRANSLATE_NOOP("core", "Type"),
    QT_TRANSLATE_NOOP("core", "Overlap volume ({unit}³)"),
    QT_TRANSLATE_NOOP("core", "Minimum distance ({unit})"),
)


def result_values(r: InterferenceResult, unit: str = "mm") -> tuple[Optional[float], Optional[float]]:
    """(overlap volume in unit³, distance in unit) of a result, None where not applicable."""
    k = to_unit(1.0, unit)
    volume = r.volume * k**3 if r.volume is not None else None
    distance = r.distance * k if r.kind != OVERLAP else None
    return volume, distance


def write_interference_csv(
    path: Path,
    results: Sequence[InterferenceResult],
    headers: Sequence[str],
    kind_names: dict[str, str],
    unit: str = "mm",
    decimals: int = 3,
    delimiter: str = ";",
    decimal_comma: bool = False,
) -> None:
    """Write the result table as CSV (UTF-8 with BOM)."""

    def num(x: Optional[float]) -> str:
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return ""
        text = format_number(x, decimals)
        return text.replace(".", ",") if decimal_comma else text

    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(list(headers))
        for r in results:
            volume, distance = result_values(r, unit)
            writer.writerow([r.name_a, r.name_b, kind_names.get(r.kind, r.kind), num(volume), num(distance)])
