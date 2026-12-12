"""Interference check panel: run the check in the background and show the results."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from OCC.Core.AIS import AIS_Shape
from OCC.Core.Graphic3d import Graphic3d_TOSM_UNLIT
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QWidget,
)

from cadviewer.core import geometry
from cadviewer.core.interference import (
    CSV_COLUMNS,
    KIND_NAMES,
    OVERLAP,
    InterferenceOptions,
    InterferenceResult,
    PartInput,
    check_interference,
    result_values,
    write_interference_csv,
)
from cadviewer.core.model import ModelKind
from cadviewer.core.units import format_number, from_unit, to_unit
from cadviewer.ui.i18n import current_language, translate
from cadviewer.ui.jobs import JobRunner
from cadviewer.ui.measure.presentation import make_line, make_marker
from cadviewer.ui.scene import NodeRef
from cadviewer.ui.shell.widgets import CardData, CardList, EmptyState, panel_layout, section_label
from cadviewer.ui.theme import qcolor
from cadviewer.ui.viewer import qcolor_to_occ

log = logging.getLogger(__name__)

OVERLAP_COLOR = (0.9, 0.05, 0.05)
DISTANCE_COLOR = (0.95, 0.45, 0.0)


def parts_of_tab(tab) -> list[PartInput]:
    """All parts of a tab (assembled positions) as input for the check."""
    parts = []
    for i, doc in enumerate(tab.documents):
        if doc.kind == ModelKind.DRAWING:
            continue
        for node in doc.root.leaves():
            parts.append(PartInput((i, node.uid), node.name, node.shape, node.mesh))
    return parts


def overlap_presentation(result: InterferenceResult) -> list:
    """3D objects showing a result: the shared volume in red, or the closest points."""
    objects = []
    if result.overlap_shape is not None or result.overlap_mesh is not None:
        if result.overlap_mesh is not None:
            shape = geometry.mesh_to_face(result.overlap_mesh.vertices, result.overlap_mesh.faces)
        else:
            shape = result.overlap_shape
            box = geometry.bounding_box([shape], use_triangulation=False)
            geometry.tessellate(shape, max(geometry.bbox_diagonal(box) * 0.002, 0.01))
        ais = AIS_Shape(shape)
        drawer = ais.Attributes()
        drawer.SetupOwnShadingAspect()
        drawer.ShadingAspect().Aspect().SetShadingModel(Graphic3d_TOSM_UNLIT)
        drawer.SetFaceBoundaryDraw(False)
        ais.SetDisplayMode(1)
        ais.SetColor(qcolor_to_occ(OVERLAP_COLOR))
        objects.append(ais)
    elif result.points is not None:
        a, b = result.points
        objects.append(make_marker(a, DISTANCE_COLOR, 4.0))
        objects.append(make_marker(b, DISTANCE_COLOR, 4.0))
        line = make_line(a, b, DISTANCE_COLOR, 3.0)
        if line is not None:
            objects.append(line)
    return objects


class InterferencePanel(QWidget):
    """Dock contents: options, Run/Cancel, result table and CSV export.

    Signals:
        statusMessage(str): text for the status bar.
        resultShown(): a result was shown (the main window refreshes tree and actions).
        menuAvailable(bool): whether the "…" menu has anything to offer.
    """

    statusMessage = Signal(str)
    resultShown = Signal()
    menuAvailable = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tab = None
        self.unit, self.decimals = "mm", 3
        self.runner = JobRunner(self)
        self._running_tab = None
        self.runner.progress.connect(self._progress)
        self.runner.finished.connect(self._finished)
        self.runner.failed.connect(self._failed)
        self.runner.cancelled.connect(self._cancelled)
        self.runner.ended.connect(self._update_buttons)

        layout = panel_layout(self)
        info = QLabel(self.tr("Finds all pairs of parts that overlap."))
        info.setProperty("role", "secondary")
        info.setWordWrap(True)
        layout.addWidget(info)
        self.touching = QCheckBox(self.tr("Also report parts that touch"))
        self.touching.setChecked(True)
        layout.addWidget(self.touching)
        clear_row = QHBoxLayout()
        clear_row.setSpacing(8)
        self.use_clearance = QCheckBox(self.tr("Also report parts closer than"))
        self.clearance = QDoubleSpinBox()
        self.clearance.setDecimals(3)
        self.clearance.setRange(0.001, 1e6)
        self.clearance.setValue(1.0)
        self.clearance.setVisible(False)
        self.use_clearance.toggled.connect(self.clearance.setVisible)
        clear_row.addWidget(self.use_clearance)
        clear_row.addWidget(self.clearance, 1)
        layout.addLayout(clear_row)

        row = QHBoxLayout()
        self.run_button = QPushButton(self.tr("Check"))
        self.run_button.setProperty("primary", "true")
        self.run_button.setToolTip(self.tr("Start the interference check"))
        self.run_button.clicked.connect(self.run)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.runner.cancel)
        row.addWidget(self.run_button, 1)
        row.addWidget(self.cancel_button)
        layout.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setProperty("role", "secondary")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        top = QHBoxLayout()
        self.results_label = section_label(self.tr("Results"))
        top.addWidget(self.results_label, 1)
        self.show_all_button = QPushButton(self.tr("Show All Parts"))
        self.show_all_button.setProperty("flat", "true")
        self.show_all_button.setToolTip(self.tr("Leave the result view and show every part again"))
        self.show_all_button.clicked.connect(lambda: self.clear_highlight())
        top.addWidget(self.show_all_button)
        layout.addLayout(top)
        self.empty_hint = self.tr("Click Check to find parts that overlap. Click a result to see it in red.")
        empty = EmptyState("interference", self.tr("No results yet"), self.empty_hint)
        self.cards = CardList(empty, editable=False, has_visibility=False, deletable=False)
        self.cards.clicked.connect(lambda uid: self.show_result(int(uid)))
        layout.addWidget(self.cards, 1)
        self.menu = QMenu(self)
        self.act_show_all = self.menu.addAction(self.tr("Show All Parts"), lambda: self.clear_highlight())
        self.act_export = self.menu.addAction(self.tr("Export CSV…"), lambda: self.export_csv())
        self._set_headers()
        self._update_buttons()

    # ------------------------------------------------------------------ state
    def _set_headers(self) -> None:
        """Nothing to do: results are cards with their unit in the text."""

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and decimals (the clearance value is converted)."""
        old = from_unit(self.clearance.value(), self.unit)
        self.unit, self.decimals = unit, decimals
        self.clearance.setSuffix(f" {unit}")
        self.clearance.setValue(to_unit(old, unit))
        self._set_headers()
        self._fill()

    def set_tab(self, tab) -> None:
        """Show the results of a document tab."""
        if self.tab is not None and self.tab is not tab:
            self.clear_highlight()
        self.tab = tab
        self._fill()
        self._update_buttons()

    def tab_closing(self, tab) -> None:
        """Stop a check that belongs to a tab that is being closed."""
        if self._running_tab is tab:
            self.runner.cancel()
        if self.tab is tab:
            self.tab = None
            self._fill()

    def _update_buttons(self) -> None:
        running = self.runner.running
        has_tab = self.tab is not None and bool(self.tab.documents)
        self.run_button.setEnabled(has_tab and not running)
        self.run_button.setVisible(not running)
        self.cancel_button.setVisible(running)
        self.progress.setVisible(running)
        results = self.tab.interference_results if self.tab is not None else None
        showing = bool(self.tab is not None and self.tab.interference_overlay)
        self.show_all_button.setVisible(showing)
        self.act_show_all.setVisible(showing)
        self.act_export.setVisible(bool(results))
        self.results_label.setVisible(bool(results))
        self.menuAvailable.emit(bool(results) or showing)

    def kind_names(self) -> dict[str, str]:
        """Translated result types."""
        return {k: translate("core", v) for k, v in KIND_NAMES.items()}

    # ------------------------------------------------------------------ running
    def options(self) -> InterferenceOptions:
        """Options from the controls (clearance in mm)."""
        return InterferenceOptions(
            include_touching=self.touching.isChecked(),
            clearance=from_unit(self.clearance.value(), self.unit) if self.use_clearance.isChecked() else 0.0,
        )

    def run(self) -> None:
        """Start the check for the current tab."""
        tab = self.tab
        if tab is None or self.runner.running:
            return
        parts = parts_of_tab(tab)
        if len(parts) < 2:
            self.status.setText(self.tr("The model has fewer than two parts: there is nothing to check."))
            return
        self.clear_highlight()
        tab.interference_results = None
        self._fill()
        self._running_tab = tab
        self.status.setText(self.tr("Checking %1 parts…").replace("%1", str(len(parts))))
        self.runner.start(check_interference, parts, self.options(), name="interference")
        self._update_buttons()

    def _progress(self, fraction: float, message: str) -> None:
        if fraction < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(fraction * 1000))
        if message:
            self.status.setText(message)

    def _finished(self, results: list) -> None:
        tab, self._running_tab = self._running_tab, None
        if tab is None:
            return
        tab.interference_results = results
        overlaps = sum(1 for r in results if r.kind == OVERLAP)
        if not results:
            text = self.tr("No interference found.")
        else:
            text = self.tr("%1 overlap(s), %2 other result(s). Click a result to see it.")
            text = text.replace("%1", str(overlaps)).replace("%2", str(len(results) - overlaps))
        self.status.setText(text)
        self.statusMessage.emit(text)
        if tab is self.tab:
            self._fill()

    def _failed(self, message: str, details: str) -> None:
        self._running_tab = None
        self.status.setText(self.tr("The check failed: %1").replace("%1", message))

    def _cancelled(self) -> None:
        self._running_tab = None
        self.status.setText(self.tr("Check cancelled."))

    # ------------------------------------------------------------------ results
    def _fill(self) -> None:
        results = self.tab.interference_results if self.tab is not None else None
        names = self.kind_names()
        colors = {OVERLAP: qcolor("danger").name()}
        cards = []
        for index, r in enumerate(results or []):
            volume, distance = result_values(r, self.unit)
            if volume is not None:
                value = f"{format_number(volume, self.decimals)} {self.unit}³"
            elif distance is not None:
                value = f"{format_number(distance, self.decimals)} {self.unit}"
            else:
                value = ""
            color = colors.get(r.kind, qcolor("measure").name() if distance else qcolor("text2").name())
            title = f"{r.name_a}  ↔  {r.name_b}"
            cards.append(CardData(str(index), title, value, names.get(r.kind, r.kind), True, color, title))
        self.cards.set_items(cards)
        if not results:
            self.cards.empty.set_text(
                self.tr("No interference found") if results is not None else self.tr("No results yet"),
                self.tr("No parts overlap.")
                if results is not None
                else self.tr(
                    "Click Check to find parts that overlap. Click a result to see the overlap in red."
                ),
            )
        self._update_buttons()

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.cards.refresh_icons()
        self._fill()

    def show_result(self, index: int) -> None:
        """Isolate the two parts of a result and show the overlap in red."""
        tab = self.tab
        result = tab.interference_results[index]
        self.clear_highlight(show_all=False)
        if tab.explode.state.is_exploded:
            tab.explode.reset()  # results refer to the assembled positions
        refs = [NodeRef(*result.a), NodeRef(*result.b)]
        tab.scene.isolate(refs)
        tab.scene.set_transparent(refs, True)
        objects = overlap_presentation(result)
        for ais in objects:
            tab.viewer.add_overlay(ais, redraw=False)
        tab.interference_overlay = objects
        tab.interference_pair = refs
        tab.viewer.fit_objects(tab.scene.objects(refs))
        tab.viewer.redraw()
        self._update_buttons()
        self.resultShown.emit()

    def clear_highlight(self, show_all: bool = True) -> None:
        """Remove the red overlap and, unless ``show_all`` is False, show every part again."""
        tab = self.tab
        if tab is None:
            return
        had = bool(tab.interference_overlay or tab.interference_pair)
        for ais in tab.interference_overlay:
            tab.viewer.remove_overlay(ais)
        tab.interference_overlay = []
        if tab.interference_pair:
            tab.scene.set_transparent(tab.interference_pair, False)
            tab.interference_pair = []
        if show_all and had:
            tab.scene.show_all()
            self.cards.select([])
            self.resultShown.emit()
        self._update_buttons()

    def export_csv(self, path: Optional[str] = None) -> Optional[Path]:
        """Save the result table as CSV (asks for the file name unless given)."""
        results = self.tab.interference_results if self.tab is not None else None
        if not results:
            return None
        if not path:
            default = f"{Path(self.tab.documents[0].path).stem}_interference.csv"
            path, _ = QFileDialog.getSaveFileName(
                self, self.tr("Export Interference Results"), default, self.tr("CSV files (*.csv)")
            )
            if not path:
                return None
        european = current_language() in ("de", "sl")
        headers = [translate("core", h).format(unit=self.unit) for h in CSV_COLUMNS]
        try:
            write_interference_csv(
                Path(path),
                results,
                headers,
                self.kind_names(),
                self.unit,
                self.decimals,
                delimiter=";" if european else ",",
                decimal_comma=european,
            )
        except OSError as exc:
            QMessageBox.warning(
                self, self.tr("Export"), self.tr("Could not save the file:\n%1").replace("%1", str(exc))
            )
            return None
        return Path(path)
