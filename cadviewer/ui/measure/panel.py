"""The "Measurements" panel: measuring tools, unit selector and the list of results."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.measure import MeasureKind, format_measurement, write_measurements_csv
from cadviewer.core.units import DISPLAY_UNITS
from cadviewer.ui.i18n import current_language
from cadviewer.ui.measure.measurement_set import MeasurementSet
from cadviewer.ui.measure.tool import MIN_DISTANCE_TARGETS

UID_ROLE = Qt.ItemDataRole.UserRole


class MeasurementsPanel(QWidget):
    """Dock contents for measuring.

    Signals:
        unitsChanged: (unit, decimals) chosen in the panel.
        minDistanceTargetChanged: "part", "face" or "edge".
    """

    unitsChanged = Signal(str, int)
    minDistanceTargetChanged = Signal(str)

    def __init__(self, tool_actions: list[QAction], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.mset: Optional[MeasurementSet] = None
        self.model_name = ""
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        tools = QGridLayout()
        for i, action in enumerate(tool_actions):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setSizePolicy(
                button.sizePolicy().horizontalPolicy().Expanding, button.sizePolicy().verticalPolicy()
            )
            tools.addWidget(button, i // 2, i % 2)
        layout.addLayout(tools)

        options = QGridLayout()
        options.addWidget(QLabel(self.tr("Minimum distance between:")), 0, 0)
        self.target = QComboBox()
        names = {"part": self.tr("Parts"), "face": self.tr("Faces"), "edge": self.tr("Edges")}
        for key in MIN_DISTANCE_TARGETS:
            self.target.addItem(names[key], key)
        self.target.currentIndexChanged.connect(
            lambda i: self.minDistanceTargetChanged.emit(self.target.itemData(i))
        )
        options.addWidget(self.target, 0, 1, 1, 2)
        options.addWidget(QLabel(self.tr("Unit:")), 1, 0)
        self.unit = QComboBox()
        for u in DISPLAY_UNITS:
            self.unit.addItem(u, u)
        self.unit.setToolTip(self.tr("Unit for all lengths, areas and volumes"))
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 6)
        self.decimals.setPrefix(self.tr("Decimals: "))
        self.unit.currentIndexChanged.connect(self._emit_units)
        self.decimals.valueChanged.connect(self._emit_units)
        options.addWidget(self.unit, 1, 1)
        options.addWidget(self.decimals, 1, 2)
        layout.addLayout(options)

        self.table = QTreeWidget()
        self.table.setColumnCount(3)
        self.table.setHeaderLabels([self.tr("Name"), self.tr("Value"), self.tr("Details")])
        self.table.setRootIsDecorated(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.delete_button = QPushButton(self.tr("Delete"))
        self.delete_button.setToolTip(self.tr("Delete the selected measurements (Del)"))
        self.delete_button.clicked.connect(self.delete_selected)
        self.clear_button = QPushButton(self.tr("Delete All"))
        self.clear_button.clicked.connect(self.clear_all)
        self.export_button = QPushButton(self.tr("Export CSV…"))
        self.export_button.setToolTip(self.tr("Save the list as a CSV file for Excel or LibreOffice"))
        self.export_button.clicked.connect(self.export_csv)
        for b in (self.delete_button, self.clear_button, self.export_button):
            buttons.addWidget(b)
        layout.addLayout(buttons)

        self.delete_action = QAction(self.tr("Delete"), self)
        self.delete_action.setShortcut(QKeySequence.StandardKey.Delete)
        self.delete_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.delete_action.triggered.connect(self.delete_selected)
        self.table.addAction(self.delete_action)
        self.set_measurements(None)

    # ------------------------------------------------------------------ public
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

    def set_units(self, unit: str, decimals: int) -> None:
        """Show the current unit and decimals (without emitting unitsChanged)."""
        self._updating = True
        self.unit.setCurrentIndex(max(0, self.unit.findData(unit)))
        self.decimals.setValue(decimals)
        self._updating = False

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
        """Show the current measurements.

        Rows are updated in place whenever the list itself is unchanged (rename,
        show/hide, units). Deleting a row while Qt is still handling a click or an
        edit on it crashes the program on Windows, so rows are only recreated when
        measurements were added or deleted.
        """
        self._updating = True
        try:
            mset = self.mset
            items = mset.items if mset is not None else []
            rows = [self.table.topLevelItem(i) for i in range(self.table.topLevelItemCount())]
            if [r.data(0, UID_ROLE) for r in rows] != [m.uid for m in items]:
                selected = {i.data(0, UID_ROLE) for i in self.table.selectedItems()}
                self.table.clear()
                rows = []
                for m in items:
                    item = QTreeWidgetItem()
                    item.setData(0, UID_ROLE, m.uid)
                    item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsEditable
                        | Qt.ItemFlag.ItemIsUserCheckable
                    )
                    self.table.addTopLevelItem(item)
                    item.setSelected(m.uid in selected)
                    rows.append(item)
            kinds = self.kind_names()
            for item, m in zip(rows, items):
                self._fill_row(item, m, kinds)
            has = bool(items)
            for b in (self.delete_button, self.clear_button, self.export_button):
                b.setEnabled(has)
        finally:
            self._updating = False

    def _fill_row(self, item: QTreeWidgetItem, m, kinds: dict) -> None:
        """Write one measurement into its row (only what changed)."""
        value, details = format_measurement(m, self.mset.unit, self.mset.decimals)
        for col, text in enumerate((m.name, value, details)):
            if item.text(col) != text:
                item.setText(col, text)
        state = Qt.CheckState.Checked if m.visible else Qt.CheckState.Unchecked
        if item.checkState(0) != state:
            item.setCheckState(0, state)
        tip = kinds.get(m.kind, "")
        if m.approximate:
            tip += " – " + self.tr("approximate (fitted on mesh triangles)")
        if item.toolTip(0) != tip:
            for col in range(3):
                item.setToolTip(col, tip)

    # ------------------------------------------------------------------ editing
    def _emit_units(self, *args) -> None:
        if not self._updating:
            self.unitsChanged.emit(self.unit.currentData(), self.decimals.value())

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating or self.mset is None:
            return
        uid = item.data(0, UID_ROLE)
        if column == 0:
            # read everything first: renaming refreshes the list
            name = item.text(0).strip()
            visible = item.checkState(0) == Qt.CheckState.Checked
            m = self.mset.get(uid)
            if m is not None and name and name != m.name:
                self.mset.rename(uid, name)
            self.mset.set_visible(uid, visible)

    def _selected_uids(self) -> list[str]:
        return [i.data(0, UID_ROLE) for i in self.table.selectedItems()]

    def delete_selected(self) -> None:
        """Delete the selected rows."""
        if self.mset is None:
            return
        for uid in self._selected_uids():
            self.mset.remove(uid)

    def clear_all(self) -> None:
        """Delete every measurement of the tab (asks first)."""
        if self.mset is None or not self.mset.items:
            return
        answer = QMessageBox.question(
            self, self.tr("Delete All"), self.tr("Delete all measurements of this tab?")
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.mset.clear()

    def _context_menu(self, pos) -> None:
        item = self.table.itemAt(pos)
        if item is None or self.mset is None:
            return
        menu = QMenu(self)
        menu.addAction(self.tr("Rename"), lambda: self.table.editItem(item, 0))
        uids = self._selected_uids() or [item.data(0, UID_ROLE)]
        menu.addAction(self.tr("Show"), lambda: [self.mset.set_visible(u, True) for u in uids])
        menu.addAction(self.tr("Hide"), lambda: [self.mset.set_visible(u, False) for u in uids])
        menu.addSeparator()
        menu.addAction(self.delete_action)
        menu.exec(self.table.viewport().mapToGlobal(pos))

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
