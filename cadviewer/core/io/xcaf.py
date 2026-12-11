"""STEP and IGES import through OpenCASCADE's XCAF document (assembly, names, colours)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from OCC.Core.IFSelect import IFSelect_RetDone
from OCC.Core.Interface import Interface_Static
from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCC.Core.TCollection import TCollection_AsciiString
from OCC.Core.TColStd import TColStd_SequenceOfAsciiString
from OCC.Core.TDF import TDF_Label, TDF_LabelSequence, TDF_Tool
from OCC.Core.TDocStd import TDocStd_Document
from OCC.Core.TopAbs import TopAbs_FACE
from OCC.Core.TopExp import topexp
from OCC.Core.TopLoc import TopLoc_Location
from OCC.Core.TopTools import TopTools_IndexedMapOfShape
from OCC.Core.UnitsMethods import UnitsMethods_LengthUnit_Millimeter
from OCC.Core.XCAFDoc import (
    XCAFDoc_ColorCurv,
    XCAFDoc_ColorGen,
    XCAFDoc_ColorSurf,
    XCAFDoc_ColorTool,
    XCAFDoc_DocumentTool,
)

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import (
    Importer,
    ImportOptions,
    ModelImportError,
    ProgressCallback,
    no_progress,
)
from cadviewer.core.model import RGB, ModelDocument, ModelKind, ModelNode, NodeKind
from cadviewer.core.units import normalize_unit_name

log = logging.getLogger(__name__)

_COLOR_TYPES = (XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv)


def new_xcaf_document() -> TDocStd_Document:
    """Create an empty XCAF document whose length unit is millimetres."""
    doc = TDocStd_Document("cadviewer-xcaf")
    XCAFDoc_DocumentTool.SetLengthUnit(doc, 1.0, UnitsMethods_LengthUnit_Millimeter)
    return doc


def label_entry(label: TDF_Label) -> str:
    """The label's entry string, e.g. "0:1:1:2" (unique within a document)."""
    entry = TCollection_AsciiString()
    TDF_Tool.Entry(label, entry)
    return entry.ToCString()


def _to_rgb(color: Quantity_Color) -> RGB:
    r, g, b = color.Values(Quantity_TOC_sRGB)
    return (round(r, 4), round(g, 4), round(b, 4))


