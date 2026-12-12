"""Exporters: write a model (or selected parts of it) to STEP, IGES, BREP or mesh formats.

* STEP and IGES are written through an XCAF document, so the assembly structure,
  part names and colours are kept. Instances of the same part stay one part.
* BREP writes all parts as one compound (OpenCASCADE's native format has no names).
* STL, OBJ, PLY, 3MF and glTF/GLB are written with trimesh. B-rep parts are
  tessellated first with the chosen quality.

Exact geometry cannot be created from triangles, so mesh models can only be exported
to mesh formats; the error message explains this.

The original file is never touched: exporting always writes a new file.
"""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from cadviewer.app_info import APP_NAME, APP_VERSION
from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import (
    Exporter,
    ModelExportError,
    ProgressCallback,
    exporters,
    no_progress,
    register_exporter,
)
from cadviewer.core.model import RGB, ModelDocument, ModelKind, ModelNode
from cadviewer.core.units import LENGTH_UNITS

log = logging.getLogger(__name__)

#: Tessellation quality presets: name -> chord tolerance relative to the model size.
QUALITY = {"coarse": 0.004, "medium": 0.001, "fine": 0.0002}


@dataclass
class ExportOptions:
    """Settings for writing a file.

    Attributes:
        unit: Length unit of the written file ("mm", "cm", "m" or "in").
        linear_deflection: Mesh formats: chord tolerance relative to the model size.
        angular_deflection: Mesh formats: angle tolerance in radians.
        stl_ascii: Write STL as text instead of binary.
    """

    unit: str = "mm"
    linear_deflection: float = QUALITY["medium"]
    angular_deflection: float = 0.3
    stl_ascii: bool = False


@dataclass
class ExportSource:
    """What to export: a model tree (possibly reduced to selected parts).

    Attributes:
        name: Name of the model (used for the root of STEP files and mesh scenes).
        kind: B-rep or mesh.
        root: Root node; leaves carry the geometry in mm.
    """

    name: str
    kind: ModelKind
    root: ModelNode

    @classmethod
    def from_document(cls, document: ModelDocument, uids: Optional[Iterable[str]] = None) -> "ExportSource":
        """The whole document, or only the nodes ``uids`` (with their children and parents)."""
        if uids is None:
            return cls(document.path.stem, document.kind, document.root)
        wanted = set(uids)

        def prune(node: ModelNode, inside: bool) -> Optional[ModelNode]:
            inside = inside or node.uid in wanted
            kids = [k for k in (prune(c, inside) for c in node.children) if k is not None]
            if not inside and not kids:
                return None
            if inside and node.shape is not None:
                clone = copy.copy(node)
                clone.children = kids
                return clone
            if not kids:
                return None
            clone = copy.copy(node)
            clone.children = kids
            if not inside:
                clone.shape = None  # a parent that is not selected itself has no own geometry
            return clone

        root = prune(document.root, False)
        if root is None:
            raise ModelExportError(Text(QT_TRANSLATE_NOOP("core", "Nothing is selected to export.")))
        return cls(document.path.stem, document.kind, root)

    def leaves(self) -> list[ModelNode]:
        """Nodes with geometry."""
        return list(self.root.leaves())


def _unit_factor(unit: str) -> float:
    """Divide millimetres by this to get ``unit``."""
    return LENGTH_UNITS[unit]


def _scaled(shape, unit: str):
    factor = _unit_factor(unit)
    if abs(factor - 1.0) < 1e-12:
        return shape
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetScale(gp_Pnt(0, 0, 0), 1.0 / factor)
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def creator() -> str:
    """Name written into exported files as the program that made them ("Oko3D 0.7.0")."""
    return f"{APP_NAME} {APP_VERSION}"


def _write_error(path: Path, details: str) -> ModelExportError:
    return ModelExportError(
        Text(
            QT_TRANSLATE_NOOP("core", "Could not write '{name}': {details}"),
            name=Path(path).name,
            details=details,
        )
    )


