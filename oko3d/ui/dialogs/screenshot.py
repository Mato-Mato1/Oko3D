"""Options for File > Save Screenshot."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget


class ScreenshotDialog(QDialog):
    """Asks whether the background of the screenshot should be transparent."""

    def __init__(self, transparent: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Save Screenshot"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        hint = QLabel(self.tr("Saves the 3D view as a PNG image in the size it has on the screen."))
        hint.setWordWrap(True)
        hint.setProperty("role", "secondary")
        layout.addWidget(hint)
        self.transparent_box = QCheckBox(self.tr("Transparent background"))
        self.transparent_box.setToolTip(
            self.tr("Leave out the background, for example to place the picture in a document")
        )
        self.transparent_box.setChecked(transparent)
        layout.addWidget(self.transparent_box)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumWidth(360)

    @property
    def transparent(self) -> bool:
        """True if the background should be left out."""
        return self.transparent_box.isChecked()
