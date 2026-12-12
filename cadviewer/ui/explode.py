"""Exploded view of a tab: slider, automatic explosion by assembly level, dragging parts."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.explode import ExplodePlan, ExplodeState, PartKey
from cadviewer.ui.scene import NodeRef, Scene
from cadviewer.ui.viewer import SceneObject, ViewerTool, ViewerWidget

#: Axes for dragging parts by hand.
DRAG_AXES = ("auto", "x", "y", "z")
_AXIS_VECTORS = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


class ExplodeManager(QObject):
    """Exploded state of one tab and its application to the 3D view.

    Signals:
        changed: parts moved (annotations follow their parts; panels refresh).
    """

    changed = Signal()

    def __init__(self, scene: Scene, viewer: ViewerWidget, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.scene = scene
        self.viewer = viewer
        self.state = ExplodeState()
        self._plan: Optional[ExplodePlan] = None
        self.drag_tool = ExplodeDragTool(self)
        scene.documentsChanged.connect(self._documents_changed)

    @property
    def plan(self) -> ExplodePlan:
        """Explode directions (computed when first needed)."""
        if self._plan is None:
            self._plan = ExplodePlan.build(self.scene.documents)
        return self._plan

    def _documents_changed(self) -> None:
        self._plan = None
        if self.state.is_exploded:
            self.apply()

    # ------------------------------------------------------------------ state
    def set_factor(self, factor: float) -> None:
        """Slider position 0..1."""
        factor = float(min(max(factor, 0.0), 1.0))
        if abs(factor - self.state.factor) < 1e-12:
            return
        self.state.factor = factor
        self.apply()

    def move_part(self, key: PartKey, offset) -> None:
        """Set the manual displacement of one part (mm)."""
        self.state.manual[key] = tuple(float(v) for v in offset)
        self.apply()

    def reset(self) -> None:
        """Back to the assembled state (slider 0, manual moves removed)."""
        self.state = ExplodeState()
        self.apply()

    def set_state(self, state: ExplodeState) -> None:
        """Restore a stored state (saved views)."""
        self.state = ExplodeState(state.factor, dict(state.manual))
        self.apply()

    def apply(self) -> None:
        """Move the parts in the 3D view to the current state."""
        offsets: dict[int, tuple[float, float, float]] = {}
        if self.state.is_exploded:
            for key, vec in self.plan.offsets(self.state.factor, self.state.manual).items():
                obj = self.object_for(key)
                if obj is not None:
                    offsets[id(obj)] = vec
        self.viewer.set_object_offsets(offsets)
        self.changed.emit()

    # ------------------------------------------------------------------ lookups
    def object_for(self, key: PartKey) -> Optional[SceneObject]:
        """The viewer object of a part."""
        return self.scene.object_for_ref(NodeRef(*key))

    def key_for(self, obj: SceneObject) -> Optional[PartKey]:
        """The part key of a viewer object."""
        ref = self.scene.ref_for_object(obj)
        return (ref.doc, ref.uid) if ref is not None else None

    def offset_of(self, key: PartKey) -> tuple[float, float, float]:
        """Current displacement of a part (mm)."""
        obj = self.object_for(key)
        return obj.offset if obj is not None else (0.0, 0.0, 0.0)


class ExplodeDragTool(ViewerTool):
    """Drag a part along an axis (manual explode)."""

    def __init__(self, manager: ExplodeManager) -> None:
        self.manager = manager
        self.axis = "auto"
        self._drag: Optional[tuple] = None

    def _axis_vector(self, key: PartKey) -> np.ndarray:
        if self.axis in _AXIS_VECTORS:
            return np.array(_AXIS_VECTORS[self.axis])
        direction = self.manager.plan.direction(key)
        if direction is not None:
            return direction
        return np.array(_AXIS_VECTORS["z"])  # a part at the centre: move it up

    def hover(self, viewer: ViewerWidget, pos: QPoint) -> None:
        obj = viewer.object_at(pos)
        if obj is not None:
            viewer.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            viewer.unsetCursor()

    def leave(self, viewer: ViewerWidget) -> None:
        viewer.unsetCursor()

    def mouse_press(self, viewer: ViewerWidget, pos: QPoint, event) -> bool:
        obj = viewer.object_at(pos)
        key = self.manager.key_for(obj) if obj is not None else None
        if key is None:
            return False  # empty space: rotate the view as usual
        axis = self._axis_vector(key)
        bbox_centre = viewer.project(np.add(self._part_centre(obj), obj.offset))
        if bbox_centre is None:
            return False
        step = max(viewer.pixel_size(np.add(self._part_centre(obj), obj.offset)) * 50.0, 1e-6)
        tip = viewer.project(np.add(np.add(self._part_centre(obj), obj.offset), axis * step))
        screen = np.array([tip.x() - bbox_centre.x(), tip.y() - bbox_centre.y()])
        if float(screen @ screen) < 4.0:  # looking along the axis
            return False
        start = np.asarray(self.manager.state.manual.get(key, (0.0, 0.0, 0.0)), float)
        self._drag = (key, pos, start, axis, screen, step)
        return True

    @staticmethod
    def _part_centre(obj: SceneObject) -> np.ndarray:
        from cadviewer.core.geometry import bounding_box

        box = bounding_box([obj.node.shape])
        if box is None:
            return np.zeros(3)
        return (np.asarray(box[0]) + np.asarray(box[1])) / 2.0

    def mouse_move(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        if self._drag is None:
            return
        key, start_pos, start, axis, screen, step = self._drag
        delta = np.array([pos.x() - start_pos.x(), pos.y() - start_pos.y()], float)
        moved = float(delta @ screen / (screen @ screen)) * step
        self.manager.move_part(key, start + axis * moved)

    def mouse_release(self, viewer: ViewerWidget, pos: QPoint, event) -> None:
        self._drag = None


class ExplodePanel(QWidget):
    """Dock contents for the exploded view of the current tab."""

    statusMessage = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.manager: Optional[ExplodeManager] = None
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        row = QHBoxLayout()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setToolTip(self.tr("0 % = assembled, 100 % = fully exploded"))
        self.slider.valueChanged.connect(self._slider_changed)
        self.percent = QLabel("0 %")
        self.percent.setMinimumWidth(40)
        row.addWidget(QLabel(self.tr("Explode:")))
        row.addWidget(self.slider, 1)
        row.addWidget(self.percent)
        layout.addLayout(row)
        info = QLabel(
            self.tr(
                "Parts move away from the centre of their assembly, sub-assemblies "
                "from the centre of the whole model."
            )
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        grid = QGridLayout()
        self.drag = QCheckBox(self.tr("Move parts by dragging"))
        self.drag.setToolTip(self.tr("Drag a part in the 3D view to move it along the chosen direction"))
        self.drag.toggled.connect(self._drag_toggled)
        self.axis = QComboBox()
        names = {
            "auto": self.tr("Explode direction"),
            "x": self.tr("X axis"),
            "y": self.tr("Y axis"),
            "z": self.tr("Z axis"),
        }
        for key in DRAG_AXES:
            self.axis.addItem(names[key], key)
        self.axis.currentIndexChanged.connect(self._axis_changed)
        grid.addWidget(self.drag, 0, 0, 1, 2)
        grid.addWidget(QLabel(self.tr("Direction:")), 1, 0)
        grid.addWidget(self.axis, 1, 1)
        layout.addLayout(grid)
        self.reset_button = QPushButton(self.tr("Reset"))
        self.reset_button.setToolTip(self.tr("Put all parts back together"))
        self.reset_button.clicked.connect(lambda: self.manager and self.manager.reset())
        layout.addWidget(self.reset_button)
        layout.addStretch(1)
        self.set_manager(None)

    def set_manager(self, manager: Optional[ExplodeManager]) -> None:
        """Show the exploded state of the current tab."""
        if self.manager is not None:
            try:
                self.manager.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
            self._stop_drag(self.manager)
        self.manager = manager
        if manager is not None:
            manager.changed.connect(self.refresh)
        self._updating = True
        self.drag.setChecked(False)
        self._updating = False
        self.refresh()

    def refresh(self) -> None:
        """Show the slider position."""
        manager = self.manager
        self._updating = True
        value = round(manager.state.factor * 100) if manager else 0
        self.slider.setValue(value)
        self.percent.setText(f"{value} %")
        for w in (self.slider, self.drag, self.axis, self.reset_button):
            w.setEnabled(manager is not None)
        self._updating = False

    def _slider_changed(self, value: int) -> None:
        self.percent.setText(f"{value} %")
        if not self._updating and self.manager is not None:
            self.manager.set_factor(value / 100.0)

    def _axis_changed(self, index: int) -> None:
        if self.manager is not None:
            self.manager.drag_tool.axis = self.axis.itemData(index)

    def _drag_toggled(self, on: bool) -> None:
        if self._updating or self.manager is None:
            return
        viewer = self.manager.viewer
        if on:
            self.manager.drag_tool.axis = self.axis.currentData()
            viewer.add_tool(self.manager.drag_tool)
            self.statusMessage.emit(self.tr("Drag a part to move it. Drag empty space to rotate the view."))
        else:
            self._stop_drag(self.manager)

    @staticmethod
    def _stop_drag(manager: ExplodeManager) -> None:
        manager.viewer.remove_tool(manager.drag_tool)
        manager.viewer.unsetCursor()
