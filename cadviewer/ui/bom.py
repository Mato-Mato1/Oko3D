"""Bill of materials window: parts, quantities, materials and weights of the current tab."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.bom import (
    BOM_COLUMNS,
    CUSTOM,
    CUSTOM_NAME,
    MATERIALS,
    NONE,
    BomRow,
    Material,
    bom_table,
    build_bom,
    totals,
    write_bom_csv,
    write_bom_xlsx,
)
from cadviewer.core.units import format_number, to_unit
from cadviewer.ui.i18n import current_language, translate
from cadviewer.ui.scene import NodeRef
from cadviewer.ui.shell.widgets import CardData, CardList, EmptyState, panel_layout

log = logging.getLogger(__name__)

COL_POS, COL_NAME, COL_QTY, COL_VOLUME, COL_SIZE, COL_MATERIAL, COL_DENSITY, COL_WEIGHT, COL_TOTAL = range(9)


def material_display_name(material: Material) -> str:
    """Translated material name ("" for none); user-defined shows its density."""
    if material.key == CUSTOM:
        return f"{translate('core', CUSTOM_NAME)} ({format_number(material.density, 3)} g/cm³)"
    return translate("core", material.name) if material.name else ""


class BomExportMixin:
    """Export and material helpers shared by the BOM panel and the full BOM table.

    The class using it provides ``rows``, ``tab``, ``unit``, ``decimals`` and ``tr``.
    """

    def bom_title(self) -> str:
        """Title for messages."""
        return self.tr("Bill of Materials")

    def headers(self) -> list[str]:
        """Translated column titles in the current unit."""
        return [translate("core", h).format(unit=self.unit) for h in BOM_COLUMNS]

    def _ask_density(self, start: float) -> Optional[float]:
        value, ok = QInputDialog.getDouble(
            self,
            self.tr("User-defined Material"),
            self.tr("Density in g/cm³:"),
            start if start > 0 else 1.0,
            0.001,
            100.0,
            3,
        )
        return value if ok else None

    # ------------------------------------------------------------------ export
    def _default_name(self, ext: str) -> str:
        name = Path(self.tab.documents[0].path).stem if self.tab and self.tab.documents else "model"
        return f"{name}_BOM{ext}"

    def _material_names(self) -> dict[str, str]:
        names = {name: translate("core", name) for name, _ in MATERIALS.values()}
        names[CUSTOM_NAME] = translate("core", CUSTOM_NAME)
        return names

    def export_csv(self, path: Optional[str] = None) -> Optional[Path]:
        """Save the table as CSV (asks for the file name unless ``path`` is given)."""
        if not self.rows:
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                self.tr("Export Bill of Materials"),
                self._default_name(".csv"),
                self.tr("CSV files (*.csv)"),
            )
            if not path:
                return None
        european = current_language() in ("de", "sl")
        table = bom_table(self.rows, self.unit, self.decimals, self._material_names())
        try:
            write_bom_csv(Path(path), self.headers(), table, ";" if european else ",", european)
        except OSError as exc:
            QMessageBox.warning(
                self, self.bom_title(), self.tr("Could not save the file:\n%1").replace("%1", str(exc))
            )
            return None
        return Path(path)

    def export_xlsx(self, path: Optional[str] = None) -> Optional[Path]:
        """Save the table as an Excel workbook (asks for the file name unless given)."""
        if not self.rows:
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                self.tr("Export Bill of Materials"),
                self._default_name(".xlsx"),
                self.tr("Excel files (*.xlsx)"),
            )
            if not path:
                return None
        t = totals(self.rows)
        table = bom_table(self.rows, self.unit, self.decimals, self._material_names())
        title = ", ".join(d.path.name for d in self.tab.documents)
        try:
            write_bom_xlsx(
                Path(path),
                self.headers(),
                table,
                title=f"{self.tr('Bill of Materials')}: {title}",
                total_label=self.tr("Total"),
                total_weight_kg=None if t.weight is None else t.weight / 1000.0,
                sheet_name=self.tr("BOM"),
            )
        except OSError as exc:
            QMessageBox.warning(
                self, self.bom_title(), self.tr("Could not save the file:\n%1").replace("%1", str(exc))
            )
            return None
        return Path(path)


class BomDialog(BomExportMixin, QDialog):
    """Non-modal window showing the bill of materials of the current tab.

    Signals:
        selectRefs(list): the user clicked rows; the parts should be selected in the view.
    """

    selectRefs = Signal(list)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Bill of Materials"))
        self.resize(980, 520)
        self.tab = None
        self.rows: list[BomRow] = []
        self.unit, self.decimals = "mm", 3
        self._refreshing = False

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.flat = QRadioButton(self.tr("Flat list"))
        self.flat.setToolTip(self.tr("One row per part with the total quantity"))
        self.structured = QRadioButton(self.tr("Structured by sub-assembly"))
        self.structured.setToolTip(self.tr("Sub-assemblies with their parts indented"))
        self.flat.setChecked(True)
        self.flat.toggled.connect(lambda: self.refresh())
        top.addWidget(self.flat)
        top.addWidget(self.structured)
        top.addStretch(1)
        top.addWidget(QLabel(self.tr("Material for all parts:")))
        self.all_material = QComboBox()
        self._fill_material_combo(self.all_material)
        top.addWidget(self.all_material)
        self.apply_all = QPushButton(self.tr("Apply to All"))
        self.apply_all.setToolTip(self.tr("Give every part this material"))
        self.apply_all.clicked.connect(self._apply_to_all)
        top.addWidget(self.apply_all)
        layout.addLayout(top)

        self.table = QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.table, 1)

        self.summary = QLabel()
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        self.export_csv_button = QPushButton(self.tr("Export CSV…"))
        self.export_csv_button.clicked.connect(lambda: self.export_csv())
        self.export_xlsx_button = QPushButton(self.tr("Export Excel…"))
        self.export_xlsx_button.clicked.connect(lambda: self.export_xlsx())
        close = QPushButton(self.tr("Close"))
        close.clicked.connect(self.close)
        buttons.addWidget(self.export_csv_button)
        buttons.addWidget(self.export_xlsx_button)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    # ------------------------------------------------------------------ setup
    def _fill_material_combo(self, combo: QComboBox, current: Optional[Material] = None) -> None:
        combo.addItem(self.tr("(none)"), NONE)
        for key, (name, density) in MATERIALS.items():
            combo.addItem(f"{translate('core', name)} ({format_number(density, 2)} g/cm³)", key)
        combo.addItem(translate("core", CUSTOM_NAME) + "…", CUSTOM)
        if current is not None:
            index = combo.findData(current.key)
            combo.setCurrentIndex(max(index, 0))
            if current.key == CUSTOM:
                combo.setItemText(index, material_display_name(current))

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and decimals."""
        self.unit, self.decimals = unit, decimals
        self.refresh()

    def set_tab(self, tab) -> None:
        """Show the bill of materials of a document tab (None: empty)."""
        self.tab = tab
        self.refresh()

    # ------------------------------------------------------------------ table
    def refresh(self) -> None:
        """Rebuild the table from the tab's models and materials."""
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self._refresh()
        finally:
            self._refreshing = False

    def _refresh(self) -> None:
        self.table.clear()
        self.table.setHeaderLabels(self.headers())
        tab = self.tab
        has = tab is not None and bool(tab.documents)
        for w in (self.export_csv_button, self.export_xlsx_button, self.apply_all, self.all_material):
            w.setEnabled(has)
        if not has:
            self.rows = []
            self.summary.setText(self.tr("No model is open."))
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.rows = build_bom(tab.documents, tab.materials, self.structured.isChecked(), tab.bom_cache)
        finally:
            QApplication.restoreOverrideCursor()
        k = to_unit(1.0, self.unit)
        d = self.decimals
        for index, row in enumerate(self.rows):
            density = row.material.effective_density
            item = QTreeWidgetItem(
                [
                    row.position,
                    "    " * row.level + row.name,
                    str(row.quantity),
                    "" if row.volume is None else format_number(row.volume * k**3, d),
                    "" if row.size is None else " × ".join(format_number(s * k, d) for s in row.size),
                    "",
                    "" if density is None or row.is_assembly else format_number(density, 3),
                    "" if row.weight is None else format_number(row.weight / 1000.0, 4),
                    "" if row.total_weight is None else format_number(row.total_weight / 1000.0, 4),
                ]
            )
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            for col in (COL_QTY, COL_VOLUME, COL_DENSITY, COL_WEIGHT, COL_TOTAL):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if row.is_assembly:
                font = item.font(COL_NAME)
                font.setBold(True)
                item.setFont(COL_NAME, font)
            elif row.volume is None:
                item.setToolTip(COL_VOLUME, self.tr("No volume: the part is not a closed solid"))
            self.table.addTopLevelItem(item)
            if not row.is_assembly:
                combo = QComboBox()
                self._fill_material_combo(combo, row.material)
                combo.currentIndexChanged.connect(lambda _i, c=combo, r=row: self._material_chosen(r, c))
                self.table.setItemWidget(item, COL_MATERIAL, combo)
        header = self.table.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        t = totals(self.rows)
        text = self.tr("%1 parts (%2 different)").replace("%1", str(t.parts)).replace("%2", str(t.unique))
        if t.weight is not None:
            text += " · " + self.tr("total weight %1 kg").replace("%1", format_number(t.weight / 1000.0, 4))
        else:
            text += " · " + self.tr("choose a material for every part to get the total weight")
        self.summary.setText(text)

    def _material_chosen(self, row: BomRow, combo: QComboBox) -> None:
        key = combo.currentData()
        material = Material(key)
        if key == CUSTOM:
            density = self._ask_density(row.material.density)
            if density is None:  # cancelled: back to the previous material
                QTimer.singleShot(0, self.refresh)
                return
            material.density = density
        self.tab.set_materials([row.part], material)
        # rebuild later: the combo box sending this signal must not be deleted now
        QTimer.singleShot(0, self.refresh)

    def _apply_to_all(self) -> None:
        if self.tab is None:
            return
        key = self.all_material.currentData()
        material = Material(key)
        if key == CUSTOM:
            density = self._ask_density(1.0)
            if density is None:
                return
            material.density = density
        self.tab.set_materials([r.part for r in self.rows if not r.is_assembly], material)
        self.refresh()

    def set_material(self, row_index: int, material: Material) -> None:
        """Give the part of a row a material (also used by tests)."""
        self.tab.set_materials([self.rows[row_index].part], material)
        self.refresh()

    def _selection_changed(self) -> None:
        refs = []
        for item in self.table.selectedItems():
            row = self.rows[item.data(0, Qt.ItemDataRole.UserRole)]
            refs.extend(NodeRef(doc, uid) for doc, uid in row.refs)
        if refs:
            self.selectRefs.emit(refs)


