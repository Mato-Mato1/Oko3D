"""Similarity check: compare two models of a tab, show the deviation, export a report.

The geometry work (alignment, distances, score) is done by
:mod:`cadviewer.core.compare` in a background process. This module shows it:

* :class:`CompareDisplay` draws the comparison in the 3D view (overlay, side by
  side, colour map) in place of the normal models, which are hidden meanwhile
  without changing their visibility in the model tree,
* :class:`PointPairTool` picks three matching point pairs for manual alignment,
* :class:`ComparePanel` is the tool panel,
* :func:`build_report` and :func:`write_pdf` produce the HTML and PDF report.
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
from OCC.Core.AIS import AIS_Shape
from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCC.Core.gp import gp_Pnt, gp_Trsf
from OCC.Core.Graphic3d import Graphic3d_MaterialAspect, Graphic3d_NameOfMaterial_Satin
from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QSize, QSizeF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPageSize, QPainter, QPdfWriter, QTextDocument
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.app_info import APP_NAME, APP_VERSION
from cadviewer.core import geometry
from cadviewer.core.compare import (
    AUTO,
    DIFFERS,
    NONE,
    ONLY_A,
    ONLY_B,
    POINTS,
    CompareOptions,
    ComparisonResult,
    Region,
    apply_tolerance,
    bin_color,
    color_bins,
    compare_parts,
    document_parts,
)
from cadviewer.core.model import ModelKind
from cadviewer.core.report import Report, ReportImage, ReportTable, report_html, write_html
from cadviewer.core.units import format_area, format_number, format_volume, from_unit, to_unit
from cadviewer.ui.jobs import JobRunner
from cadviewer.ui.measure.presentation import make_label, make_marker
from cadviewer.ui.shell.widgets import (
    CardData,
    CardList,
    EmptyState,
    icon_button,
    panel_layout,
    section_label,
)
from cadviewer.ui.theme import METRICS, icon, qcolor
from cadviewer.ui.viewer import ViewerTool, qcolor_to_occ

log = logging.getLogger(__name__)

#: Colours of model A and model B (the same in every theme and in reports).
A_COLOR = (0.176, 0.706, 0.847)  # #2DB4D8
B_COLOR = (1.0, 0.651, 0.169)  # #FFA62B
REGION_COLOR = (0.94, 0.31, 0.29)
#: Colour steps of the deviation map above the tolerance.
STEPS = 16

OVERLAY, SIDE, MAP = "overlay", "side", "map"
VIEWS = (OVERLAY, SIDE, MAP)
MAP_A, MAP_B, MAP_BOTH = "a", "b", "both"


def _hex(rgb) -> str:
    return QColor.fromRgbF(*rgb).name()


def _trsf(matrix: np.ndarray, shift=(0.0, 0.0, 0.0)) -> gp_Trsf:
    """gp_Trsf of a rigid 4 x 4 matrix followed by a translation."""
    m = np.array(matrix, float)
    m[:3, 3] += np.asarray(shift, float)
    trsf = gp_Trsf()
    trsf.SetValues(*m[0, :4].tolist(), *m[1, :4].tolist(), *m[2, :4].tolist())
    return trsf


def triangles_shape(triangles: np.ndarray):
    """A face showing a triangle soup (each triangle flat-shaded)."""
    tris = np.asarray(triangles, float).reshape(-1, 3, 3)
    vertices = tris.reshape(-1, 3)
    faces = np.arange(len(vertices), dtype=np.int64).reshape(-1, 3)
    return geometry.mesh_to_face(vertices, faces)


def comparable_documents(tab) -> list[int]:
    """Indices of the tab's documents that have surfaces (2D drawings cannot be compared)."""
    return [i for i, d in enumerate(tab.documents) if d.kind != ModelKind.DRAWING]


@dataclass
class CompareState:
    """The comparison of one tab (kept while the tab is open).

    Attributes:
        a, b: Document indices of the reference model A and the compared model B.
        result: The last comparison, evaluated with the current tolerance.
        raw: The comparison as computed (tolerance changes start from it).
        names: File names of A and B when the comparison was made.
        points_a, points_b: Picked matching points (model coordinates, mm).
        view, map_target, transparency: How the result is shown.
        boxes: Bounding boxes (lo, hi) of A and B in A's coordinates (B aligned).
    """

    a: int = 0
    b: int = 1
    alignment: str = AUTO
    refine: bool = True
    result: Optional[ComparisonResult] = None
    raw: Optional[ComparisonResult] = None
    names: tuple[str, str] = ("", "")
    paths: tuple[str, str] = ("", "")
    points_a: list = field(default_factory=list)
    points_b: list = field(default_factory=list)
    view: str = MAP
    map_target: str = MAP_BOTH
    transparency: float = 0.4
    region: Optional[int] = None