# ---------------------------------------------------------------------- STEP / IGES
class _XcafExporter(Exporter):
    accepts = (ModelKind.BREP,)
    _unit_names: dict[str, str] = {}
    #: True if the writer only labels the unit and the numbers must be converted here.
    _scale_geometry = False

    def _build_document(self, source: ExportSource, progress: ProgressCallback, unit: str = "mm"):
        from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_sRGB
        from OCC.Core.TDataStd import TDataStd_Name
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

        from cadviewer.core.io.xcaf import new_xcaf_document

        doc = new_xcaf_document()
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        parts: dict[tuple, object] = {}
        leaves = source.leaves()
        done = [0]

        def name(label, text: str) -> None:
            if text:
                TDataStd_Name.Set(label, text)

        def color(label, rgb: Optional[RGB]) -> None:
            if rgb is not None:
                color_tool.SetColor(
                    label, Quantity_Color(*map(float, rgb), Quantity_TOC_sRGB), XCAFDoc_ColorSurf
                )

        def part_label(node: ModelNode):
            shape = node.shape
            if unit != "mm" and self._scale_geometry:
                # the STEP writer labels the file with the unit but does not convert the
                # numbers, so the geometry is scaled here (instances become separate parts)
                shape = _scaled(shape, unit)
            base = shape.Located(TopLoc_Location())
            key = (node.prototype, base.TShape().__hash__(), node.color)
            label = parts.get(key)
            if label is None:
                label = shape_tool.AddShape(base, False)
                name(label, _definition_name(node))
                color(label, node.color)
                parts[key] = label
            done[0] += 1
            progress(0.5 * done[0] / max(len(leaves), 1), "")
            # a copy: the location belongs to ``shape``, which may be a temporary
            return label, TopLoc_Location(shape.Location().Transformation())

        def build(node: ModelNode):
            """Label of the node's definition and its placement."""
            if node.shape is not None:
                return part_label(node)
            assembly = shape_tool.NewShape()
            name(assembly, node.name)
            for child in node.children:
                if child.shape is None and not any(True for _ in child.leaves()):
                    continue
                label, loc = build(child)
                component = shape_tool.AddComponent(assembly, label, loc)
                name(component, child.name)
            return assembly, TopLoc_Location()

        root = source.root
        if root.shape is None and not root.children:
            raise ModelExportError(Text(QT_TRANSLATE_NOOP("core", "The model contains no geometry.")))
        build(root)
        shape_tool.UpdateAssemblies()
        return doc

    def write(
        self,
        source: ExportSource,
        path: Path,
        options: ExportOptions,
        progress: ProgressCallback = no_progress,
    ) -> None:
        """Write ``source`` to ``path``."""
        from OCC.Core.Interface import Interface_Static

        Interface_Static.SetCVal("xstep.cascade.unit", "MM")
        doc = self._build_document(source, progress, options.unit)
        progress(0.6, Text(QT_TRANSLATE_NOOP("core", "Writing {name}"), name=Path(path).name))
        self._write(doc, Path(path), self._unit_names.get(options.unit, "MM"))
        progress(1.0, "")


class StepExporter(_XcafExporter):
    """STEP AP214 with assembly structure, names and colours."""

    format_name = "STEP"
    extensions = (".step", ".stp")
    _unit_names = {"mm": "MM", "cm": "CM", "m": "M", "in": "INCH"}
    _scale_geometry = True

    def _write(self, doc, path: Path, unit: str) -> None:
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.Interface import Interface_Static
        from OCC.Core.STEPCAFControl import STEPCAFControl_Writer
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Controller

        STEPControl_Controller.Init()  # registers the write.step.* parameters
        Interface_Static.SetCVal("write.step.unit", unit)
        Interface_Static.SetCVal("write.step.schema", "AP214IS")
        writer = STEPCAFControl_Writer()
        writer.ChangeWriter().Model(True)  # a new model picks up the unit set above
        writer.SetColorMode(True)
        writer.SetNameMode(True)
        if not writer.Transfer(doc, STEPControl_AsIs):
            raise _write_error(path, "transfer failed")
        from OCC.Core.APIHeaderSection import APIHeaderSection_MakeHeader
        from OCC.Core.TCollection import TCollection_HAsciiString

        header = APIHeaderSection_MakeHeader(writer.ChangeWriter().Model())
        header.SetOriginatingSystem(TCollection_HAsciiString(creator()))
        header.SetName(TCollection_HAsciiString(path.name))
        if writer.Write(str(path)) != IFSelect_RetDone:
            raise _write_error(path, "write failed")