class XcafTreeBuilder:
    """Converts an XCAF document into a :class:`ModelNode` tree.

    Instances (components) are resolved to their part definitions. All shapes are moved
    to global coordinates. Parts with several solids get one BODY child per solid.
    """

    def __init__(self, doc: TDocStd_Document, progress: ProgressCallback = no_progress) -> None:
        self.doc = doc
        self.shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        self.color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        self.progress = progress

    # -- colours ---------------------------------------------------------------------
    def label_color(self, label: TDF_Label) -> Optional[RGB]:
        """Colour attached to a label (instance or definition), if any."""
        color = Quantity_Color()
        for ctype in _COLOR_TYPES:
            # label based lookups are static methods in OCCT
            if XCAFDoc_ColorTool.GetColor(label, ctype, color):
                return _to_rgb(color)
        return None

    def sub_shape_colors(self, label: TDF_Label) -> list[tuple[object, RGB]]:
        """Colours stored on sub-shapes (faces, bodies) of a part definition.

        XCAF keeps coloured sub-shapes as child labels of the part label, so this
        lookup is cheap (unlike a search of the whole document by shape).
        """
        subs = TDF_LabelSequence()
        self.shape_tool.GetSubShapes(label, subs)
        result = []
        for i in range(1, subs.Length() + 1):
            sub = subs.Value(i)
            color = self.label_color(sub)
            if color is not None:
                shape = self.shape_tool.GetShape(sub)
                if shape is not None and not shape.IsNull():
                    result.append((shape, color))
        return result

    @staticmethod
    def face_colors(target_shape, colored: list[tuple[object, RGB]]) -> dict[int, RGB]:
        """Map coloured sub-shapes to face indices of ``target_shape``."""
        result: dict[int, RGB] = {}
        if not colored:
            return result
        fmap = TopTools_IndexedMapOfShape()
        topexp.MapShapes(target_shape, TopAbs_FACE, fmap)
        for sub, color in colored:
            faces = TopTools_IndexedMapOfShape()
            topexp.MapShapes(sub, TopAbs_FACE, faces)
            for j in range(1, faces.Size() + 1):
                index = fmap.FindIndex(faces.FindKey(j))
                if index > 0:
                    result[index] = color
        return result

    @staticmethod
    def body_color(body, colored: list[tuple[object, RGB]]) -> Optional[RGB]:
        """Colour attached to exactly this body, if any."""
        for sub, color in colored:
            if sub.IsSame(body):
                return color
        return None

    # -- tree ------------------------------------------------------------------------
    @staticmethod
    def label_name(label: TDF_Label) -> str:
        """Name attribute of a label ("" if none)."""
        try:
            return label.GetLabelName() or ""
        except Exception:  # pragma: no cover - defensive
            return ""

    def build(self, fallback_name: str) -> ModelNode:
        """Build the tree for all free (top level) shapes."""
        labels = TDF_LabelSequence()
        self.shape_tool.GetFreeShapes(labels)
        tops = [labels.Value(i) for i in range(1, labels.Length() + 1)]
        if not tops:
            raise ModelImportError(Text(QT_TRANSLATE_NOOP("core", "The file contains no geometry.")))
        nodes = [self._build_label(lbl, TopLoc_Location(), None, "") for lbl in tops]
        nodes = [n for n in nodes if n is not None]
        if len(nodes) == 1:
            if not nodes[0].name:
                nodes[0].name = fallback_name
            return nodes[0]
        root = ModelNode(name=fallback_name, kind=NodeKind.ASSEMBLY)
        root.children.extend(nodes)
        return root

    def _build_label(
        self,
        label: TDF_Label,
        loc: TopLoc_Location,
        inherited_color: Optional[RGB],
        instance_name: str,
    ) -> Optional[ModelNode]:
        st = self.shape_tool
        if st.IsReference(label):
            ref = TDF_Label()
            st.GetReferredShape(label, ref)
            comp_loc = st.GetLocation(label)
            color = self.label_color(label) or inherited_color
            name = self.label_name(label)
            return self._build_label(ref, loc.Multiplied(comp_loc), color, name)

        def_name = self.label_name(label)
        name = _choose_name(instance_name, def_name)
        color = self.label_color(label)
        if color is None:
            color = inherited_color

        if st.IsAssembly(label):
            node = ModelNode(name=name, kind=NodeKind.ASSEMBLY, prototype=label_entry(label))
            comps = TDF_LabelSequence()
            st.GetComponents(label, comps)
            for i in range(1, comps.Length() + 1):
                child = self._build_label(comps.Value(i), loc, color, "")
                if child is not None:
                    node.children.append(child)
            return node

        proto = st.GetShape(label)
        if proto is None or proto.IsNull():
            return None
        colored = self.sub_shape_colors(label)
        node = ModelNode(name=name, kind=NodeKind.PART, color=color, prototype=label_entry(label))
        bodies = geometry.solids(proto)
        if len(bodies) <= 1:
            node.shape = proto.Moved(loc) if not loc.IsIdentity() else proto
            node.face_colors = self.face_colors(proto, colored)
        else:
            extra = geometry.free_shells(proto)
            for i, body in enumerate(bodies + extra, start=1):
                body_node = ModelNode(
                    name=f"{name} body {i}",
                    kind=NodeKind.BODY,
                    color=self.body_color(body, colored) or color,
                    prototype=f"{node.prototype}#{i}",
                )
                body_node.shape = body.Moved(loc) if not loc.IsIdentity() else body
                body_node.face_colors = self.face_colors(body, colored)
                node.children.append(body_node)
        return node


def _choose_name(instance_name: str, def_name: str) -> str:
    """Prefer a meaningful instance name, otherwise the part definition name."""
    if instance_name and not instance_name.startswith("=>") and instance_name != "NAUO":
        if not def_name or not instance_name.upper().startswith("NAUO"):
            return instance_name
    return def_name or instance_name


