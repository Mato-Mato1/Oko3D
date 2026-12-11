"""Small geometry helpers built on OpenCASCADE (no user interface code)."""

from __future__ import annotations

import math
from typing import Iterable, Optional

import numpy as np
from OCC.Core.Bnd import Bnd_Box
from OCC.Core.BRep import BRep_Builder, BRep_Tool
from OCC.Core.BRepBndLib import brepbndlib
from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
from OCC.Core.gp import gp_Pnt
from OCC.Core.Poly import Poly_Triangle, Poly_Triangulation
from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.TopLoc import TopLoc_Location
from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Face, TopoDS_Shape, topods

BBox = tuple[tuple[float, float, float], tuple[float, float, float]]
"""Axis aligned box ((xmin, ymin, zmin), (xmax, ymax, zmax))."""


def bounding_box(shapes: Iterable[TopoDS_Shape], use_triangulation: bool = True) -> Optional[BBox]:
    """Axis aligned bounding box of several shapes, or None if all are empty."""
    box = Bnd_Box()
    for shape in shapes:
        if shape is not None and not shape.IsNull():
            brepbndlib.Add(shape, box, use_triangulation)
    if box.IsVoid():
        return None
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return (xmin, ymin, zmin), (xmax, ymax, zmax)


def bbox_diagonal(box: Optional[BBox]) -> float:
    """Length of the bounding box diagonal (0 for None)."""
    if box is None:
        return 0.0
    (x0, y0, z0), (x1, y1, z1) = box
    return math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)


def tessellate(shape: TopoDS_Shape, linear: float, angular: float = 0.35) -> None:
    """Create (or refine) the display triangulation of a shape in place.

    Args:
        shape: Shape to mesh.
        linear: Absolute chord tolerance in mm.
        angular: Angle tolerance in radians.
    """
    if shape is None or shape.IsNull():
        return
    mesher = BRepMesh_IncrementalMesh(shape, max(linear, 1e-4), False, angular, True)
    mesher.Perform()


def compound(shapes: Iterable[TopoDS_Shape]) -> TopoDS_Compound:
    """Put shapes into one compound."""
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    for shape in shapes:
        if shape is not None and not shape.IsNull():
            builder.Add(comp, shape)
    return comp


def solids(shape: TopoDS_Shape) -> list[TopoDS_Shape]:
    """All solids in a shape."""
    result = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        result.append(exp.Current())
        exp.Next()
    return result


def free_shells(shape: TopoDS_Shape) -> list[TopoDS_Shape]:
    """Shells that are not part of a solid."""
    result = []
    exp = TopExp_Explorer(shape, TopAbs_SHELL, TopAbs_SOLID)
    while exp.More():
        result.append(exp.Current())
        exp.Next()
    return result


def count_faces(shape: TopoDS_Shape) -> int:
    """Number of faces (each shared face counted once per occurrence)."""
    n = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        n += 1
        exp.Next()
    return n


def mesh_to_face(vertices: np.ndarray, faces: np.ndarray) -> TopoDS_Face:
    """Build a face carrying only a triangulation (no exact surface).

    This lets the OpenCASCADE viewer display and pick a triangle mesh like any
    other shape.
    """
    n_nodes, n_tris = len(vertices), len(faces)
    tri = Poly_Triangulation(n_nodes, n_tris, False)
    for i, (x, y, z) in enumerate(np.asarray(vertices, dtype=float).tolist(), start=1):
        tri.SetNode(i, gp_Pnt(x, y, z))
    for i, (a, b, c) in enumerate((np.asarray(faces, dtype=np.int64) + 1).tolist(), start=1):
        tri.SetTriangle(i, Poly_Triangle(a, b, c))
    face = TopoDS_Face()
    BRep_Builder().MakeFace(face, tri)
    return face


def triangulation_arrays(shape: TopoDS_Shape) -> tuple[np.ndarray, np.ndarray]:
    """Collect the display triangulation of a shape as (vertices, faces) arrays in mm.

    The shape must have been tessellated. Face orientation is respected so normals
    point outward.
    """
    verts: list[np.ndarray] = []
    tris: list[np.ndarray] = []
    offset = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation(face, loc)
        exp.Next()
        if poly is None:
            continue
        trsf = loc.Transformation()
        nb_nodes = poly.NbNodes()
        pts = np.empty((nb_nodes, 3))
        for i in range(1, nb_nodes + 1):
            p = poly.Node(i).Transformed(trsf)
            pts[i - 1] = (p.X(), p.Y(), p.Z())
        nb_tris = poly.NbTriangles()
        idx = np.empty((nb_tris, 3), dtype=np.int64)
        reversed_face = face.Orientation() == 1  # TopAbs_REVERSED
        for i in range(1, nb_tris + 1):
            a, b, c = poly.Triangle(i).Get()
            idx[i - 1] = (a, c, b) if reversed_face else (a, b, c)
        verts.append(pts)
        tris.append(idx - 1 + offset)
        offset += nb_nodes
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(verts), np.vstack(tris)


def scale_triangulated_shape(shape: TopoDS_Shape, factor: float) -> TopoDS_Shape:
    """Copy of a shape made of triangulation-only faces, scaled about the origin.

    Used to change the assumed units of mesh files (which have no exact surfaces,
    so OpenCASCADE's normal transformation tools cannot be applied).
    """
    builder = BRep_Builder()
    faces = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        exp.Next()
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation(face, loc)
        if poly is None:
            continue
        trsf = loc.Transformation()
        new = Poly_Triangulation(poly.NbNodes(), poly.NbTriangles(), False)
        for i in range(1, poly.NbNodes() + 1):
            p = poly.Node(i).Transformed(trsf)
            new.SetNode(i, gp_Pnt(p.X() * factor, p.Y() * factor, p.Z() * factor))
        for i in range(1, poly.NbTriangles() + 1):
            new.SetTriangle(i, poly.Triangle(i))
        new_face = TopoDS_Face()
        builder.MakeFace(new_face, new)
        faces.append(new_face)
    if len(faces) == 1:
        return faces[0]
    return compound(faces)
