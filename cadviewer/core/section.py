"""Section planes: plane definition, slider range and the cut outlines of models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

import numpy as np
from OCC.Core.BRep import BRep_Builder
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCC.Core.gp import gp_Pnt
from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Shape

from cadviewer.core.geometry import BBox
from cadviewer.core.measure import mesh_section_segments, section_edges

Vec3 = tuple[float, float, float]

AXES: dict[str, Vec3] = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
#: Highest number of section planes at the same time.
MAX_PLANES = 3


def _unit(v: Sequence[float]) -> np.ndarray:
    a = np.asarray(v, float)
    n = float(np.linalg.norm(a))
    if n < 1e-12:
        raise ValueError("zero-length normal")
    return a / n


@dataclass
class SectionPlane:
    """One section plane.

    The plane passes through ``base + offset * normal``. Material on the side the
    normal points to is cut away (hidden); ``flipped`` hides the other side instead.

    Attributes:
        axis: "x", "y", "z" or "custom" (taken from a flat face).
        normal: Unit normal of the plane (for x/y/z the axis direction).
        base: Reference point of the plane; the offset is measured from here (mm).
        offset: Position along the normal (mm), set with the slider.
        flipped: Hide the other side.
        enabled: Whether the plane cuts the model.
    """

    axis: str = "z"
    normal: Vec3 = (0.0, 0.0, 1.0)
    base: Vec3 = (0.0, 0.0, 0.0)
    offset: float = 0.0
    flipped: bool = False
    enabled: bool = True

    @classmethod
    def for_axis(cls, axis: str, offset: float = 0.0) -> "SectionPlane":
        """Plane perpendicular to a coordinate axis at ``offset`` (mm)."""
        return cls(axis=axis, normal=AXES[axis], base=(0.0, 0.0, 0.0), offset=offset)

    @classmethod
    def custom(cls, point: Sequence[float], normal: Sequence[float]) -> "SectionPlane":
        """Plane through ``point`` with the given normal (e.g. from a flat face)."""
        n = _unit(normal)
        return cls(axis="custom", normal=tuple(float(x) for x in n), base=tuple(float(x) for x in point))

    @property
    def origin(self) -> Vec3:
        """A point on the plane (mm)."""
        p = np.asarray(self.base, float) + self.offset * np.asarray(self.normal, float)
        return tuple(float(x) for x in p)

    @property
    def cut_normal(self) -> Vec3:
        """Normal pointing to the side that is cut away."""
        n = np.asarray(self.normal, float) * (-1.0 if self.flipped else 1.0)
        return tuple(float(x) for x in n)

    def kept(self, point: Sequence[float]) -> bool:
        """True if the point is on the visible side of the plane."""
        d = np.subtract(point, self.origin) @ np.asarray(self.cut_normal)
        return float(d) <= 1e-9

    def equation(self) -> tuple[float, float, float, float]:
        """Plane equation (a, b, c, d) with a·x + b·y + c·z + d ≥ 0 on the visible side."""
        n = -np.asarray(self.cut_normal, float)
        d = -float(n @ np.asarray(self.origin, float))
        return (float(n[0]), float(n[1]), float(n[2]), d)

    def offset_range(self, bbox: Optional[BBox], margin: float = 0.02) -> tuple[float, float]:
        """Slider range: the model's extent along the normal, slightly enlarged."""
        if bbox is None:
            return (-100.0, 100.0)
        (x0, y0, z0), (x1, y1, z1) = bbox
        corners = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
        proj = (corners - np.asarray(self.base, float)) @ np.asarray(self.normal, float)
        lo, hi = float(proj.min()), float(proj.max())
        pad = max(hi - lo, 1.0) * margin
        return (lo - pad, hi + pad)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form (for saved views)."""
        return {
            "axis": self.axis,
            "normal": list(self.normal),
            "base": list(self.base),
            "offset": self.offset,
            "flipped": self.flipped,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SectionPlane":
        """Inverse of :meth:`to_dict`."""
        return cls(
            axis=str(data.get("axis", "z")),
            normal=tuple(float(x) for x in data.get("normal", (0, 0, 1))),
            base=tuple(float(x) for x in data.get("base", (0, 0, 0))),
            offset=float(data.get("offset", 0.0)),
            flipped=bool(data.get("flipped", False)),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class SectionState:
    """All section planes of a tab."""

    planes: list[SectionPlane] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {"planes": [p.to_dict() for p in self.planes]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SectionState":
        """Inverse of :meth:`to_dict`."""
        return cls([SectionPlane.from_dict(p) for p in data.get("planes", [])][:MAX_PLANES])


def plane_frame(normal: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    """Two unit vectors spanning a plane with the given normal."""
    n = _unit(normal)
    helper = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(n, helper)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return u, v


def plane_rectangle(plane: SectionPlane, bbox: Optional[BBox], margin: float = 0.1) -> list[Vec3]:
    """Four corners of a rectangle on the plane that covers the model's bounding box."""
    origin = np.asarray(plane.origin, float)
    u, v = plane_frame(plane.normal)
    if bbox is None:
        half_u = half_v = 50.0
        centre = origin
    else:
        (x0, y0, z0), (x1, y1, z1) = bbox
        corners = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
        pu, pv = (corners - origin) @ u, (corners - origin) @ v
        size = max(pu.max() - pu.min(), pv.max() - pv.min(), 1.0)
        pad = size * margin
        centre = origin + u * (pu.max() + pu.min()) / 2 + v * (pv.max() + pv.min()) / 2
        half_u = (pu.max() - pu.min()) / 2 + pad
        half_v = (pv.max() - pv.min()) / 2 + pad
    pts = [centre + su * half_u * u + sv * half_v * v for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return [tuple(float(x) for x in p) for p in pts]


def segments_to_edges(segments: np.ndarray) -> Optional[TopoDS_Compound]:
    """Compound of straight edges from (k, 2, 3) line segments (mesh cut outlines)."""
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    count = 0
    for a, b in np.asarray(segments, float).reshape(-1, 2, 3):
        if np.linalg.norm(b - a) < 1e-9:
            continue
        maker = BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, a)), gp_Pnt(*map(float, b)))
        if maker.IsDone():
            builder.Add(comp, maker.Edge())
            count += 1
    return comp if count else None


def cut_outline(
    plane: SectionPlane,
    shape: Optional[TopoDS_Shape] = None,
    mesh: Optional[tuple[np.ndarray, np.ndarray]] = None,
) -> Optional[TopoDS_Shape]:
    """Edges where the plane cuts a B-rep shape or a mesh (None if it misses)."""
    if mesh is not None:
        vertices, faces = mesh
        if len(faces) == 0:
            return None
        return segments_to_edges(mesh_section_segments(vertices, faces, plane.origin, plane.normal))
    if shape is None or shape.IsNull():
        return None
    return section_edges(shape, plane.origin, plane.normal)