class IgesExporter(_XcafExporter):
    """IGES with names and colours (IGES has no real assembly structure)."""

    format_name = "IGES"
    extensions = (".iges", ".igs")
    _unit_names = {"mm": "MM", "cm": "CM", "m": "M", "in": "INCH"}

    def _write(self, doc, path: Path, unit: str) -> None:
        from OCC.Core.IGESCAFControl import IGESCAFControl_Writer
        from OCC.Core.IGESControl import IGESControl_Controller
        from OCC.Core.Interface import Interface_Static

        IGESControl_Controller.Init()  # registers the write.iges.* parameters

        Interface_Static.SetCVal("write.iges.unit", unit)
        Interface_Static.SetIVal("write.iges.brep.mode", 1)  # faces as B-rep entities
        writer = IGESCAFControl_Writer()
        writer.SetColorMode(True)
        writer.SetNameMode(True)
        if not writer.Transfer(doc):
            raise _write_error(path, "transfer failed")
        from OCC.Core.TCollection import TCollection_HAsciiString

        model = writer.Model()
        section = model.GlobalSection()
        section.SetSendName(TCollection_HAsciiString(creator()))  # product ID of the sender
        section.SetFileName(TCollection_HAsciiString(path.name))
        model.SetGlobalSection(section)
        if not writer.Write(str(path)):
            raise _write_error(path, "write failed")


class BrepExporter(Exporter):
    """OpenCASCADE's native format: all parts in one compound."""

    format_name = "BREP"
    extensions = (".brep",)
    accepts = (ModelKind.BREP,)

    def write(
        self,
        source: ExportSource,
        path: Path,
        options: ExportOptions,
        progress: ProgressCallback = no_progress,
    ) -> None:
        """Write ``source`` to ``path``."""
        from OCC.Core.BRepTools import breptools

        shape = _scaled(geometry.compound(n.shape for n in source.leaves()), options.unit)
        progress(0.5, Text(QT_TRANSLATE_NOOP("core", "Writing {name}"), name=Path(path).name))
        if not breptools.Write(shape, str(path)):
            raise _write_error(path, "write failed")
        progress(1.0, "")


# ---------------------------------------------------------------------- mesh formats
def _node_mesh(node: ModelNode, deflection: float, angular: float) -> tuple[np.ndarray, np.ndarray]:
    if node.mesh is not None:
        return node.mesh.vertices, node.mesh.faces
    geometry.tessellate(node.shape, deflection, angular)
    return geometry.triangulation_arrays(node.shape)


def _definition_name(node: ModelNode) -> str:
    head, sep, tail = node.name.rpartition(":")
    return head if sep and tail.isdigit() and head else node.name


