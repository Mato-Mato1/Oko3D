"""Help > Keyboard shortcuts: a table generated from the window's actions."""

from __future__ import annotations

from typing import Iterable, Optional

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.i18n import QT_TRANSLATE_NOOP

# Shortcuts handled directly by the viewer (not QActions).
EXTRA_SHORTCUTS: list[tuple[str, str]] = [
    (
        QT_TRANSLATE_NOOP("ShortcutsDialog", "Double-click on model"),
        QT_TRANSLATE_NOOP("ShortcutsDialog", "Set rotation centre"),
    ),
    (
        QT_TRANSLATE_NOOP("ShortcutsDialog", "Mouse wheel"),
        QT_TRANSLATE_NOOP("ShortcutsDialog", "Zoom at cursor"),
    ),
]


class ShortcutsDialog(QDialog):
    """Lists every action that has a keyboard shortcut."""

    def __init__(self, actions: Iterable[QAction], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Keyboard Shortcuts"))
        rows: list[tuple[str, str]] = []
        seen = set()
        for action in actions:
            seq = action.shortcut()
            if seq.isEmpty():
                continue
            key = seq.toString(QKeySequence.SequenceFormat.NativeText)
            name = action.text().replace("&", "").rstrip("…").strip()
            if (key, name) in seen:
                continue
            seen.add((key, name))
            rows.append((key, name))
        rows.sort(key=lambda r: r[1].lower())
        rows += [(self.tr(k), self.tr(v)) for k, v in EXTRA_SHORTCUTS]

        table = QTableWidget(len(rows), 2)
        table.setHorizontalHeaderLabels([self.tr("Shortcut"), self.tr("Command")])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i, (key, name) in enumerate(rows):
            table.setItem(i, 0, QTableWidgetItem(key))
            table.setItem(i, 1, QTableWidgetItem(name))
        layout = QVBoxLayout(self)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(460, 520)
