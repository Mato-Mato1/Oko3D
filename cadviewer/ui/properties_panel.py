"""The inspector: properties of the selected parts as a clean key/value list.

Groups (General, Size, Mass properties, Topology) can be collapsed; clicking a value
copies it to the clipboard.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.i18n import QT_TRANSLATE_NOOP
from cadviewer.core.model import ModelKind
from cadviewer.core.properties import NodeProperties
from cadviewer.core.units import DISPLAY_UNITS, format_area, format_number, format_volume, to_unit
from cadviewer.ui.i18n import kind_name, tr_core, translate
from cadviewer.ui.scene import NodeRef, Scene
from cadviewer.ui.theme import METRICS, icon

#: Above this many parts without cached results, properties are computed on request.
AUTO_COMPUTE_LIMIT = 150

UNIT_NAMES = {
    "mm": QT_TRANSLATE_NOOP("PropertiesPanel", "millimetres (mm)"),
    "cm": QT_TRANSLATE_NOOP("PropertiesPanel", "centimetres (cm)"),
    "m": QT_TRANSLATE_NOOP("PropertiesPanel", "metres (m)"),
    "in": QT_TRANSLATE_NOOP("PropertiesPanel", "inches (in)"),
}


class ValueLabel(QLabel):
    """A property value: wraps long text, copies itself when clicked."""

    clicked = Signal(str)

    def __init__(self, text: str, tooltip: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip((tooltip + "\n" if tooltip and tooltip != text else "") + self.tr("Click to copy"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton:
            QGuiApplication.clipboard().setText(self.text())
            self.clicked.emit(self.text())
        super().mouseReleaseEvent(event)


class PropertyGroup(QWidget):
    """A collapsible group of key/value rows."""

    collapsed_groups: set[str] = set()  # remembered while the program runs

    def __init__(self, key: str, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.header = QToolButton()
        self.header.setProperty("kind", "group")
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setText(title.upper())
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.setMinimumHeight(28)
        self.header.clicked.connect(self.toggle)
        layout.addWidget(self.header)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(8, 0, 4, 4)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        layout.addWidget(self.body)
        self.rows = 0
        self._apply()

    def toggle(self) -> None:
        """Collapse or expand the group."""
        if self.key in self.collapsed_groups:
            self.collapsed_groups.discard(self.key)
        else:
            self.collapsed_groups.add(self.key)
        self._apply()

    def _apply(self) -> None:
        collapsed = self.key in self.collapsed_groups
        self.body.setVisible(not collapsed)
        self.header.setIcon(icon("chevron-right" if collapsed else "chevron-down"))

    def add_row(self, name: str, value, tooltip: str = "") -> Optional[ValueLabel]:
        """Add a row; ``value`` is text (copyable) or a widget."""
        key = QLabel(name)
        key.setProperty("role", "secondary")
        key.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.grid.addWidget(key, self.rows, 0)
        label = None
        if isinstance(value, QWidget):
            self.grid.addWidget(value, self.rows, 1, Qt.AlignmentFlag.AlignRight)
        else:
            label = ValueLabel(str(value), tooltip)
            self.grid.addWidget(label, self.rows, 1)
        self.rows += 1
        return label


class PropertiesPanel(QWidget):
    """Inspector: header with the selected item's name and a "…" menu, then property groups.

    Signals:
        meshUnitsChanged(int, str): (document index, unit) when the user changes the
            assumed units of a mesh file.
        valueCopied(str): a value was copied to the clipboard.
    """

    meshUnitsChanged = Signal(int, str)
    valueCopied = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.scene: Optional[Scene] = None
        self.refs: list[NodeRef] = []
        self.unit = "mm"
        self.decimals = 3
        self._force = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(METRICS.panel_padding, 12, 8, 8)
        hl.setSpacing(4)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title = QLabel()
        self.title.setProperty("role", "title")
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.subtitle = QLabel()
        self.subtitle.setProperty("role", "caption")
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        hl.addLayout(names, 1)
        self.more_button = QToolButton()
        self.more_button.setIcon(icon("more"))
        self.more_button.setToolTip(self.tr("More actions"))
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.hide()
        hl.addWidget(self.more_button, 0, Qt.AlignmentFlag.AlignTop)
        outer.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(METRICS.panel_padding - 8, 0, METRICS.panel_padding - 4, 16)
        self.body_layout.setSpacing(METRICS.space_s)
        scroll.setWidget(self.body)
        outer.addWidget(scroll, 1)
        self.groups: dict[str, PropertyGroup] = {}
        self.units_menu_button: Optional[QToolButton] = None
        self.compute_button: Optional[QPushButton] = None
        self.show_refs(None, [])

    # ------------------------------------------------------------------ public
    def set_menu(self, menu: Optional[QMenu]) -> None:
        """The "…" menu with actions for the selection."""
        self.more_button.setMenu(menu)
        self.more_button.setVisible(menu is not None)

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and number of decimals."""
        self.unit, self.decimals = unit, decimals
        self._fill()

    def show_refs(self, scene: Optional[Scene], refs: list[NodeRef]) -> None:
        """Show the properties of ``refs`` (or of all models in the scene if empty)."""
        self.scene = scene
        self.refs = list(refs)
        self._force = False
        self._fill()

    def refresh(self) -> None:
        """Recompute (e.g. after the geometry changed)."""
        self._fill()

    def compute(self) -> None:
        """Calculate mass properties even for a large selection."""
        self._force = True
        self._fill()

    def rows(self) -> dict[str, str]:
        """All shown rows as {name: value text} (used by tests and the command palette)."""
        result: dict[str, str] = {}
        for group in self.groups.values():
            for r in range(group.grid.rowCount()):
                key = group.grid.itemAtPosition(r, 0)
                value = group.grid.itemAtPosition(r, 1)
                if key is None or value is None:
                    continue
                widget = value.widget()
                text = widget.text() if isinstance(widget, (QLabel, QToolButton, QPushButton)) else ""
                result[key.widget().text()] = text
        return result

    # ------------------------------------------------------------------ filling
    def _targets(self) -> list[NodeRef]:
        if self.scene is None:
            return []
        return self.refs or self.scene.root_refs()

    def _clear(self) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.groups = {}
        self.units_menu_button = None
        self.compute_button = None

    def _group(self, key: str, title: str) -> PropertyGroup:
        if key not in self.groups:
            group = PropertyGroup(key, title)
            self.groups[key] = group
            self.body_layout.addWidget(group)
        return self.groups[key]

    def _row(self, group: str, name: str, value, tooltip: str = "") -> None:
        titles = {
            "general": self.tr("General"),
            "size": self.tr("Size"),
            "mass": self.tr("Mass properties"),
            "topology": self.tr("Topology"),
        }
        label = self._group(group, titles[group]).add_row(name, value, tooltip)
        if label is not None:
            label.clicked.connect(self.valueCopied)

    def _fill(self) -> None:
        self._clear()
        scene = self.scene
        targets = self._targets()
        if scene is None or not targets:
            self.title.setText(self.tr("Nothing selected"))
            self.subtitle.setText("")
            self.body_layout.addStretch(1)
            return

        docs = sorted({r.doc for r in targets})
        if len(targets) == 1:
            ref = targets[0]
            node = scene.node(ref)
            self.title.setText(node.name)
            self.subtitle.setText(f"{kind_name(node.kind)} · {scene.document(ref).name}")
        else:
            self.title.setText(self.tr("%n items selected", "", len(targets)))
            self.subtitle.setText(" · ".join(scene.documents[d].name for d in docs))
        self.title.setToolTip(self.title.text())

        for d in docs:
            doc = scene.documents[d]
            self._row("general", self.tr("Source file"), doc.name, str(doc.path))
            self._row("general", self.tr("Format"), doc.format_name)
            if len(docs) == 1 and doc.kind == ModelKind.MESH:
                self._row("general", self.tr("File units"), self._units_chip(d, doc))
            else:
                self._row("general", self.tr("File units"), self._units_text(doc))

        pending = sum(scene.uncached_part_count(r) for r in targets)
        if pending > AUTO_COMPUTE_LIMIT and not self._force:
            self._row("general", self.tr("Parts"), str(len(scene.leaves(targets))))
            button = QPushButton(self.tr("Calculate for %n parts", "", pending))
            button.setProperty("flat", True)
            button.setToolTip(self.tr("Volume, surface area, centre of mass and size"))
            button.clicked.connect(self.compute)
            self.compute_button = button
            self._group("mass", self.tr("Mass properties")).add_row(self.tr("Not calculated yet"), button)
            self.body_layout.addStretch(1)
            return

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
        self.body_layout.addStretch(1)

    def _units_chip(self, doc_index: int, doc) -> QToolButton:
        unit = doc.source_units if doc.source_units in DISPLAY_UNITS else "mm"
        chip = QToolButton()
        chip.setProperty("kind", "chip")
        chip.setText(f"{unit} ▾")
        chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        chip.setToolTip(
            self.tr(
                "Mesh files do not store units. Millimetres are assumed; choose the unit "
                "the file was actually made in to get correct sizes."
            )
        )
        menu = QMenu(chip)
        for u in DISPLAY_UNITS:
            act = menu.addAction(translate("PropertiesPanel", UNIT_NAMES[u]))
            act.setCheckable(True)
            act.setChecked(u == unit)
            act.triggered.connect(lambda checked=False, x=u: self.meshUnitsChanged.emit(doc_index, x))
        chip.setMenu(menu)
        self.units_menu_button = chip
        return chip

    def _units_text(self, doc) -> str:
        if doc.kind == ModelKind.MESH:
            if doc.source_units in ("", "mm") and doc.unit_scale == 1.0:
                return self.tr("mm (assumed – mesh files have no units)")
            return self.tr("%1 (chosen by you)").replace("%1", doc.source_units)
        return doc.source_units or self.tr("not stated (mm assumed)")

    def _add_properties(self, p: NodeProperties, kind: ModelKind) -> None:
        u, d = self.unit, self.decimals
        if p.parts > 1:
            self._row("general", self.tr("Parts"), str(p.parts))
        if p.size is not None:
            for axis, value in zip("XYZ", p.size):
                self._row("size", axis, f"{format_number(to_unit(value, u), d)} {u}")
            lo, hi = p.bbox
            self._row("size", self.tr("Min"), self._point(lo))
            self._row("size", self.tr("Max"), self._point(hi))
        if kind != ModelKind.DRAWING:
            self._row(
                "mass",
                self.tr("Volume"),
                format_volume(p.volume, u, d) if p.volume is not None else self.tr("not available"),
            )
            self._row("mass", self.tr("Surface area"), format_area(p.area, u, d))
            if p.center_of_mass is not None:
                self._row("mass", self.tr("Centre of mass"), self._point(p.center_of_mass))
        if p.solids or p.faces:
            self._row("topology", self.tr("Bodies (solids)"), str(p.solids))
            self._row("topology", self.tr("Faces"), f"{p.faces:,}")
        if p.edges:
            self._row("topology", self.tr("Edges"), f"{p.edges:,}")
        if p.triangles:
            self._row("topology", self.tr("Triangles"), f"{p.triangles:,}")
        if p.watertight is not None:
            self._row("topology", self.tr("Closed mesh"), self.tr("yes") if p.watertight else self.tr("no"))
        for note in p.notes:
            self._row("general", self.tr("Note"), tr_core(note))

    def _point(self, pnt) -> str:
        u, d = self.unit, self.decimals
        return ", ".join(format_number(to_unit(v, u), d) for v in pnt) + f" {u}"
