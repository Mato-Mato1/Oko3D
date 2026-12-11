"""Triangle mesh formats read with trimesh: STL, OBJ, PLY, 3MF, glTF/GLB, OFF."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import (
    Importer,
    ImportOptions,
    ModelImportError,
    ProgressCallback,
    no_progress,
)
from cadviewer.core.model import (
    RGB,
    MeshData,
    ModelDocument,
    ModelKind,
    ModelNode,
    NodeKind,
)

log = logging.getLogger(__name__)


def _main_color(mesh) -> Optional[RGB]:
    """Representative colour of a trimesh mesh, or None for the default colour."""
    try:
        visual = mesh.visual
        if visual.kind == "texture":
            material = getattr(visual, "material", None)
            color = getattr(material, "main_color", None)
        elif visual.kind in ("face", "vertex"):
            color = visual.main_color
        else:
            return None
        if color is None:
            return None
        r, g, b = (float(c) / 255.0 for c in np.asarray(color)[:3])
        # trimesh reports a neutral grey (102,102,102) when nothing is defined
        if abs(r - g) < 1e-3 and abs(g - b) < 1e-3 and abs(r - 0.4) < 0.01:
            return None
        return (round(r, 4), round(g, 4), round(b, 4))
    except Exception:
        return None


class MeshImporter(Importer):
    """All mesh formats supported by trimesh."""

    kind = ModelKind.MESH

    def __init__(self, format_name: str, extensions: tuple[str, ...], file_type: str) -> None:
        self.format_name = format_name
        self.extensions = extensions
        self.file_type = file_type

    def load(
        self, path: Path, options: ImportOptions, progress: ProgressCallback = no_progress
    ) -> ModelDocument:
        import trimesh

        progress(-1.0, Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name=path.name))
        try:
            scene = trimesh.load(str(path), file_type=self.file_type, force="scene", process=True)
        except Exception as exc:
            log.exception("trimesh failed on %s", path)
            raise ModelImportError(
                Text(
                    QT_TRANSLATE_NOOP(
                        "core",
                        "'{name}' could not be read as a {format} file. "
                        "The file may be damaged.\n\nDetails: {details}",
                    ),
                    name=path.name,
                    format=self.format_name,
                    details=str(exc),
                )
            ) from exc

        items = []  # (name, Trimesh in world coordinates)
        warnings: list[str] = []
        for node_name in scene.graph.nodes_geometry:
            transform, geom_name = scene.graph[node_name]
            geom = scene.geometry.get(geom_name)
            if not isinstance(geom, trimesh.Trimesh):
                warnings.append(
                    Text(
                        QT_TRANSLATE_NOOP("core", "Skipped non-mesh element '{name}' (points or lines)."),
                        name=geom_name,
                    )
                )
                continue
            if len(geom.faces) == 0:
                continue
            mesh = geom.copy()
            mesh.apply_transform(transform)
            items.append((str(node_name), mesh))
        if not items:
            raise ModelImportError(
                Text(QT_TRANSLATE_NOOP("core", "'{name}' contains no triangles."), name=path.name)
            )

        scale = options.mesh_units_scale
        total_tris = sum(len(m.faces) for _, m in items)
        done = 0
        root = ModelNode(name=path.stem, kind=NodeKind.ASSEMBLY if len(items) > 1 else NodeKind.PART)
        for i, (name, mesh) in enumerate(items):
            progress(
                0.3 + 0.7 * done / max(total_tris, 1),
                Text(
                    QT_TRANSLATE_NOOP("core", "Preparing mesh ({done}/{total})"), done=i + 1, total=len(items)
                ),
            )
            verts = np.asarray(mesh.vertices, dtype=np.float64) * scale
            faces = np.asarray(mesh.faces, dtype=np.int64)
            node = (
                root
                if len(items) == 1
                else root.add(ModelNode(name=_clean_name(name, i), kind=NodeKind.PART))
            )
            node.mesh = MeshData(vertices=verts, faces=faces)
            # Display copy: vertices split along sharp edges (> 30 deg) so shading
            # is smooth on curved areas and crisp on edges.
            try:
                shaded = trimesh.graph.smooth_shade(mesh, angle=np.radians(30))
                d_verts = np.asarray(shaded.vertices, dtype=np.float64) * scale
                d_faces = np.asarray(shaded.faces, dtype=np.int64)
            except Exception:  # pragma: no cover - fall back to the merged mesh
                d_verts, d_faces = verts, faces
            node.shape = geometry.mesh_to_face(d_verts, d_faces)
            node.color = _main_color(mesh)
            node.prototype = f"mesh:{node.name}"
            done += len(faces)

        progress(1.0, Text(QT_TRANSLATE_NOOP("core", "Done")))
        return ModelDocument(
            path=path,
            format_name=self.format_name,
            kind=ModelKind.MESH,
            root=root,
            source_units="" if scale == 1.0 else f"scaled x{scale:g}",
            unit_scale=scale,
            warnings=warnings,
        )


def _clean_name(name: str, index: int) -> str:
    """Readable part name from a scene node name."""
    name = name.strip()
    if not name or name.startswith("geometry_"):
        return f"Mesh {index + 1}"
    return name


def mesh_importers() -> list[MeshImporter]:
    """One importer per mesh format."""
    return [
        MeshImporter("STL", (".stl",), "stl"),
        MeshImporter("OBJ", (".obj",), "obj"),
        MeshImporter("PLY", (".ply",), "ply"),
        MeshImporter("3MF", (".3mf",), "3mf"),
        MeshImporter("glTF", (".gltf",), "gltf"),
        MeshImporter("GLB", (".glb",), "glb"),
        MeshImporter("OFF", (".off",), "off"),
    ]


def set_mesh_units(document: ModelDocument, unit: str) -> None:
    """Re-interpret a mesh document's coordinates as being in ``unit``.

    Mesh files carry no units; they are read as millimetres. If the file was in fact
    written in another unit (for example inches), this rescales all geometry so that
    measurements are correct. ``unit`` is a key of :data:`cadviewer.core.units.LENGTH_UNITS`.
    """
    from cadviewer.core.units import LENGTH_UNITS

    if document.kind != ModelKind.MESH:
        raise ValueError("Only mesh documents have selectable units")
    new_scale = LENGTH_UNITS[unit]
    factor = new_scale / document.unit_scale
    if abs(factor - 1.0) > 1e-12:
        for node in document.nodes():
            if node.mesh is not None:
                node.mesh.vertices = node.mesh.vertices * factor
            if node.shape is not None:
                node.shape = geometry.scale_triangulated_shape(node.shape, factor)
    document.unit_scale = new_scale
    document.source_units = unit
