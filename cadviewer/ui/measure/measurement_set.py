"""The measurements of one tab and their 3D presentations."""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtCore import QObject, Signal

from cadviewer.core.measure import Measurement
from cadviewer.ui.measure.presentation import MeasurementPresentation
from cadviewer.ui.viewer import ViewerWidget


class MeasurementSet(QObject):
    """List of measurements shown in one tab.

    Signals:
        changed: the list or a measurement changed (the panel refreshes).
    """

    changed = Signal()

    def __init__(self, viewer: ViewerWidget, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer
        self.items: list[Measurement] = []
        self._presentations: dict[str, MeasurementPresentation] = {}
        self.unit = "mm"
        self.decimals = 3
        self._counter: dict[str, int] = {}

    def next_name(self, prefix: str) -> str:
        """Default name such as "D1", "D2" for a new measurement."""
        n = self._counter.get(prefix, 0) + 1
        self._counter[prefix] = n
        return f"{prefix}{n}"

    def add(self, m: Measurement) -> None:
        """Add a measurement and show it."""
        self.items.append(m)
        pres = MeasurementPresentation(self.viewer, m)
        self._presentations[m.uid] = pres
        pres.build(self.unit, self.decimals)
        self.changed.emit()

    def restore(self, items: list[Measurement]) -> None:
        """Show measurements read from a sidecar file (replaces the current list).

        Name counters continue after the highest restored number, so a new
        distance after "D3" is called "D4".
        """
        for pres in self._presentations.values():
            pres.remove()
        self._presentations.clear()
        self.items = []
        self._counter.clear()
        for m in items:
            self.items.append(m)
            pres = MeasurementPresentation(self.viewer, m)
            self._presentations[m.uid] = pres
            pres.build(self.unit, self.decimals)
            if not m.visible:
                pres.set_visible(False)
            match = re.fullmatch(r"(\D+)(\d+)", m.name)
            if match:
                prefix, n = match.group(1), int(match.group(2))
                self._counter[prefix] = max(self._counter.get(prefix, 0), n)
        self.changed.emit()

    def get(self, uid: str) -> Optional[Measurement]:
        """Measurement by id."""
        return next((m for m in self.items if m.uid == uid), None)

    def remove(self, uid: str) -> None:
        """Delete a measurement."""
        m = self.get(uid)
        if m is None:
            return
        self.items.remove(m)
        pres = self._presentations.pop(uid, None)
        if pres is not None:
            pres.remove()
        self.changed.emit()

    def clear(self) -> None:
        """Delete all measurements."""
        for pres in self._presentations.values():
            pres.remove()
        self._presentations.clear()
        self.items.clear()
        self._counter.clear()
        self.changed.emit()

    def rename(self, uid: str, name: str) -> None:
        """Change the name shown in the list and on the label."""
        m = self.get(uid)
        if m is not None and m.name != name:
            m.name = name
            self._presentations[uid].build(self.unit, self.decimals)
            self.changed.emit()

    def set_visible(self, uid: str, visible: bool) -> None:
        """Show or hide a measurement in the 3D view."""
        m = self.get(uid)
        if m is not None and m.visible != visible:
            m.visible = visible
            self._presentations[uid].set_visible(visible)
            self.changed.emit()

    def set_units(self, unit: str, decimals: int) -> None:
        """Display unit and decimals of the labels."""
        if (unit, decimals) == (self.unit, self.decimals):
            return
        self.unit, self.decimals = unit, decimals
        for pres in self._presentations.values():
            pres.build(unit, decimals)
        self.changed.emit()
