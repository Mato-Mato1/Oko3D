"""Properties panel: name, file, units, bounding box, volume, area, centre of mass, counts."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.i18n import QT_TRANSLATE_NOOP
from cadviewer.core.model import ModelKind
from cadviewer.core.properties import NodeProperties
from cadviewer.core.units import (
    DISPLAY_UNITS,
    format_area,
    format_number,
    format_volume,
    to_unit,
)
from cadviewer.ui.i18n import kind_name, tr_core, translate
from cadviewer.ui.scene import NodeRef, Scene

#: Above this many parts without cached results, properties are computed on request.
AUTO_COMPUTE_LIMIT = 150

UNIT_NAMES = {
    "mm": QT_TRANSLATE_NOOP("PropertiesPanel", "millimetres (mm)"),
    "cm": QT_TRANSLATE_NOOP("PropertiesPanel", "centimetres (cm)"),
    "m": QT_TRANSLATE_NOOP("PropertiesPanel", "metres (m)"),
    "in": QT_TRANSLATE_NOOP("PropertiesPanel", "inches (in)"),
}


class PropertiesPanel(QWidget):
    """Shows properties of the selected nodes (or of the whole model).

    Signals:
        meshUnitsChanged: (document index, unit) when the user changes the assumed
            units of a mesh file.
    """

    meshUnitsChanged = Signal(int, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.scene: Optional[Scene] = None
        self.refs: list[NodeRef] = []
        self.unit = "mm"
        self.decimals = 3
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.title)

        units_row = QHBoxLayout()
        self.units_label = QLabel(self.tr("File units:"))
        self.units_combo = QComboBox()
        for unit in DISPLAY_UNITS:
            self.units_combo.addItem(translate("PropertiesPanel", UNIT_NAMES[unit]), unit)
        self.units_combo.setToolTip(
            self.tr(
                "Mesh files do not store units. Millimetres are assumed; choose the unit "
                "the file was actually made in to get correct sizes."
            )
        )
        self.units_combo.activated.connect(self._on_units_chosen)
        units_row.addWidget(self.units_label)
        units_row.addWidget(self.units_combo, 1)
        layout.addLayout(units_row)

        self.table = QTreeWidget()
        self.table.setColumnCount(2)
        self.table.setHeaderLabels([self.tr("Property"), self.tr("Value")])
        self.table.setRootIsDecorated(False)
        self.table.setWordWrap(True)  # long values (sizes, points) wrap instead of being cut
        self.table.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionMode(QTreeWidget.SelectionMode.ContiguousSelection)
        layout.addWidget(self.table, 1)

        self.compute_button = QPushButton(self.tr("Calculate volume, area and centre of mass"))
        self.compute_button.clicked.connect(lambda: self._fill(force=True))
        layout.addWidget(self.compute_button)
        self.show_refs(None, [])

    # ------------------------------------------------------------------ public
    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and number of decimals."""
        self.unit, self.decimals = unit, decimals
        self._fill()

    def show_refs(self, scene: Optional[Scene], refs: list[NodeRef]) -> None:
        """Show the properties of ``refs`` (or of all models in the scene if empty)."""
        self.scene = scene
        self.refs = list(refs)
        self._fill()

    def refresh(self) -> None:
        """Recompute (e.g. after the geometry changed)."""
        self._fill()

    # ------------------------------------------------------------------ filling
    def _targets(self) -> list[NodeRef]:
        if self.scene is None:
            return []
        return self.refs or self.scene.root_refs()

    def _fill(self, force: bool = False) -> None:
        self.table.clear()
        scene = self.scene
        targets = self._targets()
        self.units_label.setVisible(False)
        self.units_combo.setVisible(False)
        self.compute_button.setVisible(False)
        if scene is None or not targets:
            self.title.setText(self.tr("<i>No model open</i>"))
            return

        if len(targets) == 1:
            ref = targets[0]
            node = scene.node(ref)
            doc = scene.document(ref)
            self.title.setText(f"<b>{node.name}</b>")
            self._row(self.tr("Name"), node.name)
            self._row(self.tr("Type"), kind_name(node.kind))
        else:
            self.title.setText(self.tr("<b>%n items selected</b>", "", len(targets)))

        docs = sorted({r.doc for r in targets})
        for d in docs:
            doc = scene.documents[d]
            self._row(self.tr("Source file"), doc.name, str(doc.path))
            self._row(self.tr("Format"), doc.format_name)
            self._row(self.tr("File units"), self._units_text(doc))
        if len(docs) == 1 and scene.documents[docs[0]].kind == ModelKind.MESH:
            doc = scene.documents[docs[0]]
            self.units_label.setVisible(True)
            self.units_combo.setVisible(True)
            unit = doc.source_units if doc.source_units in DISPLAY_UNITS else "mm"
            self.units_combo.setCurrentIndex(DISPLAY_UNITS.index(unit))
            self.units_combo.setProperty("doc_index", docs[0])

        pending = sum(scene.uncached_part_count(r) for r in targets)
        if pending > AUTO_COMPUTE_LIMIT and not force:
            self._row(self.tr("Parts"), str(len(scene.leaves(targets))))
            self.compute_button.setVisible(True)
            self.compute_button.setText(self.tr("Calculate properties of %n parts", "", pending))
            return

        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            from cadviewer.core.properties import combine

            props = (
                combine(scene.properties(r) for r in targets)
                if len(targets) > 1
                else scene.properties(targets[0])
            )
        finally:
            QGuiApplication.restoreOverrideCursor()
        self._add_properties(props, scene.document(targets[0]).kind)

    def _units_text(self, doc) -> str:
        if doc.kind == ModelKind.MESH:
            if doc.source_units in ("", "mm") and doc.unit_scale == 1.0:
                return self.tr("mm (assumed – mesh files have no units)")
            return self.tr("%1 (chosen by you)").replace("%1", doc.source_units)
        return doc.source_units or self.tr("not stated (mm assumed)")

    def _add_properties(self, p: NodeProperties, kind: ModelKind) -> None:
        u, d = self.unit, self.decimals
        if p.parts > 1:
            self._row(self.tr("Parts"), str(p.parts))
        if p.size is not None:
            dx, dy, dz = p.size
            self._row(
                self.tr("Size (X × Y × Z)"),
                " × ".join(format_number(to_unit(v, u), d) for v in (dx, dy, dz)) + f" {u}",
            )
            lo, hi = p.bbox
            self._row(self.tr("Bounding box min"), self._point(lo))
            self._row(self.tr("Bounding box max"), self._point(hi))
        if kind != ModelKind.DRAWING:
            self._row(
                self.tr("Volume"),
                format_volume(p.volume, u, d) if p.volume is not None else self.tr("not available"),
            )
            self._row(self.tr("Surface area"), format_area(p.area, u, d))
            if p.center_of_mass is not None:
                self._row(self.tr("Centre of mass"), self._point(p.center_of_mass))
        if p.triangles:
            self._row(self.tr("Triangles"), f"{p.triangles:,}")
        if p.solids or p.faces:
            self._row(self.tr("Bodies (solids)"), str(p.solids))
            self._row(self.tr("Faces"), f"{p.faces:,}")
        if p.edges:
            self._row(self.tr("Edges"), f"{p.edges:,}")
        if p.watertight is not None:
            self._row(self.tr("Closed mesh"), self.tr("yes") if p.watertight else self.tr("no"))
        for note in p.notes:
            self._row(self.tr("Note"), tr_core(note))

    def _point(self, pnt) -> str:
        u, d = self.unit, self.decimals
        return ", ".join(format_number(to_unit(v, u), d) for v in pnt) + f" {u}"

    def _row(self, name: str, value: str, tooltip: str = "") -> None:
        item = QTreeWidgetItem([name, value])
        item.setToolTip(1, tooltip or value)
        self.table.addTopLevelItem(item)

    def _on_units_chosen(self, index: int) -> None:
        doc_index = self.units_combo.property("doc_index")
        if doc_index is not None:
            self.meshUnitsChanged.emit(int(doc_index), DISPLAY_UNITS[index])
