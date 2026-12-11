"""Geometric properties of model nodes: volume, area, centre of mass, counts.

Exact (B-rep) geometry uses OpenCASCADE's global properties; meshes use their
triangles. Assemblies combine the properties of their parts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np
from OCC.Core.BRepGProp import brepgprop
from OCC.Core.GProp import GProp_GProps
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
from OCC.Core.TopExp import topexp
from OCC.Core.TopTools import TopTools_IndexedMapOfShape

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.model import ModelDocument, ModelKind, ModelNode

Vec3 = tuple[float, float, float]


@dataclass
class NodeProperties:
    """Properties of a node (all lengths in mm).

    Attributes:
        bbox: Axis aligned bounding box, or None.
        volume: Enclosed volume in mm³ (None if not a closed solid / mesh).
        area: Surface area in mm².
        center_of_mass: Centre of the volume (or of the surface if there is no volume).
        solids, faces, edges: Topology counts (B-rep).
        triangles: Triangle count (meshes).
        parts: Number of parts with geometry below this node.
        watertight: For meshes, whether the mesh is closed (volume is meaningful).
        notes: Remarks shown to the user (e.g. "mesh is open").
    """

    bbox: Optional[geometry.BBox] = None
    volume: Optional[float] = None
    area: float = 0.0
    center_of_mass: Optional[Vec3] = None
    solids: int = 0
    faces: int = 0
    edges: int = 0
    triangles: int = 0
    parts: int = 0
    watertight: Optional[bool] = None
    notes: list[str] = field(default_factory=list)

    @property
    def size(self) -> Optional[Vec3]:
        """Bounding box dimensions (dx, dy, dz)."""
        if self.bbox is None:
            return None
        (x0, y0, z0), (x1, y1, z1) = self.bbox
        return (x1 - x0, y1 - y0, z1 - z0)


def _count(shape, kind) -> int:
    shapes = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, kind, shapes)
    return shapes.Size()


def brep_properties(shape) -> NodeProperties:
    """Exact properties of one B-rep shape."""
    props = NodeProperties(parts=1)
    props.bbox = geometry.bounding_box([shape], use_triangulation=False)
    props.solids = _count(shape, TopAbs_SOLID)
    props.faces = _count(shape, TopAbs_FACE)
    props.edges = _count(shape, TopAbs_EDGE)
    surface = GProp_GProps()
    brepgprop.SurfaceProperties(shape, surface)
    props.area = surface.Mass()
    if props.solids:
        volume = GProp_GProps()
        brepgprop.VolumeProperties(shape, volume)
        props.volume = abs(volume.Mass())
        c = volume.CentreOfMass()
    else:
        c = surface.CentreOfMass()
        if props.faces:
            props.notes.append(Text(QT_TRANSLATE_NOOP("core", "No closed solid: volume not available.")))
    if props.area > 0 or props.volume:
        props.center_of_mass = (c.X(), c.Y(), c.Z())
    return props


def mesh_properties(vertices: np.ndarray, faces: np.ndarray) -> NodeProperties:
    """Properties of a triangle mesh (volume only for closed meshes)."""
    import trimesh

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    props = NodeProperties(parts=1, triangles=len(faces))
    if len(vertices):
        props.bbox = (tuple(vertices.min(axis=0)), tuple(vertices.max(axis=0)))  # type: ignore[assignment]
    props.area = float(mesh.area)
    props.watertight = bool(mesh.is_watertight)
    if props.watertight:
        props.volume = abs(float(mesh.volume))
        props.center_of_mass = tuple(float(v) for v in mesh.center_mass)  # type: ignore[assignment]
    else:
        props.notes.append(Text(QT_TRANSLATE_NOOP("core", "Mesh is not closed: volume is not available.")))
        tri_centers = mesh.triangles_center
        weights = mesh.area_faces
        if weights.sum() > 0:
            props.center_of_mass = tuple(  # type: ignore[assignment]
                float(v) for v in np.average(tri_centers, axis=0, weights=weights)
            )
    return props


def combine(items: Iterable[NodeProperties]) -> NodeProperties:
    """Combine the properties of several parts (assembly totals)."""
    total = NodeProperties()
    boxes = []
    com_sum = np.zeros(3)
    com_weight = 0.0
    volume_known = True
    any_item = False
    for p in items:
        any_item = True
        total.area += p.area
        total.solids += p.solids
        total.faces += p.faces
        total.edges += p.edges
        total.triangles += p.triangles
        total.parts += p.parts
        if p.bbox is not None:
            boxes.append(p.bbox)
        if p.volume is None:
            volume_known = False
        else:
            total.volume = (total.volume or 0.0) + p.volume
        if p.center_of_mass is not None:
            w = p.volume if p.volume else p.area
            com_sum += np.asarray(p.center_of_mass) * w
            com_weight += w
        for note in p.notes:
            if note not in total.notes:
                total.notes.append(note)
    if not any_item:
        return total
    if not volume_known:
        total.volume = None
    if boxes:
        lo = np.min([b[0] for b in boxes], axis=0)
        hi = np.max([b[1] for b in boxes], axis=0)
        total.bbox = (tuple(map(float, lo)), tuple(map(float, hi)))  # type: ignore[assignment]
    if com_weight > 0:
        total.center_of_mass = tuple(map(float, com_sum / com_weight))  # type: ignore[assignment]
    return total


def node_properties(node: ModelNode, document: ModelDocument, cache: Optional[dict] = None) -> NodeProperties:
    """Properties of any node; assemblies are combined from their parts.

    Args:
        cache: Optional dict (keyed by node uid) to reuse results of leaves.
    """

    def leaf(n: ModelNode) -> NodeProperties:
        key = n.uid
        if cache is not None and key in cache:
            return cache[key]
        if n.mesh is not None:
            p = mesh_properties(n.mesh.vertices, n.mesh.faces)
        elif document.kind == ModelKind.DRAWING:
            p = NodeProperties(parts=1, edges=_count(n.shape, TopAbs_EDGE))
            p.bbox = geometry.bounding_box([n.shape], use_triangulation=False)
        else:
            p = brep_properties(n.shape)
        if cache is not None:
            cache[key] = p
        return p

    leaves = list(node.leaves())
    if len(leaves) == 1 and leaves[0] is node:
        return leaf(node)
    return combine(leaf(n) for n in leaves)
