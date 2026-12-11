"""OpenCASCADE native BREP files (.brep)."""

from __future__ import annotations

from pathlib import Path

from OCC.Core.BRep import BRep_Builder
from OCC.Core.BRepTools import breptools
from OCC.Core.TopoDS import TopoDS_Shape

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import (
    Importer,
    ImportOptions,
    ModelImportError,
    ProgressCallback,
    no_progress,
)
from cadviewer.core.io.xcaf import tessellate_document
from cadviewer.core.model import ModelDocument, ModelKind, ModelNode, NodeKind


def read_brep_shape(path: Path) -> TopoDS_Shape:
    """Read a text or binary BREP file into a shape."""
    shape = TopoDS_Shape()
    ok = False
    try:
        ok = breptools.Read(shape, str(path), BRep_Builder())
    except Exception:
        ok = False
    if not ok or shape.IsNull():
        try:
            from OCC.Core.BinTools import binTools

            shape = TopoDS_Shape()
            binTools.Read(shape, str(path))
            ok = not shape.IsNull()
        except Exception:
            ok = False
    if not ok or shape.IsNull():
        raise ModelImportError(
            Text(
                QT_TRANSLATE_NOOP(
                    "core", "'{name}' could not be read as a BREP file. The file may be damaged."
                ),
                name=path.name,
            )
        )
    return shape


class BrepImporter(Importer):
    """OpenCASCADE BREP (.brep). Has no units or names; millimetres are assumed."""

    format_name = "BREP"
    extensions = (".brep", ".brp")
    kind = ModelKind.BREP

    def load(
        self, path: Path, options: ImportOptions, progress: ProgressCallback = no_progress
    ) -> ModelDocument:
        progress(-1.0, Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name=path.name))
        shape = read_brep_shape(path)
        bodies = geometry.solids(shape) + geometry.free_shells(shape)
        root = ModelNode(name=path.stem, kind=NodeKind.PART, prototype="brep")
        if len(bodies) <= 1:
            root.shape = shape
        else:
            for i, body in enumerate(bodies, start=1):
                root.add(ModelNode(name=f"Body {i}", kind=NodeKind.BODY, shape=body, prototype=f"brep#{i}"))
        doc = ModelDocument(path=path, format_name=self.format_name, kind=ModelKind.BREP, root=root)
        tessellate_document(doc, options, progress)
        progress(1.0, Text(QT_TRANSLATE_NOOP("core", "Done")))
        return doc