def tessellate_document(doc: ModelDocument, options: ImportOptions, progress: ProgressCallback) -> None:
    """Create display triangulations for all leaf shapes, with progress."""
    leaves = doc.leaf_nodes()
    box = geometry.bounding_box((n.shape for n in leaves), use_triangulation=False)
    deflection = max(geometry.bbox_diagonal(box) * options.linear_deflection, 0.001)
    total = max(len(leaves), 1)
    for i, node in enumerate(leaves):
        progress(
            0.6 + 0.4 * i / total,
            Text(
                QT_TRANSLATE_NOOP("core", "Creating display mesh ({done}/{total})"), done=i + 1, total=total
            ),
        )
        geometry.tessellate(node.shape, deflection, options.angular_deflection)


class _XcafImporter(Importer):
    """Shared code of the STEP and IGES importers."""

    kind = ModelKind.BREP

    def _make_reader(self):  # pragma: no cover - overridden
        raise NotImplementedError

    def _file_units(self, reader) -> str:
        return ""

    def load(
        self, path: Path, options: ImportOptions, progress: ProgressCallback = no_progress
    ) -> ModelDocument:
        Interface_Static.SetCVal("xstep.cascade.unit", "MM")
        progress(-1.0, Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name=path.name))
        reader = self._make_reader()
        reader.SetColorMode(True)
        reader.SetNameMode(True)
        reader.SetLayerMode(True)
        status = reader.ReadFile(str(path))
        if status != IFSelect_RetDone:
            raise ModelImportError(
                Text(
                    QT_TRANSLATE_NOOP(
                        "core",
                        "'{name}' could not be read as a {format} file. "
                        "The file may be damaged or not a valid file of this type.",
                    ),
                    name=path.name,
                    format=self.format_name,
                )
            )
        units = self._file_units(reader)
        progress(0.3, Text(QT_TRANSLATE_NOOP("core", "Converting geometry")))
        doc = new_xcaf_document()
        if not reader.Transfer(doc):
            raise ModelImportError(
                Text(
                    QT_TRANSLATE_NOOP("core", "The geometry in '{name}' could not be converted."),
                    name=path.name,
                )
            )
        progress(0.5, Text(QT_TRANSLATE_NOOP("core", "Reading assembly structure")))
        builder = XcafTreeBuilder(doc, progress)
        root = builder.build(path.stem)
        model = ModelDocument(
            path=path,
            format_name=self.format_name,
            kind=ModelKind.BREP,
            root=root,
            source_units=units,
        )
        if not model.leaf_nodes():
            raise ModelImportError(
                Text(QT_TRANSLATE_NOOP("core", "'{name}' contains no displayable geometry."), name=path.name)
            )
        tessellate_document(model, options, progress)
        progress(1.0, Text(QT_TRANSLATE_NOOP("core", "Done")))
        return model


class StepImporter(_XcafImporter):
    """STEP AP203/AP214/AP242 (.step, .stp)."""

    format_name = "STEP"
    extensions = (".step", ".stp")

    def _make_reader(self):
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader

        return STEPCAFControl_Reader()

    def _file_units(self, reader) -> str:
        names = TColStd_SequenceOfAsciiString()
        angles = TColStd_SequenceOfAsciiString()
        solid = TColStd_SequenceOfAsciiString()
        try:
            reader.ChangeReader().FileUnits(names, angles, solid)
        except Exception:  # pragma: no cover - depends on OCCT build
            return ""
        units = {normalize_unit_name(names.Value(i).ToCString()) for i in range(1, names.Length() + 1)}
        return ", ".join(sorted(u for u in units if u))


class IgesImporter(_XcafImporter):
    """IGES (.iges, .igs)."""

    format_name = "IGES"
    extensions = (".iges", ".igs")

    def _make_reader(self):
        from OCC.Core.IGESCAFControl import IGESCAFControl_Reader

        return IGESCAFControl_Reader()

    def _file_units(self, reader) -> str:
        try:
            model = reader.IGESModel()
            return normalize_unit_name(model.GlobalSection().UnitName().ToCString())
        except Exception:
            return ""