# ---------------------------------------------------------------------------- 3D display
class CompareDisplay:
    """Draws a comparison in a tab's 3D view instead of the normal models."""

    def __init__(self, tab) -> None:
        self.tab = tab
        self.viewer = tab.viewer
        self.active = False
        self._objects: list = []
        self._region_objects: list = []
        self._key = None
        self._map_cache: dict = {}

    def _side_shift(self, state: CompareState) -> tuple[float, float, float]:
        """Where model B goes in side-by-side views: to the right of A with a gap."""
        r = state.result
        a_lo, a_hi = r.a_map.reshape(-1, 3).min(axis=0), r.a_map.reshape(-1, 3).max(axis=0)
        b_lo = r.b_map.reshape(-1, 3).min(axis=0)
        gap = 0.25 * float(np.max(a_hi - a_lo))
        return (float(a_hi[0] - b_lo[0] + gap), 0.0, 0.0)

    def show(self, state: CompareState) -> None:
        """Show the result of ``state`` as chosen in its view settings."""
        if state.result is None:
            self.clear()
            return
        key = (id(state.result), state.view, state.map_target, state.a, state.b)
        if self.active and key == self._key:
            self.set_transparency(state)
            return
        self._remove_objects()
        self.viewer.suspend_objects()
        self.active = True
        self._key = key
        r = state.result
        shift = self._side_shift(state)
        if state.view in (OVERLAY, SIDE):
            b_shift = shift if state.view == SIDE else (0.0, 0.0, 0.0)
            for index, color, matrix, offset in (
                (state.a, A_COLOR, np.eye(4), (0.0, 0.0, 0.0)),
                (state.b, B_COLOR, r.transform, b_shift),
            ):
                shapes = [n.shape for n in self.tab.documents[index].leaf_nodes() if n.shape is not None]
                if not shapes:
                    continue
                ais = AIS_Shape(geometry.compound(shapes))
                ais.SetMaterial(Graphic3d_MaterialAspect(Graphic3d_NameOfMaterial_Satin))
                ais.SetColor(qcolor_to_occ(color))
                ais.Attributes().SetFaceBoundaryDraw(False)
                ais.SetDisplayMode(1)
                ais.SetLocalTransformation(_trsf(matrix, offset))
                self._objects.append(ais)
        else:
            targets = []
            if state.map_target in (MAP_A, MAP_BOTH):
                targets.append((r.a_map, r.a_map_dev, (0.0, 0.0, 0.0)))
            if state.map_target in (MAP_B, MAP_BOTH):
                targets.append(
                    (r.b_map, r.b_map_dev, shift if state.map_target == MAP_BOTH else (0.0, 0.0, 0.0))
                )
            maximum = max(r.max_deviation, r.tolerance * 1.0001)
            for triangles, dev, offset in targets:
                bins = color_bins(dev, r.tolerance, maximum, STEPS)
                for b in np.unique(bins):
                    shape = triangles_shape(triangles[bins == b])
                    ais = AIS_Shape(shape)
                    ais.SetMaterial(Graphic3d_MaterialAspect(Graphic3d_NameOfMaterial_Satin))
                    ais.SetColor(qcolor_to_occ(bin_color(int(b), STEPS)))
                    ais.Attributes().SetFaceBoundaryDraw(False)
                    ais.SetDisplayMode(1)
                    if any(offset):
                        ais.SetLocalTransformation(_trsf(np.eye(4), offset))
                    self._objects.append(ais)
        for ais in self._objects:
            self.viewer.add_overlay(ais, topmost=False, clip=True, redraw=False)
        self.set_transparency(state)
        self.viewer.redraw()

    def set_transparency(self, state: CompareState) -> None:
        """Apply the transparency slider (overlay and side by side only)."""
        if not self.viewer.initialized:
            return
        value = state.transparency if state.view in (OVERLAY, SIDE) else 0.0
        ctx = self.viewer._display.Context
        for ais in self._objects:
            ctx.SetTransparency(ais, float(value), False)
        self.viewer.redraw()

    def show_region(self, state: CompareState, region: Optional[Region]) -> None:
        """Mark an area that differs with a red box and zoom to it (None removes the box)."""
        for ais in self._region_objects:
            self.viewer.remove_overlay(ais)
        self._region_objects = []
        if region is None:
            return
        center, size = np.asarray(region.center), np.asarray(region.size)
        pad = 0.08 * float(np.max(size)) + 0.02 * float(np.linalg.norm(self._model_size(state)))
        lo, hi = center - size / 2 - pad, center + size / 2 + pad
        boxes = [(lo, hi)]
        if state.view == SIDE or (state.view == MAP and state.map_target == MAP_BOTH):
            shift = np.asarray(self._side_shift(state))
            boxes.append((lo + shift, hi + shift))
        for b_lo, b_hi in boxes:
            box = BRepPrimAPI_MakeBox(gp_Pnt(*b_lo.tolist()), gp_Pnt(*b_hi.tolist())).Shape()
            ais = AIS_Shape(box)
            ais.SetDisplayMode(0)
            ais.SetColor(qcolor_to_occ(REGION_COLOR))
            ais.SetWidth(2.5)
            self._region_objects.append(ais)
            self.viewer.add_overlay(ais, redraw=False)
        all_lo = np.min([b[0] for b in boxes], axis=0)
        all_hi = np.max([b[1] for b in boxes], axis=0)
        span = all_hi - all_lo
        self.viewer.fit_box(all_lo - span, all_hi + span)

    @staticmethod
    def _model_size(state: CompareState) -> np.ndarray:
        pts = state.result.a_map.reshape(-1, 3)
        return pts.max(axis=0) - pts.min(axis=0)

    def _remove_objects(self) -> None:
        for ais in self._objects + self._region_objects:
            self.viewer.remove_overlay(ais)
        self._objects, self._region_objects = [], []

    def clear(self) -> None:
        """Remove the comparison and show the normal models again."""
        self._remove_objects()
        self._key = None
        if self.active:
            self.active = False
            self.viewer.resume_objects()


