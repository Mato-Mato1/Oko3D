"""The Measure panel: tool selection, options of the active tool and the results as cards."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QToolButton,
    QWidget,
)

from cadviewer.core.measure import MeasureKind, format_measurement, write_measurements_csv
from cadviewer.core.units import DISPLAY_UNITS
from cadviewer.ui.i18n import current_language
from cadviewer.ui.measure.measurement_set import MeasurementSet
from cadviewer.ui.measure.tool import MIN_DISTANCE_TARGETS
from cadviewer.ui.shell.widgets import (
    CardData,
    CardList,
    EmptyState,
    SegmentedTools,
    UnitChip,
    panel_layout,
    section_label,
)


class MeasurementsPanel(QWidget):
    """Panel contents for measuring.

    Signals:
        unitsChanged: (unit, decimals) chosen with the unit chip.
        menuAvailable: whether the "…" menu has anything to offer.
        minDistanceTargetChanged: "part", "face" or "edge".
    """

    unitsChanged = Signal(str, int)
    minDistanceTargetChanged = Signal(str)
    menuAvailable = Signal(bool)

    def __init__(self, tool_actions: dict[str, QAction], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.mset: Optional[MeasurementSet] = None
        self.model_name = ""
        self.tool_actions = tool_actions
        layout = panel_layout(self)

        self.tools = SegmentedTools(list(tool_actions.values()))
        layout.addWidget(self.tools)
        self.tool_hint = QLabel()
        self.tool_hint.setProperty("role", "secondary")
        self.tool_hint.setWordWrap(True)
        layout.addWidget(self.tool_hint)

        # options: only for the minimum distance tool
        self.target_row = QWidget()
        row = QHBoxLayout(self.target_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        label = QLabel(self.tr("Between"))
        label.setProperty("role", "secondary")
        row.addWidget(label)
        self.target_group = QButtonGroup(self)
        self.target_group.setExclusive(True)
        names = {"part": self.tr("Parts"), "face": self.tr("Faces"), "edge": self.tr("Edges")}
        self.target_buttons: dict[str, QToolButton] = {}
        for key in MIN_DISTANCE_TARGETS:
            b = QToolButton()
            b.setText(names[key])
            b.setCheckable(True)
            b.setProperty("kind", "text")
            b.clicked.connect(lambda checked=False, k=key: self._set_target(k))
            self.target_group.addButton(b)
            row.addWidget(b)
            self.target_buttons[key] = b
        row.addStretch(1)
        self.target_buttons["part"].setChecked(True)
        self._target = "part"
        layout.addWidget(self.target_row)

        self.results_label = section_label(self.tr("Results"))
        layout.addWidget(self.results_label)
        empty = EmptyState(
            "measure",
            self.tr("No measurements yet"),
            self.tr("Pick a tool above, then click the model. Results appear here."),
        )
        self.cards = CardList(empty, edit_tooltip=self.tr("Rename"))
        self.cards.renamed.connect(lambda uid, text: self.mset and self.mset.rename(uid, text))
        self.cards.visibilityToggled.connect(lambda uid, v: self.mset and self.mset.set_visible(uid, v))
        self.cards.deleteRequested.connect(self._delete)
        self.cards.contextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.cards, 1)

        # header: unit chip and the "…" menu
        self.unit_chip = UnitChip(DISPLAY_UNITS)
        self.unit_chip.changed.connect(self.unitsChanged)
        self.menu = QMenu(self)
        self.act_export = self.menu.addAction(self.tr("Export CSV…"), lambda: self.export_csv())
        self.act_show_all = self.menu.addAction(
            self.tr("Show All Labels"), lambda: self._set_all_visible(True)
        )
        self.act_hide_all = self.menu.addAction(
            self.tr("Hide All Labels"), lambda: self._set_all_visible(False)
        )
        self.menu.addSeparator()
        self.act_clear = self.menu.addAction(self.tr("Delete All…"), self.clear_all)

        for act in tool_actions.values():
            act.toggled.connect(lambda checked=False: self._update_tool_state())
        self.set_measurements(None)
        self._update_tool_state()

    # ------------------------------------------------------------------ public
    @property
    def target(self) -> "MeasurementsPanel":
        """Compatibility: ``target.currentData()`` returns the minimum distance target."""
        return self

    def currentData(self) -> str:  # noqa: N802 - mirrors QComboBox for callers
        """The chosen minimum distance target ("part", "face" or "edge")."""
        return self._target

    def header_widgets(self) -> list:
        """Widgets shown in the panel header."""
        return [self.unit_chip]

    def kind_names(self) -> dict[MeasureKind, str]:
        """Translated names of the measurement types."""
        return {
            MeasureKind.DISTANCE: self.tr("Distance"),
            MeasureKind.EDGE: self.tr("Edge length"),
            MeasureKind.DIAMETER: self.tr("Diameter"),
            MeasureKind.AREA: self.tr("Area"),
            MeasureKind.ANGLE: self.tr("Angle"),
            MeasureKind.MIN_DISTANCE: self.tr("Minimum distance"),
            MeasureKind.PART: self.tr("Part properties"),
        }

    def tool_hints(self) -> dict[str, str]:
        """What to do with each tool."""
        return {
            "distance": self.tr("Click two points. Snaps to corners, edge midpoints and circle centres."),
            "edge": self.tr("Click an edge for length or radius, or a face for area or diameter."),
            "angle": self.tr("Click two straight edges or two flat faces."),
            "min_distance": self.tr("Click two items to find the shortest distance between them."),
            "part": self.tr("Click a part for its volume, surface area and centre of mass."),
        }

    def set_units(self, unit: str, decimals: int) -> None:
        """Show the current unit and decimals (without emitting unitsChanged)."""
        self.unit_chip.set_value(unit, decimals)

    def set_measurements(self, mset: Optional[MeasurementSet], model_name: str = "") -> None:
        """Show the measurements of the current tab."""
        if self.mset is not None:
            try:
                self.mset.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
        self.mset = mset
        self.model_name = model_name
        if mset is not None:
            mset.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Show the current measurements (cards are updated in place)."""
        items = self.mset.items if self.mset is not None else []
        kinds = self.kind_names()
        cards = []
        for m in items:
            value, details = format_measurement(m, self.mset.unit, self.mset.decimals)
            tip = kinds.get(m.kind, "")
            if m.approximate:
                tip += " – " + self.tr("approximate (fitted on mesh triangles)")
            cards.append(CardData(m.uid, m.name, value, details, m.visible, tooltip=tip))
        self.cards.set_items(cards)
        self.results_label.setVisible(bool(items))
        self.menuAvailable.emit(bool(items))

    def card_values(self) -> list[str]:
        """The large value text of every card (used by tests and the command palette)."""
        return [c.value.text() for c in self.cards.cards]

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.cards.refresh_icons()

    # ------------------------------------------------------------------ internals
    def _update_tool_state(self) -> None:
        active = next((k for k, a in self.tool_actions.items() if a.isChecked()), None)
        hints = self.tool_hints()
        self.tool_hint.setText(hints.get(active, self.tr("Choose a measuring tool.")))
        self.target_row.setVisible(active == "min_distance")

    def _set_target(self, key: str) -> None:
        self._target = key
        self.target_buttons[key].setChecked(True)
        self.minDistanceTargetChanged.emit(key)

    def _set_all_visible(self, visible: bool) -> None:
        if self.mset is not None:
            for m in list(self.mset.items):
                self.mset.set_visible(m.uid, visible)

    def _delete(self, uids: list) -> None:
        if self.mset is not None:
            for uid in uids:
                self.mset.remove(uid)

    def delete_selected(self) -> None:
        """Delete the selected cards."""
        self._delete(self.cards.selected_uids())

    def clear_all(self) -> None:
        """Delete every measurement of the tab (asks first)."""
        if self.mset is None or not self.mset.items:
            return
        answer = QMessageBox.question(
            self, self.tr("Delete All"), self.tr("Delete all measurements of this tab?")
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.mset.clear()

    def _context_menu(self, uids: list, pos) -> None:
        if self.mset is None:
            return
        menu = QMenu(self)
        if len(uids) == 1:
            menu.addAction(self.tr("Rename"), lambda: self.cards.request_edit(uids[0]))
        menu.addAction(self.tr("Show"), lambda: [self.mset.set_visible(u, True) for u in uids])
        menu.addAction(self.tr("Hide"), lambda: [self.mset.set_visible(u, False) for u in uids])
        menu.addSeparator()
        menu.addAction(self.tr("Delete"), lambda: self._delete(uids))
        menu.exec(pos)

    # ------------------------------------------------------------------ export
    def export_csv(self, path: Optional[str] = None) -> Optional[Path]:
        """Save the list as CSV (asks for the file name unless ``path`` is given)."""
        if self.mset is None or not self.mset.items:
            return None
        if not path:
            default = f"{Path(self.model_name).stem or 'measurements'}_measurements.csv"
            path, _ = QFileDialog.getSaveFileName(
                self, self.tr("Export Measurements"), default, self.tr("CSV files (*.csv)")
            )
            if not path:
                return None
        # Excel in German/Slovenian (and most of Europe) expects ";" and a decimal comma
        european = current_language() in ("de", "sl")
        headers = [
            self.tr("Name"),
            self.tr("Type"),
            self.tr("Value"),
            self.tr("Unit"),
            self.tr("Details"),
            self.tr("Approximate"),
        ]
        try:
            write_measurements_csv(
                Path(path),
                self.mset.items,
                headers,
                self.kind_names(),
                self.tr("yes"),
                self.mset.unit,
                self.mset.decimals,
                delimiter=";" if european else ",",
                decimal_comma=european,
            )
        except OSError as exc:
            QMessageBox.warning(self, self.tr("Export Measurements"), str(exc))
            return None
        return Path(path)