class MeshExporter(Exporter):
    """STL, OBJ, PLY, 3MF, glTF and GLB through trimesh."""

    accepts = (ModelKind.BREP, ModelKind.MESH)

    def __init__(self, format_name: str, extensions: tuple[str, ...], file_type: str) -> None:
        self.format_name = format_name
        self.extensions = extensions
        self.file_type = file_type

    def _meshes(self, source: ExportSource, options: ExportOptions, progress: ProgressCallback):
        import trimesh

        leaves = source.leaves()
        box = geometry.bounding_box(n.shape for n in leaves if n.shape is not None)
        deflection = max(geometry.bbox_diagonal(box) * options.linear_deflection, 1e-3)
        factor = _unit_factor(options.unit)
        meshes = []
        names: dict[str, int] = {}
        for i, node in enumerate(leaves):
            progress(0.8 * i / max(len(leaves), 1), Text(QT_TRANSLATE_NOOP("core", "Creating triangles")))
            vertices, faces = _node_mesh(node, deflection, options.angular_deflection)
            if len(faces) == 0:
                continue
            mesh = trimesh.Trimesh(np.asarray(vertices, float) / factor, np.asarray(faces), process=False)
            rgb = node.color or (0.7, 0.7, 0.7)
            colors = np.tile(np.array([*(int(round(c * 255)) for c in rgb), 255], np.uint8), (len(faces), 1))
            mesh.visual = trimesh.visual.ColorVisuals(mesh, face_colors=colors)
            base = node.name or "part"
            names[base] = names.get(base, 0) + 1
            mesh.metadata["name"] = base if names[base] == 1 else f"{base}_{names[base]}"
            meshes.append(mesh)
        if not meshes:
            raise ModelExportError(Text(QT_TRANSLATE_NOOP("core", "The model contains no geometry.")))
        return meshes

    def write(
        self,
        source: ExportSource,
        path: Path,
        options: ExportOptions,
        progress: ProgressCallback = no_progress,
    ) -> None:
        """Write ``source`` to ``path``."""
        import trimesh

        path = Path(path)
        meshes = self._meshes(source, options, progress)
        progress(0.85, Text(QT_TRANSLATE_NOOP("core", "Writing {name}"), name=path.name))
        try:
            if self.file_type in ("stl", "ply"):
                merged = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
                if self.file_type == "stl":
                    data = (
                        trimesh.exchange.stl.export_stl_ascii(merged).encode("ascii")
                        if options.stl_ascii
                        else trimesh.exchange.stl.export_stl(merged)
                    )
                else:
                    data = trimesh.exchange.ply.export_ply(merged, encoding="binary")
                path.write_bytes(data)
            else:
                scene = trimesh.Scene()
                for mesh in meshes:
                    scene.add_geometry(mesh, node_name=mesh.metadata["name"], geom_name=mesh.metadata["name"])
                if self.file_type == "gltf":
                    files = trimesh.exchange.gltf.export_gltf(
                        scene, embed_buffers=True, tree_postprocessor=_gltf_generator
                    )
                    data = next(v for k, v in files.items() if k.endswith(".gltf"))
                    path.write_bytes(data)
                elif self.file_type == "glb":
                    path.write_bytes(
                        trimesh.exchange.gltf.export_glb(scene, tree_postprocessor=_gltf_generator)
                    )
                elif self.file_type == "obj":
                    merged = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
                    text = trimesh.exchange.obj.export_obj(merged, include_color=True, include_normals=False)
                    path.write_text(text, encoding="utf-8")
                else:
                    scene.metadata["Application"] = creator()  # 3MF core metadata
                    data = scene.export(file_type=self.file_type)
                    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        except OSError as exc:
            raise _write_error(path, exc.strerror or str(exc)) from exc
        progress(1.0, "")


def _gltf_generator(tree: dict) -> None:
    """Names this program as the glTF file's generator."""
    tree.setdefault("asset", {})["generator"] = creator()


def mesh_exporters() -> list[MeshExporter]:
    """One exporter per mesh format."""
    return [
        MeshExporter("STL", (".stl",), "stl"),
        MeshExporter("OBJ", (".obj",), "obj"),
        MeshExporter("PLY", (".ply",), "ply"),
        MeshExporter("3MF", (".3mf",), "3mf"),
        MeshExporter("glTF", (".gltf",), "gltf"),
        MeshExporter("GLB", (".glb",), "glb"),
    ]


def register_builtin_exporters() -> None:
    """Register the formats above (called once by the format registry)."""
    for exp in (StepExporter(), IgesExporter(), BrepExporter(), *mesh_exporters()):
        register_exporter(exp)


# ---------------------------------------------------------------------- entry points
def exporter_for(path: Path) -> Optional[Exporter]:
    """The exporter for a file extension, or None."""
    ext = Path(path).suffix.lower()
    return next((e for e in exporters() if ext in e.extensions), None)


def export_formats(kind: ModelKind) -> list[tuple[Exporter, bool]]:
    """All export formats with whether they accept models of ``kind``."""
    return [(e, kind in e.accepts) for e in exporters()]


def why_not(exporter: Exporter, kind: ModelKind) -> str:
    """Explanation shown when a model kind cannot be written to a format ("" if it can)."""
    if kind in exporter.accepts:
        return ""
    if kind == ModelKind.MESH:
        return Text(
            QT_TRANSLATE_NOOP(
                "core",
                "A mesh model consists only of triangles. {format} stores exact geometry "
                "(surfaces such as planes, cylinders and curves), which cannot be recovered "
                "from triangles. Export the mesh to STL, OBJ, PLY, 3MF or glTF instead.",
            ),
            format=exporter.format_name,
        )
    if kind == ModelKind.DRAWING:
        return Text(QT_TRANSLATE_NOOP("core", "2D drawings cannot be exported."))
    return Text(
        QT_TRANSLATE_NOOP("core", "This model cannot be exported to {format}."), format=exporter.format_name
    )


