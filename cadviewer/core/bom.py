"""Bill of materials: parts, quantities, volumes, materials and weights.

Parts are grouped by their *prototype* (the part definition in the file): several
instances of the same part become one row with a quantity. Weights are calculated
from the volume and the density of the material chosen for the part.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from cadviewer.core.i18n import QT_TRANSLATE_NOOP
from cadviewer.core.model import ModelDocument, ModelNode, NodeKind
from cadviewer.core.properties import node_properties
from cadviewer.core.units import format_number, to_unit

#: Built-in materials: key -> (name, density in g/cm³).
MATERIALS: dict[str, tuple[str, float]] = {
    "steel": (QT_TRANSLATE_NOOP("core", "Steel"), 7.85),
    "stainless": (QT_TRANSLATE_NOOP("core", "Stainless steel"), 7.95),
    "aluminium": (QT_TRANSLATE_NOOP("core", "Aluminium"), 2.70),
    "brass": (QT_TRANSLATE_NOOP("core", "Brass"), 8.50),
    "copper": (QT_TRANSLATE_NOOP("core", "Copper"), 8.96),
    "abs": (QT_TRANSLATE_NOOP("core", "ABS"), 1.04),
    "pla": (QT_TRANSLATE_NOOP("core", "PLA"), 1.24),
}
#: Key of the user-defined material (density entered by the user).
CUSTOM = "custom"
CUSTOM_NAME = QT_TRANSLATE_NOOP("core", "User-defined")
#: No material chosen: no weight is calculated.
NONE = ""


@dataclass
class Material:
    """The material of a part.

    Attributes:
        key: A key of :data:`MATERIALS`, :data:`CUSTOM`, or "" for none.
        density: g/cm³ (used for :data:`CUSTOM`; built-in materials use their own).
    """

    key: str = NONE
    density: float = 0.0

    @property
    def effective_density(self) -> Optional[float]:
        """Density in g/cm³, or None if no material is set."""
        if self.key in MATERIALS:
            return MATERIALS[self.key][1]
        if self.key == CUSTOM and self.density > 0:
            return self.density
        return None

    @property
    def name(self) -> str:
        """English name ("" for none); translate with the core context."""
        if self.key in MATERIALS:
            return MATERIALS[self.key][0]
        if self.key == CUSTOM:
            return CUSTOM_NAME
        return ""

    def to_dict(self) -> dict:
        """JSON form (sidecar file)."""
        return {"key": self.key, "density": self.density}

    @classmethod
    def from_dict(cls, data: dict) -> "Material":
        """Inverse of :meth:`to_dict`."""
        return cls(str(data.get("key", "")), float(data.get("density", 0.0)))


def part_id(doc_index: int, node: ModelNode) -> str:
    """Identifies a part definition in a tab: "doc:prototype" (or "doc:uid" without prototype)."""
    return f"{doc_index}:{node.prototype or node.uid}"


@dataclass
class BomRow:
    """One line of the bill of materials.

    Attributes:
        position: "1", "2" … (flat) or "1", "1.1", "1.2" … (structured).
        name: Part or assembly name.
        quantity: Number of pieces (within the parent for structured lists).
        is_assembly: True for sub-assembly rows (structured list).
        level: Depth in the structure (0 = top level).
        part: :func:`part_id` of the part (material assignment).
        volume: Volume of one piece in mm³ (None if unknown, e.g. open mesh).
        size: Bounding box size of one piece (dx, dy, dz) in mm.
        material: The material (assemblies: none).
        weight: Weight of one piece in grams (None if no material or volume).
        refs: (document index, node uid) of all instances (to select them in the view).
    """

    position: str
    name: str
    quantity: int
    is_assembly: bool = False
    level: int = 0
    part: str = ""
    volume: Optional[float] = None
    size: Optional[tuple[float, float, float]] = None
    material: Material = field(default_factory=Material)
    weight: Optional[float] = None
    refs: list[tuple[int, str]] = field(default_factory=list)

    @property
    def total_weight(self) -> Optional[float]:
        """Weight of all pieces in grams."""
        return None if self.weight is None else self.weight * self.quantity


def _weight(volume: Optional[float], material: Material) -> Optional[float]:
    density = material.effective_density
    if volume is None or density is None:
        return None
    return volume / 1000.0 * density  # mm³ -> cm³, times g/cm³


class _PartInfo:
    """Volume and size of a part definition, computed once."""

    def __init__(self, cache: Optional[dict] = None) -> None:
        cache = cache if cache is not None else {}
        self._cache: dict[str, tuple[Optional[float], Optional[tuple]]] = cache.setdefault("parts", {})
        self._prop_cache: dict = cache.setdefault("props", {})

    def get(self, doc: ModelDocument, doc_index: int, node: ModelNode):
        key = part_id(doc_index, node)
        if key not in self._cache:
            props = node_properties(node, doc, self._prop_cache)
            self._cache[key] = (props.volume, props.size)
        return self._cache[key]


def build_bom(
    documents: Sequence[ModelDocument],
    materials: Optional[dict[str, Material]] = None,
    structured: bool = False,
    cache: Optional[dict] = None,
) -> list[BomRow]:
    """Create the bill of materials of the documents in a tab.

    Args:
        documents: The models.
        materials: Material per :func:`part_id` (parts without an entry have none).
        structured: False: one row per part definition with its total quantity.
            True: assemblies with their parts indented, quantities per assembly.
        cache: A dict kept by the caller to reuse computed volumes between calls
            (clear it when the geometry changes).
    """
    materials = materials or {}
    info = _PartInfo(cache)
    rows: list[BomRow] = []

    def part_row(doc: ModelDocument, i: int, nodes: list[ModelNode], position: str, level: int) -> BomRow:
        node = nodes[0]
        pid = part_id(i, node)
        volume, size = info.get(doc, i, node)
        material = materials.get(pid, Material())
        return BomRow(
            position=position,
            name=_base_name(node),
            quantity=len(nodes),
            level=level,
            part=pid,
            volume=volume,
            size=size,
            material=material,
            weight=_weight(volume, material),
            refs=[(i, n.uid) for n in nodes],
        )

    if not structured:
        groups: dict[str, tuple[ModelDocument, int, list[ModelNode]]] = {}
        for i, doc in enumerate(documents):
            for node in doc.root.leaves():
                groups.setdefault(part_id(i, node), (doc, i, []))[2].append(node)
        for n, (doc, i, nodes) in enumerate(groups.values(), start=1):
            rows.append(part_row(doc, i, nodes, str(n), 0))
        return rows

    def visit(doc: ModelDocument, i: int, parent: ModelNode, prefix: str, level: int) -> Optional[float]:
        """Add rows for the children of ``parent``; return the weight of one ``parent``."""
        groups: dict[str, list[ModelNode]] = {}
        for child in parent.children:
            if child.kind == NodeKind.BODY and parent.shape is not None:
                continue  # bodies belong to their part
            groups.setdefault(part_id(i, child), []).append(child)
        total: Optional[float] = 0.0
        for n, nodes in enumerate(groups.values(), start=1):
            position = f"{prefix}{n}"
            node = nodes[0]
            if node.shape is not None:
                row = part_row(doc, i, nodes, position, level)
                rows.append(row)
                weight = row.weight
            else:
                row = BomRow(
                    position=position,
                    name=_base_name(node),
                    quantity=len(nodes),
                    is_assembly=True,
                    level=level,
                    part=part_id(i, node),
                    refs=[(i, x.uid) for x in nodes],
                )
                rows.append(row)
                weight = visit(doc, i, node, position + ".", level + 1)
                row.weight = weight
            if total is not None:
                total = None if weight is None else total + weight * len(nodes)
        return total

    for i, doc in enumerate(documents):
        root = doc.root
        if root.shape is not None:  # a single part (or a mesh file)
            rows.append(part_row(doc, i, [root], str(len(rows) + 1), 0))
        else:
            start = len([r for r in rows if r.level == 0])
            before = len(rows)
            visit(
                doc, i, root, "" if len(documents) == 1 else f"{start + 1}.", 0 if len(documents) == 1 else 1
            )
            if len(documents) > 1:  # one top row per model
                top = BomRow(
                    position=str(start + 1),
                    name=_base_name(root),
                    quantity=1,
                    is_assembly=True,
                    level=0,
                    part=part_id(i, root),
                    refs=[(i, root.uid)],
                )
                rows.insert(before, top)
    return rows


def _base_name(node: ModelNode) -> str:
    """Part name without the instance suffix (":1", ":2" added by the STEP reader)."""
    name = node.name
    head, sep, tail = name.rpartition(":")
    if sep and tail.isdigit() and head:
        return head
    return name


@dataclass
class BomTotals:
    """Sums over the parts of a bill of materials."""

    parts: int = 0  # number of pieces
    weight: Optional[float] = None  # g, None if any part has no weight
    unique: int = 0  # part definitions


def totals(rows: Iterable[BomRow]) -> BomTotals:
    """Total number of pieces and total weight (parts only, structure aware)."""
    rows = list(rows)
    result = BomTotals(weight=0.0)
    multipliers: dict[int, int] = {}
    seen: set[str] = set()
    for row in rows:
        mult = row.quantity * multipliers.get(row.level - 1, 1) if row.level > 0 else row.quantity
        if row.is_assembly:
            multipliers[row.level] = mult
            continue
        result.parts += mult
        if row.part not in seen:
            seen.add(row.part)
            result.unique += 1
        if result.weight is not None:
            result.weight = None if row.weight is None else result.weight + row.weight * mult
    return result


# ---------------------------------------------------------------------- export
BOM_COLUMNS = (
    QT_TRANSLATE_NOOP("core", "Pos."),
    QT_TRANSLATE_NOOP("core", "Part name"),
    QT_TRANSLATE_NOOP("core", "Qty"),
    QT_TRANSLATE_NOOP("core", "Volume ({unit}³)"),
    QT_TRANSLATE_NOOP("core", "Size X × Y × Z ({unit})"),
    QT_TRANSLATE_NOOP("core", "Material"),
    QT_TRANSLATE_NOOP("core", "Density (g/cm³)"),
    QT_TRANSLATE_NOOP("core", "Weight each (kg)"),
    QT_TRANSLATE_NOOP("core", "Weight total (kg)"),
)


def bom_table(
    rows: Sequence[BomRow],
    unit: str = "mm",
    decimals: int = 3,
    material_names: Optional[dict[str, str]] = None,
) -> list[list]:
    """Rows as plain values (numbers stay numbers) for CSV/Excel export.

    ``material_names`` maps the English material names to the shown (translated) ones.
    """
    names = material_names or {}
    k = to_unit(1.0, unit)
    table = []
    for r in rows:
        size = r.size
        indent = "    " * r.level
        density = r.material.effective_density
        table.append(
            [
                r.position,
                indent + r.name,
                r.quantity,
                None if r.volume is None else round(r.volume * k**3, decimals),
                "" if size is None else " × ".join(format_number(s * k, decimals) for s in size),
                names.get(r.material.name, r.material.name),
                density if (density is not None and not r.is_assembly) else None,
                None if r.weight is None else round(r.weight / 1000.0, 6),
                None if r.total_weight is None else round(r.total_weight / 1000.0, 6),
            ]
        )
    return table


def write_bom_csv(
    path: Path,
    headers: Sequence[str],
    table: Sequence[Sequence],
    delimiter: str = ";",
    decimal_comma: bool = False,
) -> None:
    """Write a BOM table as CSV (UTF-8 with BOM so Excel shows ×, ³ correctly)."""

    def cell(v):
        if v is None:
            return ""
        if isinstance(v, float):
            text = repr(round(v, 9)).rstrip("0").rstrip(".") if v != int(v) else str(int(v))
            return text.replace(".", ",") if decimal_comma else text
        return v

    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(list(headers))
        for row in table:
            writer.writerow([cell(v) for v in row])


def write_bom_xlsx(
    path: Path,
    headers: Sequence[str],
    table: Sequence[Sequence],
    title: str = "",
    total_label: str = "",
    total_weight_kg: Optional[float] = None,
    sheet_name: str = "BOM",
) -> None:
    """Write a BOM table as an Excel workbook (bold header, number formats, total row)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from cadviewer.app_info import APP_NAME, APP_VERSION

    wb = Workbook()
    wb.properties.creator = f"{APP_NAME} {APP_VERSION}"
    ws = wb.active
    ws.title = sheet_name[:31] or "BOM"
    row0 = 1
    if title:
        ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=13)
        row0 = 3
    fill = PatternFill("solid", fgColor="DDE6F0")
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=row0, column=c, value=h)
        cell.font = Font(bold=True)
        cell.fill = fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for r, values in enumerate(table, start=row0 + 1):
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            if isinstance(v, float):
                cell.number_format = "0.000###"
    if total_label:
        r = row0 + len(table) + 1
        ws.cell(row=r, column=2, value=total_label).font = Font(bold=True)
        if total_weight_kg is not None:
            cell = ws.cell(row=r, column=len(headers), value=round(total_weight_kg, 6))
            cell.font = Font(bold=True)
            cell.number_format = "0.000###"
    widths = [6, 34, 6, 14, 26, 18, 12, 14, 14]
    for c in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(c)].width = widths[c - 1] if c <= len(widths) else 14
    ws.freeze_panes = ws.cell(row=row0 + 1, column=1)
    wb.save(str(path))
