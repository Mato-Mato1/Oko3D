"""Data model of an opened file: a tree of nodes, each optionally carrying geometry.

The model is independent of the user interface. All geometry is stored in global
coordinates and in millimetres (the internal unit of the program). Nodes are plain
Python objects so a complete :class:`ModelDocument` can be pickled and sent from the
import worker process to the user interface process.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

import numpy as np

RGB = tuple[float, float, float]
"""A colour as (red, green, blue), each 0..1, sRGB."""


class NodeKind(str, enum.Enum):
    """What a node in the model tree represents."""

    ASSEMBLY = "assembly"
    PART = "part"
    BODY = "body"
    LAYER = "layer"  # a layer of a 2D drawing


class ModelKind(str, enum.Enum):
    """The kind of geometry a document contains."""

    BREP = "brep"  # exact geometry (STEP, IGES, BREP)
    MESH = "mesh"  # triangle meshes (STL, OBJ, ...)
    DRAWING = "drawing"  # 2D drawing (DXF)


@dataclass
class MeshData:
    """A triangle mesh in millimetres and global coordinates.

    Attributes:
        vertices: (N, 3) float64 array of vertex positions.
        faces: (M, 3) int64 array of vertex indices (0-based).
    """

    vertices: np.ndarray
    faces: np.ndarray

    @property
    def triangle_count(self) -> int:
        """Number of triangles."""
        return int(len(self.faces))


@dataclass
class ModelNode:
    """One node of the model tree (assembly, part, body or drawing layer).

    Attributes:
        name: Display name.
        kind: What the node represents.
        uid: Stable identifier within its document (path of child indices, e.g. "0/2/1").
            Used to store per-node data (visibility, colours, annotations) in sidecar files.
        shape: OpenCASCADE shape in global coordinates (mm), for leaf nodes.
            For mesh files this is a face carrying only a triangulation.
        mesh: Original triangle data of mesh files (None for B-rep).
        color: Colour from the file, or None to use the default colour.
        prototype: Identifier of the part definition this node is an instance of.
            Several nodes with the same prototype are the same part (used for BOM quantities).
        face_colors: Colours of individual faces, keyed by the 1-based face index in
            ``topexp.MapShapes(shape, TopAbs_FACE)`` order.
        children: Child nodes.
    """

    name: str
    kind: NodeKind
    uid: str = ""
    shape: object = None  # OCC.Core.TopoDS.TopoDS_Shape (kept untyped to stay picklable/importable)
    mesh: Optional[MeshData] = None
    color: Optional[RGB] = None
    prototype: str = ""
    face_colors: dict[int, RGB] = field(default_factory=dict)
    children: list["ModelNode"] = field(default_factory=list)

    def add(self, child: "ModelNode") -> "ModelNode":
        """Append a child and return it."""
        self.children.append(child)
        return child

    def walk(self) -> Iterator["ModelNode"]:
        """Yield this node and all descendants, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()

    def leaves(self) -> Iterator["ModelNode"]:
        """Yield all descendants (including self) that carry geometry."""
        for node in self.walk():
            if node.shape is not None:
                yield node

    @property
    def has_geometry(self) -> bool:
        """True if the node itself carries a shape."""
        return self.shape is not None


@dataclass
class ModelDocument:
    """A loaded file.

    Attributes:
        path: Source file.
        format_name: Human readable format name, e.g. "STEP".
        kind: B-rep, mesh or drawing.
        root: Root node of the model tree.
        source_units: Length unit stated in the file (e.g. "millimetre"), or "" if the
            format has no units (meshes: millimetres are assumed).
        unit_scale: Factor that was applied to convert the file's coordinates to mm.
        warnings: Non-fatal problems found while reading.
    """

    path: Path
    format_name: str
    kind: ModelKind
    root: ModelNode
    source_units: str = ""
    unit_scale: float = 1.0
    warnings: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        """File name without folder."""
        return self.path.name

    def assign_uids(self, prefix: str = "") -> None:
        """Give every node a stable path-based uid ("0", "0/1", ...)."""

        def visit(node: ModelNode, uid: str) -> None:
            node.uid = uid
            for i, child in enumerate(node.children):
                visit(child, f"{uid}/{i}")

        visit(self.root, prefix + "0")

    def nodes(self) -> Iterator[ModelNode]:
        """All nodes of the tree."""
        return self.root.walk()

    def leaf_nodes(self) -> list[ModelNode]:
        """All nodes carrying geometry."""
        return list(self.root.leaves())

    def triangle_count(self) -> int:
        """Total triangles of mesh documents (0 for B-rep, which is tessellated on display)."""
        return sum(n.mesh.triangle_count for n in self.root.walk() if n.mesh is not None)