# ---------------------------------------------------------------------------- point picking
class PointPairTool(QObject, ViewerTool):
    """Click matching points: A1, B1, A2, B2, A3, B3 (models shown side by side in A/B colours).

    Signals:
        changed(): a point was added (or the picking stopped).
        message(str): hint for the status line (e.g. "wrong model").
        finished(): three pairs are complete.
    """

    changed = Signal()
    message = Signal(str)
    finished = Signal()
    wants_clicks = True
    PAIRS = 3

    def __init__(self, tab, state: CompareState, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.tab = tab
        self.state = state
        self.active = False
        self._colors: dict = {}
        self._markers: list = []

    def next_model(self) -> str:
        """ "a" or "b": which model the next click belongs to."""
        return "a" if len(self.state.points_a) == len(self.state.points_b) else "b"

    def _objects(self, index: int) -> list:
        doc = self.tab.documents[index]
        return [o for o in self.tab.viewer.objects if o.document is doc]

    def start(self) -> None:
        """Show both models side by side in their colours and wait for clicks."""
        if self.active:
            return
        viewer = self.tab.viewer
        if self.tab.explode.state.is_exploded:
            self.tab.explode.reset()
        self.active = True
        a_objs, b_objs = self._objects(self.state.a), self._objects(self.state.b)
        for obj in a_objs + b_objs:
            self._colors[id(obj)] = (obj, obj.color_override)
        viewer.set_color(a_objs, A_COLOR)
        viewer.set_color(b_objs, B_COLOR)
        shift = self._shift(a_objs, b_objs)
        viewer.set_object_offsets({id(o): shift for o in b_objs})
        viewer.add_tool(self)
        self._draw_markers()
        viewer.fit_all()
        self.changed.emit()

    @staticmethod
    def _shift(a_objs: list, b_objs: list) -> tuple[float, float, float]:
        box_a = geometry.bounding_box([o.node.shape for o in a_objs if o.node.shape is not None])
        box_b = geometry.bounding_box([o.node.shape for o in b_objs if o.node.shape is not None])
        if box_a is None or box_b is None:
            return (0.0, 0.0, 0.0)
        (ax0, ay0, az0), (ax1, ay1, az1) = box_a
        (bx0, by0, bz0), (bx1, by1, bz1) = box_b
        gap = 0.25 * max(ax1 - ax0, ay1 - ay0, az1 - az0)
        return (
            ax1 + gap - bx0,
            (ay0 + ay1) / 2 - (by0 + by1) / 2,
            (az0 + az1) / 2 - (bz0 + bz1) / 2,
        )

    def stop(self) -> None:
        """Stop picking and show the models as before."""
        if not self.active:
            return
        viewer = self.tab.viewer
        self.active = False
        if self in viewer.tools:
            viewer.remove_tool(self)
        for obj, override in self._colors.values():
            viewer.set_color([obj], override)
        self._colors.clear()
        viewer.set_object_offsets({})
        self._clear_markers()
        self.changed.emit()

    def clear_points(self) -> None:
        """Forget the picked points."""
        self.state.points_a.clear()
        self.state.points_b.clear()
        self._draw_markers()
        self.changed.emit()

    def _clear_markers(self) -> None:
        for ais in self._markers:
            self.tab.viewer.remove_overlay(ais)
        self._markers = []

    def _draw_markers(self) -> None:
        self._clear_markers()
        if not self.active:
            return
        b_objs = self._objects(self.state.b)
        shift = np.asarray(b_objs[0].offset if b_objs else (0.0, 0.0, 0.0))
        for name, points, color, offset in (
            ("A", self.state.points_a, A_COLOR, np.zeros(3)),
            ("B", self.state.points_b, B_COLOR, shift),
        ):
            for i, p in enumerate(points, start=1):
                at = np.asarray(p) + offset
                for ais in (make_marker(at, color, 5.0), make_label(f"{name}{i}", at)):
                    self._markers.append(ais)
                    self.tab.viewer.add_overlay(ais, redraw=False)
        self.tab.viewer.redraw()

    def key_press(self, viewer, event) -> bool:
        if event.key() == Qt.Key.Key_Escape:
            self.stop()
            return True
        if event.key() == Qt.Key.Key_Backspace:
            self.undo()
            return True
        return False

    def undo(self) -> None:
        """Remove the last picked point."""
        if len(self.state.points_b) == len(self.state.points_a) and self.state.points_b:
            self.state.points_b.pop()
        elif self.state.points_a:
            self.state.points_a.pop()
        self._draw_markers()
        self.changed.emit()

    def click(self, viewer, pos: QPoint, modifiers) -> None:
        det = viewer.detect(pos)
        if det is None or det.obj is None or det.point is None:
            return
        which = self.next_model()
        index = self.state.a if which == "a" else self.state.b
        if det.obj.document is not self.tab.documents[index]:
            self.message.emit(
                self.tr("Click on model A (blue) first, then on the same point of model B (orange).")
                if which == "a"
                else self.tr("Now click the matching point on model B (orange).")
            )
            return
        point = tuple(float(v) for v in np.subtract(det.point, det.obj.offset))
        (self.state.points_a if which == "a" else self.state.points_b).append(point)
        self._draw_markers()
        self.changed.emit()
        if len(self.state.points_b) >= self.PAIRS:
            self.stop()
            self.finished.emit()


# ---------------------------------------------------------------------------- legend
class Legend(QWidget):
    """Colour scale: green within the tolerance, then yellow to red up to the largest deviation."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tolerance_text = ""
        self.maximum_text = ""
        self.within_text = ""
        self.setMinimumHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, tolerance: str, maximum: str, within: str) -> None:
        """Texts under the scale."""
        self.tolerance_text, self.maximum_text, self.within_text = tolerance, maximum, within
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(240, 32)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        bar_h = 12
        green_w = max(int(w * 0.22), 30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(_hex(bin_color(0))))
        p.drawRoundedRect(QRectF(0, 0, green_w - 2, bar_h), 3, 3)
        grad = QLinearGradient(QPointF(green_w, 0), QPointF(w, 0))
        grad.setColorAt(0.0, QColor(_hex(bin_color(1, STEPS))))
        grad.setColorAt(1.0, QColor(_hex(bin_color(STEPS, STEPS))))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(green_w, 0, w - green_w, bar_h), 3, 3)
        p.setPen(qcolor("text2"))
        font = p.font()
        font.setPixelSize(METRICS.font_caption)
        p.setFont(font)
        top = bar_h + 4
        p.drawText(QRectF(0, top, w / 2, 16), Qt.AlignmentFlag.AlignLeft, self.tolerance_text)
        p.drawText(QRectF(w / 2, top, w / 2, 16), Qt.AlignmentFlag.AlignRight, self.maximum_text)
        p.end()


# ---------------------------------------------------------------------------- panel
def _segment_bar(parent: QWidget, items: list[tuple[str, str, str]], on_click) -> tuple[QFrame, dict]:
    """A row of exclusive text toggle buttons: items are (key, text, tooltip)."""
    bar = QFrame(parent)
    bar.setObjectName("SegmentBar")
    row = QHBoxLayout(bar)
    row.setContentsMargins(2, 2, 2, 2)
    row.setSpacing(2)
    group = QButtonGroup(bar)
    buttons = {}
    for key, text, tip in items:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setCheckable(True)
        btn.setProperty("kind", "segment")
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda _=False, k=key: on_click(k))
        group.addButton(btn)
        row.addWidget(btn)
        buttons[key] = btn
    return bar, buttons


class _ModelRow(QWidget):
    """Colour dot, "A" / "B" and a model choice."""

    def __init__(self, letter: str, color, tooltip: str) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(METRICS.space_s)
        dot = QLabel(letter)
        dot.setFixedSize(22, 22)
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setStyleSheet(
            f"background:{_hex(color)}; color:#0B1A20; border-radius:11px; font-weight:600;"
        )  # the model colours are fixed, not theme colours
        layout.addWidget(dot)
        self.combo = QComboBox()
        self.combo.setToolTip(tooltip)
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo.setMinimumContentsLength(8)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.combo, 1)


class ComparePanel(QWidget):
    """Tool panel of the similarity check.

    Signals:
        statusMessage(str): text for a toast.
        menuAvailable(bool): whether the "…" menu has anything to offer.
        addModelRequested(): the user wants to load a second model into the tab.
    """

    statusMessage = Signal(str)
    menuAvailable = Signal(bool)
    addModelRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tab = None
        self.unit, self.decimals = "mm", 3
        self._updating = False
        self.runner = JobRunner(self)
        self._running_tab = None
        self.runner.progress.connect(self._progress)
        self.runner.finished.connect(self._finished)
        self.runner.failed.connect(self._failed)
        self.runner.cancelled.connect(self._cancelled)
        self.runner.ended.connect(self._update)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.empty = EmptyState(
            "compare",
            self.tr("Two models needed"),
            self.tr("Open the first model, then add the second one to the same tab to compare them."),
        )
        self.add_button = QPushButton(self.tr("Add Model to Compare…"))
        self.add_button.setProperty("primary", "true")
        self.add_button.clicked.connect(self.addModelRequested)
        self.empty.layout().insertWidget(3, self.add_button, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self.empty)

        self.body = QScrollArea()
        self.body.setWidgetResizable(True)
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setAutoFillBackground(False)
        self.body.setWidget(content)
        outer.addWidget(self.body, 1)
        layout = panel_layout(content)

        # models
        layout.addWidget(section_label(self.tr("Models")))
        self.row_a = _ModelRow("A", A_COLOR, self.tr("Reference model (A)"))
        self.row_b = _ModelRow("B", B_COLOR, self.tr("Model compared with the reference (B)"))
        models = QHBoxLayout()
        models.setSpacing(METRICS.space_s)
        rows = QVBoxLayout()
        rows.setSpacing(METRICS.space_s)
        rows.addWidget(self.row_a)
        rows.addWidget(self.row_b)
        models.addLayout(rows, 1)
        self.swap_button = icon_button("swap", self.tr("Swap A and B"), small=False)
        self.swap_button.clicked.connect(self.swap)
        models.addWidget(self.swap_button)
        layout.addLayout(models)
        self.row_a.combo.currentIndexChanged.connect(lambda _=0: self._models_changed("a"))
        self.row_b.combo.currentIndexChanged.connect(lambda _=0: self._models_changed("b"))

        # alignment
        layout.addWidget(section_label(self.tr("Alignment")))
        bar, self.align_buttons = _segment_bar(
            self.body,
            [
                (AUTO, self.tr("Automatic"), self.tr("Align by centre and main axes, then refine (ICP)")),
                (POINTS, self.tr("3 Points"), self.tr("Pick three matching points on A and B")),
                (NONE, self.tr("None"), self.tr("Both models already share one coordinate system")),
            ],
            self.set_alignment,
        )
        layout.addWidget(bar)
        self.points_box = QWidget()
        pts = QVBoxLayout(self.points_box)
        pts.setContentsMargins(0, 0, 0, 0)
        pts.setSpacing(METRICS.space_s)
        self.points_hint = QLabel()
        self.points_hint.setWordWrap(True)
        self.points_hint.setProperty("role", "secondary")
        pts.addWidget(self.points_hint)
        prow = QHBoxLayout()
        self.pick_button = QPushButton(self.tr("Pick Points"))
        self.pick_button.setCheckable(True)
        self.pick_button.setToolTip(
            self.tr("Click A1, B1, A2, B2, A3, B3 in the 3D view (Backspace: undo, Esc: stop)")
        )
        self.pick_button.clicked.connect(self._toggle_pick)
        self.clear_points_button = QPushButton(self.tr("Clear"))
        self.clear_points_button.setProperty("flat", "true")
        self.clear_points_button.clicked.connect(self._clear_points)
        prow.addWidget(self.pick_button, 1)
        prow.addWidget(self.clear_points_button)
        pts.addLayout(prow)
        self.refine = QCheckBox(self.tr("Refine with ICP"))
        self.refine.setChecked(True)
        self.refine.setToolTip(self.tr("Improve the picked alignment with the whole surface"))
        self.refine.toggled.connect(self._refine_changed)
        pts.addWidget(self.refine)
        layout.addWidget(self.points_box)

        # tolerance and run
        tol_row = QHBoxLayout()
        tol_label = QLabel(self.tr("Tolerance ±"))
        tol_label.setProperty("role", "secondary")
        self.tolerance = QDoubleSpinBox()
        self.tolerance.setDecimals(3)
        self.tolerance.setRange(0.0001, 1e6)
        self.tolerance.setValue(0.1)
        self.tolerance.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.tolerance.setToolTip(self.tr("Deviations up to this value count as equal (green)"))
        self.tolerance.valueChanged.connect(self._tolerance_changed)
        tol_row.addWidget(tol_label)
        tol_row.addWidget(self.tolerance, 1)
        layout.addLayout(tol_row)
        run_row = QHBoxLayout()
        self.run_button = QPushButton(self.tr("Compare"))
        self.run_button.setProperty("primary", "true")
        self.run_button.setToolTip(self.tr("Align the models and measure their deviation"))
        self.run_button.clicked.connect(self.run)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.runner.cancel)
        run_row.addWidget(self.run_button, 1)
        run_row.addWidget(self.cancel_button)
        layout.addLayout(run_row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setProperty("role", "secondary")
        layout.addWidget(self.status)

        # results
        self.results = QWidget()
        res = QVBoxLayout(self.results)
        res.setContentsMargins(0, 0, 0, 0)
        res.setSpacing(METRICS.space_m)
        res.addWidget(section_label(self.tr("Result")))
        score_row = QHBoxLayout()
        self.score = QLabel()
        self.score.setProperty("role", "value")
        self.score_caption = QLabel()
        self.score_caption.setWordWrap(True)
        self.score_caption.setProperty("role", "secondary")
        score_row.addWidget(self.score)
        score_row.addWidget(self.score_caption, 1)
        res.addLayout(score_row)
        bar, self.view_buttons = _segment_bar(
            self.results,
            [
                (OVERLAY, self.tr("Overlay"), self.tr("A and B on top of each other in two colours")),
                (SIDE, self.tr("Side by Side"), self.tr("A and B next to each other")),
                (MAP, self.tr("Colour Map"), self.tr("Deviation shown in colour")),
            ],
            self.set_view,
        )
        res.addWidget(bar)
        self.transparency_row = QWidget()
        trow = QHBoxLayout(self.transparency_row)
        trow.setContentsMargins(0, 0, 0, 0)
        tlabel = QLabel(self.tr("Transparency"))
        tlabel.setProperty("role", "secondary")
        self.transparency = QSlider(Qt.Orientation.Horizontal)
        self.transparency.setRange(0, 90)
        self.transparency.setValue(40)
        self.transparency.valueChanged.connect(self._transparency_changed)
        trow.addWidget(tlabel)
        trow.addWidget(self.transparency, 1)
        res.addWidget(self.transparency_row)
        self.map_bar, self.map_buttons = _segment_bar(
            self.results,
            [
                (MAP_A, self.tr("On A"), self.tr("Colour map on model A")),
                (MAP_B, self.tr("On B"), self.tr("Colour map on model B")),
                (MAP_BOTH, self.tr("Both"), self.tr("Colour maps of A and B side by side")),
            ],
            self.set_map_target,
        )
        res.addWidget(self.map_bar)
        self.legend = Legend()
        res.addWidget(self.legend)

        self.details = QGridLayout()
        self.details.setHorizontalSpacing(METRICS.space_m)
        self.details.setVerticalSpacing(METRICS.space_xs)
        res.addLayout(self.details)
        self.regions_label = section_label(self.tr("Areas that differ"))
        res.addWidget(self.regions_label)
        self.region_cards = CardList(
            EmptyState("success", self.tr("No differences"), self.tr("Everything is within the tolerance.")),
            editable=False,
            has_visibility=False,
            deletable=False,
        )
        self.region_cards.clicked.connect(lambda uid: self.show_region(int(uid)))
        self.region_cards.setMinimumHeight(140)
        res.addWidget(self.region_cards, 1)
        layout.addWidget(self.results, 1)
        layout.addStretch(0)

        self.menu = QMenu(self)
        self.act_html = self.menu.addAction(
            self.tr("Export HTML Report…"), lambda: self.export_report("html")
        )
        self.act_pdf = self.menu.addAction(self.tr("Export PDF Report…"), lambda: self.export_report("pdf"))
        self.menu.addSeparator()
        self.act_normal = self.menu.addAction(self.tr("Show Models Normally"), self.show_normal)
        self.act_clear = self.menu.addAction(self.tr("Clear Result"), self.clear_result)
        self._update()

    # ------------------------------------------------------------------ tab state
    @staticmethod
    def state_of(tab) -> CompareState:
        """The comparison state of a tab (created on first use)."""
        state = getattr(tab, "compare_state", None)
        if state is None:
            state = CompareState()
            tab.compare_state = state
            tab.compare_display = CompareDisplay(tab)
            tab.compare_points = PointPairTool(tab, state, tab)
        return state

    @property
    def state(self) -> Optional[CompareState]:
        """State of the current tab."""
        return self.state_of(self.tab) if self.tab is not None else None

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and decimals (the tolerance value is converted)."""
        old = from_unit(self.tolerance.value(), self.unit)
        self.unit, self.decimals = unit, decimals
        self._updating = True
        self.tolerance.setSuffix(f" {unit}")
        self.tolerance.setDecimals(max(decimals, 3))
        self.tolerance.setValue(to_unit(old, unit))
        self._updating = False
        self._fill()

    def set_tab(self, tab) -> None:
        """Show the comparison of a tab (the display of the previous tab is removed)."""
        if self.tab is not None and self.tab is not tab:
            self.leave()
        self.tab = tab
        if tab is not None:
            state = self.state_of(tab)
            tab.compare_points.changed.connect(self._update, Qt.ConnectionType.UniqueConnection)
            tab.compare_points.message.connect(self.statusMessage, Qt.ConnectionType.UniqueConnection)
            self._check_indices(state)
        self._fill_models()
        self._fill()
        if self.isVisible():
            self.enter()

    def documents_changed(self, tab) -> None:
        """A model was added to or removed from a tab."""
        if tab is self.tab:
            self._check_indices(self.state)
            self._fill_models()
            self._update()

    def _check_indices(self, state: CompareState) -> None:
        docs = comparable_documents(self.tab)
        if state.a not in docs or state.b not in docs or state.a == state.b:
            state.a, state.b = (docs + [0, 1])[:2] if len(docs) >= 2 else (0, 1)
            self._forget_result(state)

    def tab_closing(self, tab) -> None:
        """Stop a comparison that belongs to a tab that is being closed."""
        if self._running_tab is tab:
            self.runner.cancel()
        if self.tab is tab:
            self.leave()
            self.tab = None
            self._fill_models()
            self._update()

    def enter(self) -> None:
        """The panel was opened: show the result in the 3D view."""
        if self.tab is not None and self.state.result is not None:
            self.tab.compare_display.show(self.state)
        self._update()

    def leave(self) -> None:
        """The panel was closed or another tab was chosen: show the normal models."""
        if self.tab is None:
            return
        self.state_of(self.tab)
        self.tab.compare_points.stop()
        self.tab.compare_display.clear()
        self.pick_button.setChecked(False)

    # ------------------------------------------------------------------ controls
    def _fill_models(self) -> None:
        self._updating = True
        docs = comparable_documents(self.tab) if self.tab is not None else []
        for row, which in ((self.row_a, "a"), (self.row_b, "b")):
            row.combo.clear()
            for i in docs:
                doc = self.tab.documents[i]
                row.combo.addItem(doc.name, i)
                row.combo.setItemData(row.combo.count() - 1, str(doc.path), Qt.ItemDataRole.ToolTipRole)
            if self.tab is not None:
                index = getattr(self.state, which)
                row.combo.setCurrentIndex(max(row.combo.findData(index), 0))
        self._updating = False

    def _models_changed(self, which: str) -> None:
        if self._updating or self.tab is None:
            return
        state = self.state
        combo = self.row_a.combo if which == "a" else self.row_b.combo
        value = combo.currentData()
        if value is None:
            return
        other = state.b if which == "a" else state.a
        if value == other:  # choosing the other model swaps them
            state.a, state.b = state.b, state.a
        else:
            setattr(state, which, value)
        self.tab.compare_points.stop()
        state.points_a.clear()
        state.points_b.clear()
        self._forget_result(state)
        self._fill_models()
        self._fill()

    def swap(self) -> None:
        """Exchange A and B."""
        if self.tab is None:
            return
        state = self.state
        self.tab.compare_points.stop()
        state.a, state.b = state.b, state.a
        state.points_a, state.points_b = state.points_b, state.points_a
        self._forget_result(state)
        self._fill_models()
        self._fill()

    def set_alignment(self, key: str) -> None:
        """Automatic, 3 points or none."""
        if self.tab is None:
            return
        self.state.alignment = key
        if key != POINTS:
            self.tab.compare_points.stop()
        self._update()

    def _refine_changed(self, checked: bool) -> None:
        if self.tab is not None and not self._updating:
            self.state.refine = checked

    def _toggle_pick(self, checked: bool) -> None:
        if self.tab is None:
            return
        tool = self.tab.compare_points
        if checked:
            self.tab.compare_display.clear()
            if len(self.state.points_b) >= PointPairTool.PAIRS:
                tool.clear_points()
            tool.start()
        else:
            tool.stop()
            self.enter()
        self._update()

    def _clear_points(self) -> None:
        if self.tab is not None:
            self.tab.compare_points.clear_points()

    def set_view(self, key: str) -> None:
        """Overlay, side by side or colour map."""
        if self.tab is None:
            return
        self.state.view = key
        self.state.region = None
        self._update()
        if self.state.result is not None:
            self.tab.compare_points.stop()
            self.tab.compare_display.show(self.state)
            self.tab.viewer.fit_all()

    def set_map_target(self, key: str) -> None:
        """Colour map on A, on B or on both."""
        if self.tab is None:
            return
        self.state.map_target = key
        self.state.region = None
        self._update()
        if self.state.result is not None:
            self.tab.compare_display.show(self.state)
            self.tab.viewer.fit_all()

    def _transparency_changed(self, value: int) -> None:
        if self.tab is None:
            return
        self.state.transparency = value / 100.0
        if self.tab.compare_display.active:
            self.tab.compare_display.set_transparency(self.state)

    def _tolerance_changed(self, _value: float) -> None:
        if self._updating or self.tab is None:
            return
        state = self.state
        if state.raw is not None:
            state.result = apply_tolerance(state.raw, from_unit(self.tolerance.value(), self.unit))
            state.region = None
            self._fill()
            if self.tab.compare_display.active:
                self.tab.compare_display.show(state)

    # ------------------------------------------------------------------ running
    def run(self) -> None:
        """Start the comparison of A and B."""
        tab = self.tab
        if tab is None or self.runner.running:
            return
        state = self.state
        if state.alignment == POINTS and len(state.points_b) < PointPairTool.PAIRS:
            self.status.setText(self.tr("Pick three matching point pairs first (Pick Points)."))
            return
        tab.compare_points.stop()
        self.pick_button.setChecked(False)
        tab.compare_display.clear()
        doc_a, doc_b = tab.documents[state.a], tab.documents[state.b]
        options = CompareOptions(
            alignment=state.alignment,
            points_a=list(state.points_a),
            points_b=list(state.points_b),
            refine=self.refine.isChecked(),
            tolerance=from_unit(self.tolerance.value(), self.unit),
        )
        self._running_tab = tab
        state.names = (doc_a.name, doc_b.name)
        state.paths = (str(doc_a.path), str(doc_b.path))
        self.status.setText(self.tr("Comparing…"))
        self.runner.start(
            compare_parts,
            doc_a.name,
            document_parts(doc_a),
            doc_b.name,
            document_parts(doc_b),
            options,
            name="compare",
        )
        self._update()

    def _progress(self, fraction: float, message: str) -> None:
        if fraction < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(fraction * 1000))
        if message:
            self.status.setText(message)

    def _finished(self, result: ComparisonResult) -> None:
        tab, self._running_tab = self._running_tab, None
        if tab is None:
            return
        state = self.state_of(tab)
        state.raw = result
        state.result = result
        state.region = None
        text = self.tr("Similarity %1 %").replace("%1", format_number(result.score, 1))
        self.status.setText("")
        self.statusMessage.emit(text)
        if tab is self.tab:
            self._fill()
            if self.isVisible():
                tab.compare_display.show(state)
                tab.viewer.fit_all()

    def _failed(self, message: str, details: str) -> None:
        self._running_tab = None
        self.status.setText(self.tr("The comparison failed: %1").replace("%1", message))

    def _cancelled(self) -> None:
        self._running_tab = None
        self.status.setText(self.tr("Comparison cancelled."))

    def _forget_result(self, state: CompareState) -> None:
        state.result = None
        state.raw = None
        state.region = None
        if self.tab is not None and getattr(self.tab, "compare_display", None) is not None:
            self.tab.compare_display.clear()

    def clear_result(self) -> None:
        """Forget the result and show the normal models."""
        if self.tab is not None:
            self._forget_result(self.state)
            self._fill()

    def show_normal(self) -> None:
        """Leave the comparison display (the result stays)."""
        if self.tab is not None:
            self.tab.compare_display.clear()
            self._update()

    # ------------------------------------------------------------------ results
    def _length(self, mm: Optional[float], signed: bool = False) -> str:
        if mm is None:
            return "–"
        text = format_number(to_unit(mm, self.unit), self.decimals)
        if signed and mm > 0:
            text = "+" + text
        return f"{text} {self.unit}"

    def _update(self) -> None:
        """Show and hide controls for the current state."""
        tab = self.tab
        docs = comparable_documents(tab) if tab is not None else []
        ready = len(docs) >= 2
        self.empty.setVisible(not ready)
        self.body.setVisible(ready)
        self.add_button.setEnabled(tab is not None)
        self.empty.set_text(
            self.tr("Two models needed"),
            self.tr("Open the first model, then add the second one to the same tab to compare them.")
            if tab is not None
            else self.tr("Open a model first."),
        )
        state = self.state if tab is not None else None
        running = self.runner.running
        self.run_button.setVisible(not running)
        self.cancel_button.setVisible(running)
        self.progress.setVisible(running)
        has_result = state is not None and state.result is not None
        self.results.setVisible(has_result)
        if state is not None:
            self._updating = True
            self.align_buttons[state.alignment].setChecked(True)
            self.refine.setChecked(state.refine)
            self._updating = False
            picking = tab.compare_points.active
            self.pick_button.setChecked(picking)
            self.points_box.setVisible(state.alignment == POINTS)
            n_a, n_b = len(state.points_a), len(state.points_b)
            if picking:
                if n_a == n_b:
                    hint = self.tr("Click point %1 on model A (blue).").replace("%1", str(n_a + 1))
                else:
                    hint = self.tr("Click the matching point %1 on model B (orange).").replace(
                        "%1", str(n_b + 1)
                    )
            elif n_b >= PointPairTool.PAIRS:
                hint = self.tr("Three point pairs picked. Click Compare.")
            else:
                hint = self.tr("Pick three points on A and the same three points on B.")
            self.points_hint.setText(hint)
            self.clear_points_button.setVisible(bool(n_a or n_b))
            self.run_button.setEnabled(
                ready and not running and (state.alignment != POINTS or n_b >= PointPairTool.PAIRS)
            )
            if has_result:
                self.view_buttons[state.view].setChecked(True)
                self.map_buttons[state.map_target].setChecked(True)
                self.transparency_row.setVisible(state.view in (OVERLAY, SIDE))
                self.map_bar.setVisible(state.view == MAP)
                self.legend.setVisible(state.view == MAP)
        showing = has_result and tab.compare_display.active
        self.act_html.setVisible(has_result)
        self.act_pdf.setVisible(has_result)
        self.act_normal.setVisible(showing)
        self.act_clear.setVisible(has_result)
        self.menuAvailable.emit(has_result)

    def region_text(self, kind: str) -> str:
        """Translated name of a region type."""
        return {
            ONLY_A: self.tr("Only in A (removed in B)"),
            ONLY_B: self.tr("Only in B (added in B)"),
            DIFFERS: self.tr("Shape differs"),
        }.get(kind, kind)

    def _fill(self) -> None:
        """Fill in the result values."""
        state = self.state if self.tab is not None else None
        result = state.result if state is not None else None
        while self.details.count():
            item = self.details.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if result is None:
            self.region_cards.set_items([])
            self._update()
            return
        self.score.setText(f"{format_number(result.score, 1)} %")
        self.score.setStyleSheet(f"color: {self._score_color(result.score)};")
        self.score_caption.setText(
            self.tr("of both surfaces within ±%1").replace("%1", self._length(result.tolerance))
        )
        self.legend.set_values(
            "≤ ±" + self._length(result.tolerance),
            self._length(max(result.max_deviation, result.tolerance)),
            "",
        )
        rows = [
            (self.tr("Maximum (Hausdorff)"), self._length(result.max_deviation)),
            (self.tr("Mean deviation"), self._length(result.total.mean)),
            (self.tr("RMS deviation"), self._length(result.total.rms)),
            (self.tr("A within tolerance"), f"{format_number(result.a_to_b.within, 1)} %"),
            (self.tr("B within tolerance"), f"{format_number(result.b_to_a.within, 1)} %"),
        ]
        fa, fb = result.facts_a, result.facts_b
        if fa.volume is not None and fb.volume is not None:
            rows.append((self.tr("Volume B − A"), self._volume(fb.volume - fa.volume, signed=True)))
        rows.append((self.tr("Area B − A"), self._area(fb.area - fa.area, signed=True)))
        size = "  ".join(
            f"{axis} {format_number(to_unit(bv - av, self.unit), self.decimals)}"
            for axis, av, bv in zip("XYZ", fa.size, fb.size)
        )
        rows.append((self.tr("Size B − A"), f"{size} {self.unit}"))
        if fa.is_brep and fb.is_brep:
            for name, av, bv in (
                (self.tr("Faces"), fa.faces, fb.faces),
                (self.tr("Edges"), fa.edges, fb.edges),
                (self.tr("Holes"), fa.holes, fb.holes),
            ):
                rows.append((name, f"{av} → {bv}"))
        for r, (key, value) in enumerate(rows):
            k = QLabel(key)
            k.setProperty("role", "secondary")
            k.setWordWrap(True)
            v = QLabel(value)
            v.setWordWrap(True)
            v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.details.addWidget(k, r, 0)
            self.details.addWidget(v, r, 1)
        cards = []
        for i, region in enumerate(result.regions):
            color = {ONLY_A: _hex(A_COLOR), ONLY_B: _hex(B_COLOR)}.get(region.kind, qcolor("danger").name())
            details = f"{self._area(region.area)} · " + self.tr("up to %1").replace(
                "%1", self._length(region.max_deviation)
            )
            cards.append(
                CardData(
                    str(i), self.region_text(region.kind), "", details, True, color, self.tr("Click to show")
                )
            )
        self.region_cards.set_items(cards)
        self._update()

    def _volume(self, mm3: float, signed: bool = False) -> str:
        text = format_volume(mm3, self.unit, self.decimals)
        return f"+{text}" if signed and mm3 > 0 else text

    def _area(self, mm2: float, signed: bool = False) -> str:
        text = format_area(mm2, self.unit, self.decimals)
        return f"+{text}" if signed and mm2 > 0 else text

    @staticmethod
    def _score_color(score: float) -> str:
        if score >= 99.95:
            return qcolor("success").name()
        if score >= 90:
            return qcolor("measure").name()
        return qcolor("danger").name()

    def show_region(self, index: int) -> None:
        """Mark an area that differs and zoom to it."""
        state = self.state
        if state is None or state.result is None or index >= len(state.result.regions):
            return
        state.region = index
        self.tab.compare_points.stop()
        self.tab.compare_display.show(state)
        self.tab.compare_display.show_region(state, state.result.regions[index])
        self._update()

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.empty.refresh_icons()
        self.swap_button.setIcon(icon("swap"))
        self.region_cards.refresh_icons()
        self._fill()

    # ------------------------------------------------------------------ report
    def capture_images(self) -> list[ReportImage]:
        """Screenshots of the colour maps and the overlay for the report."""
        tab, state = self.tab, self.state
        viewer = tab.viewer
        saved = (state.view, state.map_target, state.region, tab.compare_display.active)
        camera = viewer.camera_state()
        images = []
        shots = [
            (MAP, MAP_A, self.tr("Colour map on A (%1)").replace("%1", state.names[0])),
            (MAP, MAP_B, self.tr("Colour map on B (%1)").replace("%1", state.names[1])),
            (OVERLAY, state.map_target, self.tr("Overlay: A blue, B orange")),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for n, (view, target, caption) in enumerate(shots):
                state.view, state.map_target = view, target
                tab.compare_display.show(state)
                viewer._display.View.FitAll(0.05, False)
                viewer._display.View.ZFitAll()
                path = Path(folder) / f"shot{n}.png"
                if viewer.screenshot(str(path)) and path.exists():
                    images.append(ReportImage(path.read_bytes(), caption))
        state.view, state.map_target, state.region, active = saved
        if active:
            tab.compare_display.show(state)
            if state.region is not None:
                tab.compare_display.show_region(state, state.result.regions[state.region])
        else:
            tab.compare_display.clear()
        viewer.set_camera_state(camera)
        return images

    def build_report(self, images: Optional[list[ReportImage]] = None) -> Report:
        """The comparison report (texts in the current language)."""
        state = self.state
        r = state.result
        fa, fb = r.facts_a, r.facts_b
        alignment = {
            AUTO: self.tr("automatic (centre and main axes, refined with ICP)"),
            POINTS: self.tr("three matching point pairs")
            + (self.tr(", refined with ICP") if state.refine else ""),
            NONE: self.tr("none (both models in the same coordinate system)"),
        }[r.alignment]
        tol = "±" + self._length(r.tolerance)
        report = Report(
            title=self.tr("Model Comparison"),
            subtitle=f"A: {state.names[0]}   ·   B: {state.names[1]}   ·   {datetime.now():%Y-%m-%d %H:%M}",
            score=f"{format_number(r.score, 1)} %",
            score_caption=self.tr("Similarity: share of both surfaces within %1 of the other model.").replace(
                "%1", tol
            ),
            score_color=self._score_color(r.score) if r.score < 99.95 else "#1E9E5A",
            images=images or [],
            legend=[
                (_hex(bin_color(0)), self.tr("within %1").replace("%1", tol)),
                (_hex(bin_color(1, STEPS)), self.tr("just outside")),
                (
                    _hex(bin_color(STEPS, STEPS)),
                    self.tr("largest deviation (%1)").replace("%1", self._length(r.max_deviation)),
                ),
            ],
        )
        report.paragraphs = [
            self.tr(
                "How the score is calculated: %1 points are spread evenly over the surface of each model. "
                "For every point the distance to the other model is measured. The score is the share of all "
                "points (of A and of B) whose distance is within the tolerance. Identical models score 100 %."
            ).replace("%1", f"{r.samples:,}".replace(",", " ")),
            self.tr("Alignment: %1. Remaining distance after alignment (RMS): %2.")
            .replace("%1", alignment)
            .replace("%2", self._length(r.alignment_rms)),
        ]
        if not r.signed:
            report.paragraphs.append(
                self.tr(
                    "One of the models is not closed, so added and removed material cannot be told apart."
                )
            )
        report.tables.append(
            ReportTable(
                self.tr("Deviation"),
                [
                    [self.tr("Maximum (Hausdorff)")]
                    + [self._length(s.maximum) for s in (r.a_to_b, r.b_to_a, r.total)],
                    [self.tr("Mean")] + [self._length(s.mean) for s in (r.a_to_b, r.b_to_a, r.total)],
                    [self.tr("RMS")] + [self._length(s.rms) for s in (r.a_to_b, r.b_to_a, r.total)],
                    [self.tr("Within tolerance")]
                    + [f"{format_number(s.within, 1)} %" for s in (r.a_to_b, r.b_to_a, r.total)],
                ],
                ["", self.tr("A → B"), self.tr("B → A"), self.tr("Both")],
            )
        )

        def pct(a: Optional[float], b: Optional[float]) -> str:
            if a is None or b is None or abs(a) < 1e-12:
                return ""
            return f" ({'+' if b >= a else ''}{format_number((b - a) / abs(a) * 100, 2)} %)"

        size_rows = []
        if fa.volume is not None or fb.volume is not None:
            size_rows.append(
                [
                    self.tr("Volume"),
                    self._volume(fa.volume) if fa.volume is not None else "–",
                    self._volume(fb.volume) if fb.volume is not None else "–",
                    (self._volume(fb.volume - fa.volume, True) + pct(fa.volume, fb.volume))
                    if fa.volume is not None and fb.volume is not None
                    else "–",
                ]
            )
        size_rows.append(
            [
                self.tr("Surface area"),
                self._area(fa.area),
                self._area(fb.area),
                self._area(fb.area - fa.area, True) + pct(fa.area, fb.area),
            ]
        )
        for axis, a, b in zip("XYZ", fa.size, fb.size):
            size_rows.append(
                [
                    self.tr("Size %1").replace("%1", axis),
                    self._length(a),
                    self._length(b),
                    self._length(b - a, True),
                ]
            )
        highlight = {
            i for i, row in enumerate(size_rows) if row[3] not in ("–",) and not row[3].startswith("0")
        }
        report.tables.append(
            ReportTable(self.tr("Size"), size_rows, ["", "A", "B", self.tr("B − A")], highlight)
        )
        if fa.is_brep or fb.is_brep:
            topo = []
            for name, a, b in (
                (self.tr("Bodies"), fa.bodies, fb.bodies),
                (self.tr("Faces"), fa.faces, fb.faces),
                (self.tr("Edges"), fa.edges, fb.edges),
                (self.tr("Holes"), fa.holes, fb.holes),
            ):
                diff = f"{b - a:+d}" if a is not None and b is not None else "–"
                topo.append([name, "–" if a is None else str(a), "–" if b is None else str(b), diff])
            changed = {i for i, row in enumerate(topo) if row[3] not in ("+0", "–")}
            note = "" if fa.is_brep and fb.is_brep else " " + self.tr("(mesh files have no topology)")
            report.tables.append(
                ReportTable(self.tr("Topology") + note, topo, ["", "A", "B", self.tr("B − A")], changed)
            )
        regions = [
            [
                str(i + 1),
                self.region_text(g.kind),
                self._area(g.area),
                "  ".join(format_number(to_unit(v, self.unit), 1) for v in g.center) + f" {self.unit}",
                "  ".join(format_number(to_unit(v, self.unit), 1) for v in g.size) + f" {self.unit}",
                self._length(g.max_deviation),
            ]
            for i, g in enumerate(r.regions)
        ]
        if regions:
            report.tables.append(
                ReportTable(
                    self.tr("Areas that differ"),
                    regions,
                    [
                        "#",
                        self.tr("Type"),
                        self.tr("Area"),
                        self.tr("Centre (X Y Z)"),
                        self.tr("Size"),
                        self.tr("Max."),
                    ],
                )
            )
        report.footer = (
            self.tr("Created with %1 %2. A: %3  B: %4")
            .replace("%1", APP_NAME)
            .replace("%2", APP_VERSION)
            .replace("%3", state.paths[0])
            .replace("%4", state.paths[1])
        )
        return report

    def export_report(self, kind: str, path: Optional[str] = None) -> Optional[Path]:
        """Save the report as HTML or PDF (asks for the file name unless given)."""
        state = self.state
        if state is None or state.result is None:
            return None
        if not path:
            stem = f"{Path(state.names[0]).stem}_vs_{Path(state.names[1]).stem}"
            folder = Path(state.paths[0]).parent if state.paths[0] else Path.home()
            if kind == "pdf":
                filt = self.tr("PDF files (*.pdf)")
            else:
                filt = self.tr("HTML files (*.html)")
            path, _ = QFileDialog.getSaveFileName(
                self, self.tr("Export Comparison Report"), str(folder / f"{stem}.{kind}"), filt
            )
            if not path:
                return None
        report = self.build_report(self.capture_images())
        try:
            if kind == "pdf":
                write_pdf(report, Path(path))
            else:
                write_html(report, Path(path))
        except OSError as exc:
            QMessageBox.warning(
                self, self.tr("Export"), self.tr("Could not save the file:\n%1").replace("%1", str(exc))
            )
            return None
        self.statusMessage.emit(self.tr("Report saved: %1").replace("%1", Path(path).name))
        return Path(path)


def write_pdf(report: Report, path: Path) -> None:
    """Save the report as a PDF (A4) with Qt's rich-text engine.

    Raises:
        OSError: the file could not be written.
    """
    doc = QTextDocument()
    for i, image in enumerate(report.images):
        doc.addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(f"img{i}.png"), QImage.fromData(image.png)
        )
    doc.setHtml(report_html(report, lambda i, _image: f"img{i}.png"))
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(150)
    writer.setTitle(report.title)
    writer.setCreator(f"{APP_NAME} {APP_VERSION}")
    doc.setPageSize(_page_size(writer))
    doc.print_(writer)
    del writer
    if not path.exists() or path.stat().st_size == 0:
        raise OSError(f"Could not write {path}")


def _page_size(writer: QPdfWriter) -> QSizeF:
    """Page size in the writer's pixels (so the HTML is laid out at the page width)."""
    rect = writer.pageLayout().paintRectPixels(writer.resolution())
    return QSizeF(rect.width(), rect.height())
