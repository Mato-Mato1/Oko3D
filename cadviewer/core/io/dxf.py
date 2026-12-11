"""2D DXF drawings read with ezdxf. Each layer becomes a node with its curves."""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from pathlib import Path
from typing import Optional

from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon
from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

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


def _layer_color(doc, layer_name: str) -> Optional[RGB]:
    """Colour of a DXF layer (None for ACI 7 white/black, which adapts to the theme)."""
    from ezdxf import colors

    try:
        layer = doc.layers.get(layer_name)
    except Exception:
        return None
    try:
        rgb = layer.rgb
        if rgb is not None:
            return tuple(round(c / 255.0, 4) for c in rgb)  # type: ignore[return-value]
        aci = abs(layer.color)
        if aci in (0, 7, 256):
            return None
        r, g, b = colors.aci2rgb(aci)
        return (round(r / 255, 4), round(g / 255, 4), round(b / 255, 4))
    except Exception:
        return None


class DxfImporter(Importer):
    """AutoCAD DXF (2D). Read-only."""

    format_name = "DXF"
    extensions = (".dxf",)
    kind = ModelKind.DRAWING

    def load(
        self, path: Path, options: ImportOptions, progress: ProgressCallback = no_progress
    ) -> ModelDocument:
        import ezdxf
        from ezdxf import recover, units
        from ezdxf.disassemble import recursive_decompose, to_primitives

        progress(-1.0, Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name=path.name))
        try:
            doc, auditor = recover.readfile(str(path))
        except (IOError, ezdxf.DXFStructureError) as exc:
            raise ModelImportError(
                Text(
                    QT_TRANSLATE_NOOP(
                        "core",
                        "'{name}' could not be read as a DXF file. "
                        "The file may be damaged.\n\nDetails: {details}",
                    ),
                    name=path.name,
                    details=str(exc),
                )
            ) from exc

        insunits = int(doc.header.get("$INSUNITS", 0) or 0)
        scale = 1.0
        unit_name = ""
        if insunits:
            try:
                scale = units.conversion_factor(insunits, units.MM)
                unit_name = normalize_unit_name(units.unit_name(insunits))
            except Exception:
                scale, unit_name = 1.0, ""

        progress(0.3, Text(QT_TRANSLATE_NOOP("core", "Converting drawing")))
        edges_by_layer: dict[str, list] = defaultdict(list)
        skipped = 0
        msp = doc.modelspace()
        entities = list(recursive_decompose(msp))
        for entity in entities:
            layer = entity.dxf.get("layer", "0")
            kind = entity.dxftype()
            try:
                if kind == "CIRCLE":
                    edges_by_layer[layer].append(self._circle(entity, scale, None))
                    continue
                if kind == "ARC":
                    edges_by_layer[layer].append(
                        self._circle(entity, scale, (entity.dxf.start_angle, entity.dxf.end_angle))
                    )
                    continue
                if kind in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF", "IMAGE", "WIPEOUT"):
                    skipped += 1
                    continue
                for prim in to_primitives([entity]):
                    pts = [(v.x * scale, v.y * scale, v.z * scale) for v in prim.vertices()]
                    edge = self._polyline(pts)
                    if edge is not None:
                        edges_by_layer[layer].append(edge)
            except Exception as exc:  # one bad entity must not stop the import
                log.debug("Skipping DXF entity %s: %s", kind, exc)
                skipped += 1

        if not any(edges_by_layer.values()):
            raise ModelImportError(
                Text(QT_TRANSLATE_NOOP("core", "'{name}' contains no drawable 2D geometry."), name=path.name)
            )

        root = ModelNode(name=path.stem, kind=NodeKind.ASSEMBLY)
        for layer_name in sorted(edges_by_layer):
            edges = [e for e in edges_by_layer[layer_name] if e is not None]
            if not edges:
                continue
            root.add(
                ModelNode(
                    name=layer_name,
                    kind=NodeKind.LAYER,
                    shape=geometry.compound(edges),
                    color=_layer_color(doc, layer_name),
                    prototype=f"layer:{layer_name}",
                )
            )
        warnings = []
        if skipped:
            warnings.append(
                Text(
                    QT_TRANSLATE_NOOP("core", "{count} DXF elements (text, images, ...) are not shown."),
                    count=skipped,
                )
            )
        progress(1.0, Text(QT_TRANSLATE_NOOP("core", "Done")))
        return ModelDocument(
            path=path,
            format_name=self.format_name,
            kind=ModelKind.DRAWING,
            root=root,
            source_units=unit_name,
            unit_scale=scale,
            warnings=warnings,
        )

    @staticmethod
    def _circle(entity, scale: float, angles: Optional[tuple[float, float]]):
        c = entity.dxf.center
        r = entity.dxf.radius * scale
        if r <= 0:
            return None
        extrusion = entity.dxf.get("extrusion", (0, 0, 1))
        if tuple(round(v, 9) for v in extrusion) != (0, 0, 1):
            # Rotated (OCS) circles: fall back to points in world coordinates.
            from ezdxf.disassemble import to_primitives

            prims = list(to_primitives([entity]))
            pts = [(v.x * scale, v.y * scale, v.z * scale) for p in prims for v in p.vertices()]
            return DxfImporter._polyline(pts)
        circ = gp_Circ(gp_Ax2(gp_Pnt(c.x * scale, c.y * scale, c.z * scale), gp_Dir(0, 0, 1)), r)
        if angles is None:
            return BRepBuilderAPI_MakeEdge(circ).Edge()
        a0, a1 = (math.radians(a) for a in angles)
        if a1 <= a0:
            a1 += 2 * math.pi
        return BRepBuilderAPI_MakeEdge(circ, a0, a1).Edge()

    @staticmethod
    def _polyline(pts: list[tuple[float, float, float]]):
        clean: list[tuple[float, float, float]] = []
        for p in pts:
            if not clean or math.dist(p, clean[-1]) > 1e-7:
                clean.append(p)
        if len(clean) < 2:
            return None
        poly = BRepBuilderAPI_MakePolygon()
        for x, y, z in clean:
            poly.Add(gp_Pnt(x, y, z))
        if not poly.IsDone():
            return None
        return poly.Wire()