class BomPanel(BomExportMixin, QWidget):
    """Compact bill of materials in the tool panel; the full table opens from its "…" menu.

    Signals:
        selectRefs(list): parts clicked in the list, to be selected in the view.
        openTableRequested(): the user wants the full table.
        menuAvailable(bool): whether the "…" menu has anything to offer.
    """

    selectRefs = Signal(list)
    openTableRequested = Signal()
    menuAvailable = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tab = None
        self.rows: list[BomRow] = []
        self.unit, self.decimals = "mm", 3
        self._dirty = True
        layout = panel_layout(self)
        self.total = QLabel()
        self.total.setProperty("role", "value")
        layout.addWidget(self.total)
        self.summary = QLabel()
        self.summary.setProperty("role", "secondary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        hint = QLabel(self.tr("Right-click a part to choose its material."))
        hint.setProperty("role", "caption")
        hint.setWordWrap(True)
        self.hint = hint
        layout.addWidget(hint)
        empty = EmptyState("bom", self.tr("No model open"), self.tr("Open a model to list its parts."))
        self.cards = CardList(empty, editable=False, has_visibility=False, deletable=False)
        self.cards.clicked.connect(self._clicked)
        self.cards.contextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.cards, 1)
        self.menu = QMenu(self)
        self.menu.addAction(self.tr("Open Full Table…"), self.openTableRequested.emit)
        self.material_menu = self.menu.addMenu(self.tr("Material for All Parts"))
        self._fill_material_menu(self.material_menu, lambda m: self._apply(self._part_ids(), m))
        self.menu.addSeparator()
        self.menu.addAction(self.tr("Export CSV…"), lambda: self.export_csv())
        self.menu.addAction(self.tr("Export Excel…"), lambda: self.export_xlsx())

    def _fill_material_menu(self, menu: QMenu, apply) -> None:
        menu.addAction(self.tr("(none)"), lambda: apply(Material(NONE)))
        for key, (name, density) in MATERIALS.items():
            text = f"{translate('core', name)}  ({format_number(density, 2)} g/cm³)"
            menu.addAction(text, lambda k=key: apply(Material(k)))
        menu.addAction(translate("core", CUSTOM_NAME) + "…", lambda: self._apply_custom(apply))

    def _apply_custom(self, apply) -> None:
        density = self._ask_density(1.0)
        if density is not None:
            material = Material(CUSTOM)
            material.density = density
            apply(material)

    def _part_ids(self, indices: Optional[list[int]] = None) -> list[str]:
        rows = self.rows if indices is None else [self.rows[i] for i in indices]
        return [r.part for r in rows if not r.is_assembly]

    def _apply(self, part_ids: list[str], material: Material) -> None:
        if self.tab is None or not part_ids:
            return
        self.tab.set_materials(part_ids, material)
        # rebuild later: a menu or card may still be handling the click
        QTimer.singleShot(0, self.refresh)

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and decimals."""
        self.unit, self.decimals = unit, decimals
        self.invalidate()

    def set_tab(self, tab) -> None:
        """Show the parts of a document tab (None: empty)."""
        self.tab = tab
        self.invalidate()

    def invalidate(self) -> None:
        """The list is out of date: rebuild now if visible, else when shown."""
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        """Rebuild the list from the tab's models and materials."""
        self._dirty = False
        tab = self.tab
        if tab is None or not tab.documents:
            self.rows = []
            self.cards.set_items([])
            for w in (self.total, self.summary, self.hint):
                w.setVisible(False)
            self.menuAvailable.emit(False)
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.rows = build_bom(tab.documents, tab.materials, False, tab.bom_cache)
        finally:
            QApplication.restoreOverrideCursor()
        k = to_unit(1.0, self.unit)
        cards = []
        for index, row in enumerate(self.rows):
            weight = "" if row.total_weight is None else f"{format_number(row.total_weight / 1000.0, 4)} kg"
            details = [f"× {row.quantity}"]
            name = material_display_name(row.material)
            details.append(name or self.tr("no material"))
            if row.volume is not None:
                details.append(f"{format_number(row.volume * k**3, self.decimals)} {self.unit}³")
            title = f"{row.position}   {row.name}"
            cards.append(CardData(str(index), title, weight, " · ".join(details), True, tooltip=row.name))
        self.cards.set_items(cards)
        t = totals(self.rows)
        self.summary.setText(
            self.tr("%1 parts (%2 different)").replace("%1", str(t.parts)).replace("%2", str(t.unique))
        )
        if t.weight is not None:
            self.total.setText(f"{format_number(t.weight / 1000.0, 4)} kg")
        else:
            self.total.setText(self.tr("Weight unknown"))
            self.summary.setText(
                self.summary.text()
                + " · "
                + self.tr("choose a material for every part to get the total weight")
            )
        for w in (self.total, self.summary, self.hint):
            w.setVisible(True)
        self.menuAvailable.emit(True)

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.cards.refresh_icons()

    def _clicked(self, uid: str) -> None:
        row = self.rows[int(uid)]
        refs = [NodeRef(doc, u) for doc, u in row.refs]
        if refs:
            self.selectRefs.emit(refs)

    def _context_menu(self, uids: list, pos) -> None:
        indices = [int(u) for u in uids]
        menu = QMenu(self)
        sub = menu.addMenu(self.tr("Material"))
        self._fill_material_menu(sub, lambda m: self._apply(self._part_ids(indices), m))
        menu.exec(pos)
