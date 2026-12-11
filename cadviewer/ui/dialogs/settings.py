"""Settings dialog: theme, language, mouse, units, display and import quality."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.units import DISPLAY_UNITS
from cadviewer.ui.viewer import DISPLAY_MODES, MOUSE_PRESETS
from cadviewer.utils.settings import Settings


def _combo(items: list[tuple[str, str]], current: str) -> QComboBox:
    combo = QComboBox()
    for value, text in items:
        combo.addItem(text, value)
    index = combo.findData(current)
    combo.setCurrentIndex(max(index, 0))
    return combo


class SettingsDialog(QDialog):
    """Edits :class:`Settings`. Values are written when the user presses OK."""

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(self.tr("Settings"))
        tr = self.tr
        layout = QVBoxLayout(self)

        general = QGroupBox(tr("General"))
        form = QFormLayout(general)
        self.theme = _combo(
            [("system", tr("Follow the operating system")), ("light", tr("Light")), ("dark", tr("Dark"))],
            settings.get("ui/theme"),
        )
        form.addRow(tr("Theme:"), self.theme)
        self.language = _combo([("en", "English")], settings.get("ui/language"))
        self.language.setToolTip(tr("More languages can be added with Qt translation files."))
        form.addRow(tr("Language:"), self.language)
        layout.addWidget(general)

        view = QGroupBox(tr("3D view"))
        form = QFormLayout(view)
        self.mouse = _combo(
            [(key, text) for key, (text, _) in MOUSE_PRESETS.items()], settings.get("view/mouse_preset")
        )
        form.addRow(tr("Mouse buttons:"), self.mouse)
        self.projection = _combo(
            [("orthographic", tr("Orthographic")), ("perspective", tr("Perspective"))],
            settings.get("view/default_projection"),
        )
        form.addRow(tr("Projection for new tabs:"), self.projection)
        names = {
            "shaded": tr("Shaded"),
            "shaded_edges": tr("Shaded with edges"),
            "wireframe": tr("Wireframe"),
            "transparent": tr("Transparent"),
        }
        self.display_mode = _combo([(m, names[m]) for m in DISPLAY_MODES], settings.get("view/display_mode"))
        form.addRow(tr("Display mode:"), self.display_mode)
        layout.addWidget(view)

        units = QGroupBox(tr("Units"))
        form = QFormLayout(units)
        unit_names = {
            "mm": tr("Millimetres (mm)"),
            "cm": tr("Centimetres (cm)"),
            "m": tr("Metres (m)"),
            "in": tr("Inches (in)"),
        }
        self.unit = _combo([(u, unit_names[u]) for u in DISPLAY_UNITS], settings.get("units/length"))
        form.addRow(tr("Length unit:"), self.unit)
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 6)
        self.decimals.setValue(int(settings.get("units/decimals")))
        form.addRow(tr("Decimal places:"), self.decimals)
        layout.addWidget(units)

        quality = QGroupBox(tr("Import"))
        form = QFormLayout(quality)
        self.tessellation = _combo(
            [("coarse", tr("Coarse (fastest)")), ("normal", tr("Normal")), ("fine", tr("Fine (smoothest)"))],
            settings.get("import/tessellation_quality"),
        )
        self.tessellation.setToolTip(
            tr(
                "How finely curved surfaces of STEP/IGES/BREP models are divided into triangles "
                "for display. Applies to files opened afterwards."
            )
        )
        form.addRow(tr("Display quality:"), self.tessellation)
        layout.addWidget(quality)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        s = self.settings
        s.set("ui/theme", self.theme.currentData())
        s.set("ui/language", self.language.currentData())
        s.set("view/mouse_preset", self.mouse.currentData())
        s.set("view/default_projection", self.projection.currentData())
        s.set("view/display_mode", self.display_mode.currentData())
        s.set("units/length", self.unit.currentData())
        s.set("units/decimals", self.decimals.value())
        s.set("import/tessellation_quality", self.tessellation.currentData())
        s.sync()
        self.accept()
