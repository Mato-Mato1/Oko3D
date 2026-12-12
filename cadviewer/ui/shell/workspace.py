"""The work area below the top bar: tool rail, panel, 3D view and inspector.

The panel and the inspector live in a splitter, so their widths can be changed by
dragging; opening and closing them is animated (ease-out, about 160 ms).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation, Signal
from PySide6.QtWidgets import QHBoxLayout, QSplitter, QWidget

from cadviewer.ui.theme import METRICS


class Workspace(QWidget):
    """Rail + splitter(panel host, centre, inspector).

    Signals:
        widthsChanged(): the user dragged a splitter handle (widths should be saved).
    """

    widthsChanged = Signal()

    def __init__(
        self, rail: QWidget, panel: QWidget, centre: QWidget, inspector: QWidget, parent=None
    ) -> None:
        super().__init__(parent)
        self.rail, self.panel, self.centre, self.inspector = rail, panel, centre, inspector
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(rail)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(4)
        self.splitter.addWidget(panel)
        self.splitter.addWidget(centre)
        self.splitter.addWidget(inspector)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.splitterMoved.connect(self._on_moved)
        layout.addWidget(self.splitter, 1)
        self.panel_width = METRICS.panel_width
        self.inspector_width = METRICS.inspector_width
        self.animate = True
        self._animations: dict[str, QVariantAnimation] = {}
        self._wanted = {"panel": False, "inspector": False}
        panel.hide()
        inspector.hide()

    # ------------------------------------------------------------------ public
    def panel_open(self) -> bool:
        """True if the tool panel is shown (or opening)."""
        return self._wanted["panel"]

    def inspector_open(self) -> bool:
        """True if the inspector is shown (or opening)."""
        return self._wanted["inspector"]

    def set_panel_visible(self, visible: bool) -> None:
        """Open or close the tool panel."""
        self._set_visible("panel", self.panel, visible, self.panel_width)

    def set_inspector_visible(self, visible: bool) -> None:
        """Show or hide the inspector."""
        self._set_visible("inspector", self.inspector, visible, self.inspector_width)

    # ------------------------------------------------------------------ internals
    def _closing(self, name: str) -> bool:
        anim = self._animations.get(name)
        return bool(anim and anim.state() == QVariantAnimation.State.Running and anim.endValue() == 0)

    def _sizes(self, name: str, width: int) -> list[int]:
        sizes = self.splitter.sizes()
        total = sum(sizes)
        index = 0 if name == "panel" else 2
        sizes[index] = width
        other = 2 if index == 0 else 0
        sizes[1] = max(100, total - sizes[index] - sizes[other])
        return sizes

    def _set_visible(self, name: str, widget: QWidget, visible: bool, width: int) -> None:
        if visible == self._wanted[name] and (widget.isVisible() == visible or not self.isVisible()):
            return
        self._wanted[name] = visible
        anim = self._animations.get(name)
        if anim is not None:
            anim.stop()
        if not self.animate or not self.isVisible():
            widget.setVisible(visible)
            if visible:
                self.splitter.setSizes(self._sizes(name, width))
            return
        index = 0 if name == "panel" else 2
        min_width = widget.minimumWidth()
        widget.setMinimumWidth(0)
        if visible:
            widget.show()
            self.splitter.setSizes(self._sizes(name, 0))
            start, end = 0, width
        else:
            start, end = self.splitter.sizes()[index], 0
        anim = QVariantAnimation(self)
        anim.setDuration(METRICS.motion_panel)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.valueChanged.connect(lambda v, n=name: self.splitter.setSizes(self._sizes(n, int(v))))

        def done() -> None:
            widget.setMinimumWidth(min_width)
            if not visible:
                widget.hide()
            else:
                self.splitter.setSizes(self._sizes(name, width))

        anim.finished.connect(done)
        self._animations[name] = anim
        anim.start()

    def _on_moved(self, pos: int, index: int) -> None:
        sizes = self.splitter.sizes()
        if self.panel.isVisible() and sizes[0] > 0:
            self.panel_width = sizes[0]
        if self.inspector.isVisible() and sizes[2] > 0:
            self.inspector_width = sizes[2]
        self.widthsChanged.emit()

    def finish_animations(self) -> None:
        """Jump to the end of running animations (used before saving and in tests)."""
        for anim in list(self._animations.values()):
            if anim.state() == QVariantAnimation.State.Running:
                anim.setCurrentTime(anim.duration())
                anim.stop()
                anim.finished.emit()


def make_workspace(rail, panel, centre, inspector, parent: Optional[QWidget] = None) -> Workspace:
    """Convenience constructor."""
    return Workspace(rail, panel, centre, inspector, parent)