def export_model(
    source: ExportSource,
    path: Path,
    options: Optional[ExportOptions] = None,
    progress: ProgressCallback = no_progress,
) -> Path:
    """Write ``source`` to ``path``; the format follows the file extension.

    Raises:
        ModelExportError: Unknown format, a format that cannot hold this kind of model,
            or a write error.
    """
    path = Path(path)
    exporter = exporter_for(path)
    if exporter is None:
        raise ModelExportError(
            Text(QT_TRANSLATE_NOOP("core", "Unknown export format '{ext}'."), ext=path.suffix or path.name)
        )
    reason = why_not(exporter, source.kind)
    if reason:
        raise ModelExportError(reason)
    exporter.write(source, path, options or ExportOptions(), progress)
    return path


def export_job(report, source: ExportSource, path: str, options: ExportOptions) -> str:
    """Job function (see :mod:`cadviewer.core.jobs`) for exporting in the background."""
    from cadviewer.core.jobs import JobError

    try:
        export_model(source, Path(path), options, report.progress)
    except ModelExportError as exc:
        raise JobError(exc.args[0] if exc.args else str(exc)) from exc
    return path


# ---------------------------------------------------------------------- batch conversion
@dataclass
class BatchItem:
    """Result of converting one file.

    Attributes:
        source: Input file.
        target: Written file ("" if it failed).
        error: Error message ("" on success).
    """

    source: str
    target: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        """True if the file was converted."""
        return not self.error


@dataclass
class BatchSummary:
    """All results of a batch conversion."""

    items: list[BatchItem] = field(default_factory=list)

    @property
    def succeeded(self) -> int:
        """Number of converted files."""
        return sum(1 for i in self.items if i.ok)

    @property
    def failed(self) -> int:
        """Number of files that could not be converted."""
        return sum(1 for i in self.items if not i.ok)


def batch_target(source: Path, out_dir: Path, extension: str, used: Optional[set] = None) -> Path:
    """Output file name: the same name with the new extension.

    Never the input file itself, and never a name already written in this batch
    (``bracket.step`` and ``bracket.stl`` become ``bracket.stl`` and ``bracket_stl.stl``).
    """
    source = Path(source)
    used = used if used is not None else set()
    candidates = [
        source.stem + extension,
        f"{source.stem}_{source.suffix.lstrip('.').lower()}{extension}",
    ]
    for name in candidates:
        target = Path(out_dir) / name
        if target.resolve() != source.resolve() and target.resolve() not in used:
            break
    else:
        n = 2
        while True:
            target = Path(out_dir) / f"{source.stem}_{n}{extension}"
            if target.resolve() != source.resolve() and target.resolve() not in used:
                break
            n += 1
    used.add(target.resolve())
    return target


def batch_convert(
    report, files: list[str], out_dir: str, extension: str, options: ExportOptions, import_options=None
) -> BatchSummary:
    """Job function: convert every file in ``files`` to ``extension`` in ``out_dir``.

    Each finished file is also sent as an event (:class:`BatchItem`) for live progress.
    A file that fails does not stop the others.
    """
    from cadviewer.core.io.base import ModelImportError, load_model

    summary = BatchSummary()
    used = {Path(f).resolve() for f in files}  # never overwrite an input file
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for n, name in enumerate(files):
        src = Path(name)
        report.progress(
            n / max(len(files), 1),
            Text(
                QT_TRANSLATE_NOOP("core", "Converting {name} ({n} of {total})"),
                name=src.name,
                n=n + 1,
                total=len(files),
            ),
        )
        item = BatchItem(str(src))
        try:
            doc = load_model(src, import_options)
            target = batch_target(src, out, extension, used)
            export_model(ExportSource.from_document(doc), target, options)
            item.target = str(target)
        except (ModelImportError, ModelExportError) as exc:
            item.error = exc.args[0] if exc.args else str(exc)
        except MemoryError:
            item.error = Text(QT_TRANSLATE_NOOP("core", "Not enough memory."))
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the batch
            log.exception("Batch conversion of %s failed", src)
            item.error = Text(QT_TRANSLATE_NOOP("core", "Unexpected error: {details}"), details=str(exc))
        summary.items.append(item)
        report.event(item)
    report.progress(1.0, "")
    return summary


def find_model_files(folder: Path, recursive: bool = False) -> list[Path]:
    """Supported model files in a folder (sorted; sidecar files are ignored)."""
    from cadviewer.core.io.base import is_supported

    pattern = "**/*" if recursive else "*"
    return sorted(p for p in Path(folder).glob(pattern) if p.is_file() and is_supported(p))
