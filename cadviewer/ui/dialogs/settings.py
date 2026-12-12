"""Settings dialog: theme, language, mouse, units, display and import quality."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.units import DISPLAY_UNITS
from cadviewer.ui.i18n import LANGUAGES, translate
from cadviewer.ui.theme import icon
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
        self.resize(640, 400)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 16)
        body = QHBoxLayout()
        body.setSpacing(0)
        self.categories = QListWidget()
        self.categories.setObjectName("SettingsCategories")
        self.categories.setFixedWidth(180)
        self.categories.setIconSize(QSize(18, 18))
        self.pages = QStackedWidget()
        body.addWidget(self.categories)
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)
        self.categories.currentRowChanged.connect(self.pages.setCurrentIndex)

        def page(title: str, role: str) -> QFormLayout:
            widget = QWidget()
            column = QVBoxLayout(widget)
            column.setContentsMargins(24, 20, 24, 8)
            column.setSpacing(16)
            heading = QLabel(title)
            heading.setProperty("role", "title")
            column.addWidget(heading)
            form = QFormLayout()
            form.setHorizontalSpacing(16)
            form.setVerticalSpacing(12)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            column.addLayout(form)
            column.addStretch(1)
            self.pages.addWidget(widget)
            QListWidgetItem(icon(role), title, self.categories)
            return form

        form = page(self.tr("General"), "settings")
        self.theme = _combo(
            [
                ("system", self.tr("Follow the operating system")),
                ("light", self.tr("Light")),
                ("dark", self.tr("Dark")),
            ],
            settings.get("ui/theme"),
        )
        form.addRow(self.tr("Theme:"), self.theme)
        self.language = _combo(
            [("system", self.tr("Follow the operating system")), *LANGUAGES], settings.get("ui/language")
        )
        self.language.setToolTip(self.tr("Takes effect after restarting the program."))
        form.addRow(self.tr("Language:"), self.language)

        form = page(self.tr("3D view"), "display-shaded")
        self.mouse = _combo(
            [(key, translate("MousePresets", text)) for key, (text, _) in MOUSE_PRESETS.items()],
            settings.get("view/mouse_preset"),
        )
        form.addRow(self.tr("Mouse buttons:"), self.mouse)
        self.projection = _combo(
            [("orthographic", self.tr("Orthographic")), ("perspective", self.tr("Perspective"))],
            settings.get("view/default_projection"),
        )
        form.addRow(self.tr("Projection for new tabs:"), self.projection)
        names = {
            "shaded": self.tr("Shaded"),
            "shaded_edges": self.tr("Shaded with edges"),
            "wireframe": self.tr("Wireframe"),
            "transparent": self.tr("Transparent"),
        }
        self.display_mode = _combo([(m, names[m]) for m in DISPLAY_MODES], settings.get("view/display_mode"))
        form.addRow(self.tr("Display mode:"), self.display_mode)

        form = page(self.tr("Units"), "measure")
        unit_names = {
            "mm": self.tr("Millimetres (mm)"),
            "cm": self.tr("Centimetres (cm)"),
            "m": self.tr("Metres (m)"),
            "in": self.tr("Inches (in)"),
        }
        self.unit = _combo([(u, unit_names[u]) for u in DISPLAY_UNITS], settings.get("units/length"))
        form.addRow(self.tr("Length unit:"), self.unit)
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 6)
        self.decimals.setValue(int(settings.get("units/decimals")))
        form.addRow(self.tr("Decimal places:"), self.decimals)

        form = page(self.tr("Import"), "open")
        self.tessellation = _combo(
            [
                ("coarse", self.tr("Coarse (fastest)")),
                ("normal", self.tr("Normal")),
                ("fine", self.tr("Fine (smoothest)")),
            ],
            settings.get("import/tessellation_quality"),
        )
        self.tessellation.setToolTip(
            self.tr(
                "How finely curved surfaces of STEP/IGES/BREP models are divided into triangles "
                "for display. Applies to files opened afterwards."
            )
        )
        form.addRow(self.tr("Display quality:"), self.tessellation)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", "true")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.setContentsMargins(24, 0, 24, 0)
        outer.addWidget(buttons)
        self.categories.setCurrentRow(0)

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
