"""File > Export and File > Batch Conversion dialogs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.core.io.base import Exporter, ImportOptions, exporters
from cadviewer.core.io.export import (
    QUALITY,
    BatchItem,
    BatchSummary,
    ExportOptions,
    batch_convert,
    find_model_files,
    why_not,
)
from cadviewer.core.model import ModelKind
from cadviewer.ui.i18n import tr_core
from cadviewer.ui.jobs import JobRunner

log = logging.getLogger(__name__)

MESH_EXTENSIONS = (".stl", ".obj", ".ply", ".3mf", ".gltf", ".glb")


def _unit_names(widget: QWidget) -> dict[str, str]:
    return {
        "mm": widget.tr("Millimetres (mm)"),
        "cm": widget.tr("Centimetres (cm)"),
        "m": widget.tr("Metres (m)"),
        "in": widget.tr("Inches (in)"),
    }


class ExportSettingsBox(QGroupBox):
    """Unit, mesh quality and STL type (shared by both dialogs)."""

    def __init__(self, settings, parent: Optional[QWidget] = None) -> None:
        super().__init__(self.tr("Settings"), parent)
        self.settings = settings
        form = QFormLayout(self)
        self.unit = QComboBox()
        for key, text in _unit_names(self).items():
            self.unit.addItem(text, key)
        self.unit.setToolTip(self.tr("Length unit of the written file"))
        self.quality = QComboBox()
        names = {
            "coarse": self.tr("Coarse (small file)"),
            "medium": self.tr("Medium"),
            "fine": self.tr("Fine (large file)"),
        }
        for key in QUALITY:
            self.quality.addItem(names[key], key)
        self.quality.setToolTip(
            self.tr("How finely curved surfaces are divided into triangles (mesh formats)")
        )
        self.stl_ascii = QCheckBox(self.tr("Write STL as text (ASCII) instead of binary"))
        self.stl_ascii.setToolTip(self.tr("Text files are larger but can be read by any program"))
        form.addRow(self.tr("Units:"), self.unit)
        form.addRow(self.tr("Mesh quality:"), self.quality)
        form.addRow("", self.stl_ascii)
        self.unit.setCurrentIndex(max(0, self.unit.findData(settings.get("export/unit", "mm"))))
        self.quality.setCurrentIndex(max(0, self.quality.findData(settings.get("export/quality", "medium"))))
        self.stl_ascii.setChecked(settings.get("export/stl_ascii", False) in (True, "true", "1"))

    def update_for(self, extension: str) -> None:
        """Enable only the settings that apply to a format."""
        is_mesh = extension in MESH_EXTENSIONS
        self.quality.setEnabled(is_mesh)
        self.stl_ascii.setEnabled(extension == ".stl")

    def options(self) -> ExportOptions:
        """The chosen settings (also remembered for next time)."""
        unit, quality = self.unit.currentData(), self.quality.currentData()
        self.settings.set("export/unit", unit)
        self.settings.set("export/quality", quality)
        self.settings.set("export/stl_ascii", self.stl_ascii.isChecked())
        return ExportOptions(
            unit=unit, linear_deflection=QUALITY[quality], stl_ascii=self.stl_ascii.isChecked()
        )


def _format_label(exporter: Exporter) -> str:
    return f"{exporter.format_name} ({', '.join(exporter.extensions)})"


class ExportDialog(QDialog):
    """Choose what to export, the format and the settings.

    After ``exec()`` returns Accepted, read :attr:`document_index`, :attr:`selected_only`,
    :attr:`exporter` and :meth:`options`; the main window then asks for the file name.
    """

    def __init__(self, documents, has_selection: bool, settings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Export"))
        self.documents = documents
        self.settings = settings
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.document = QComboBox()
        for doc in documents:
            self.document.addItem(doc.path.name)
        self.document.setVisible(len(documents) > 1)
        if len(documents) > 1:
            form.addRow(self.tr("Model:"), self.document)
        scope = QHBoxLayout()
        self.whole = QRadioButton(self.tr("Whole model"))
        self.selection = QRadioButton(self.tr("Selected parts only"))
        self.whole.setChecked(True)
        self.selection.setEnabled(has_selection)
        if not has_selection:
            self.selection.setToolTip(self.tr("Select parts in the model tree or the 3D view first"))
        scope.addWidget(self.whole)
        scope.addWidget(self.selection)
        scope.addStretch(1)
        form.addRow(self.tr("Export:"), scope)
        self.format = QComboBox()
        for exp in exporters():
            self.format.addItem(_format_label(exp), exp)
        last = settings.get("export/format", ".step")
        for i in range(self.format.count()):
            if last in self.format.itemData(i).extensions:
                self.format.setCurrentIndex(i)
        form.addRow(self.tr("Format:"), self.format)
        layout.addLayout(form)
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.explanation.setStyleSheet("color: #c0392b;")
        layout.addWidget(self.explanation)
        self.box = ExportSettingsBox(settings)
        layout.addWidget(self.box)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr("Export…"))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", "true")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.format.currentIndexChanged.connect(self._update)
        self.document.currentIndexChanged.connect(self._update)
        self._update()

    @property
    def document_index(self) -> int:
        """Index of the model to export."""
        return max(self.document.currentIndex(), 0)

    @property
    def selected_only(self) -> bool:
        """True to export only the selected parts."""
        return self.selection.isChecked()

    @property
    def exporter(self) -> Exporter:
        """The chosen format."""
        return self.format.currentData()

    def _update(self) -> None:
        kind = self.documents[self.document_index].kind
        reason = tr_core(why_not(self.exporter, kind))
        self.explanation.setText(reason)
        self.explanation.setVisible(bool(reason))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not reason)
        self.box.update_for(self.exporter.extensions[0])
        if kind == ModelKind.MESH:
            self.box.quality.setEnabled(False)  # meshes are written as they are

    def options(self) -> ExportOptions:
        """The chosen settings."""
        self.settings.set("export/format", self.exporter.extensions[0])
        return self.box.options()


class BatchDialog(QDialog):
    """Convert all model files in a folder to one format, in the background."""

    def __init__(
        self, settings, import_options: Optional[ImportOptions] = None, parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Batch Conversion"))
        self.resize(720, 560)
        self.settings = settings
        self.import_options = import_options
        self.runner = JobRunner(self)
        self.runner.progress.connect(self._progress)
        self.runner.event.connect(self._item_done)
        self.runner.finished.connect(self._finished)
        self.runner.failed.connect(self._failed)
        self.runner.cancelled.connect(self._cancelled)
        self.runner.ended.connect(self._update_buttons)
        self.summary_result: Optional[BatchSummary] = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.input = QLineEdit(settings.get("batch/input", ""))
        browse_in = QPushButton(self.tr("Browse…"))
        browse_in.clicked.connect(lambda: self._browse(self.input))
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(browse_in)
        form.addRow(self.tr("Folder with models:"), row)
        self.recursive = QCheckBox(self.tr("Include subfolders"))
        form.addRow("", self.recursive)
        self.count = QLabel()
        form.addRow("", self.count)
        self.output = QLineEdit(settings.get("batch/output", ""))
        self.output.setPlaceholderText(self.tr("Same as the input folder"))
        browse_out = QPushButton(self.tr("Browse…"))
        browse_out.clicked.connect(lambda: self._browse(self.output))
        row = QHBoxLayout()
        row.addWidget(self.output, 1)
        row.addWidget(browse_out)
        form.addRow(self.tr("Save converted files in:"), row)
        self.format = QComboBox()
        for exp in exporters():
            self.format.addItem(_format_label(exp), exp)
        last = settings.get("batch/format", ".stl")
        for i in range(self.format.count()):
            if last in self.format.itemData(i).extensions:
                self.format.setCurrentIndex(i)
        form.addRow(self.tr("Convert to:"), self.format)
        layout.addLayout(form)
        note = QLabel(
            self.tr(
                "Mesh files (STL, OBJ, …) cannot be converted to STEP, IGES or BREP; they are "
                "listed as failed. Existing files with the same name in the output folder are replaced; "
                "the input files are never changed."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.box = ExportSettingsBox(settings)
        layout.addWidget(self.box)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.list = QListWidget()
        layout.addWidget(self.bar)
        layout.addWidget(self.status)
        layout.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        self.start_button = QPushButton(self.tr("Start"))
        self.start_button.setProperty("primary", "true")
        self.start_button.clicked.connect(self.start)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.runner.cancel)
        self.close_button = QPushButton(self.tr("Close"))
        self.close_button.clicked.connect(self.close)
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.input.textChanged.connect(self._count_files)
        self.recursive.toggled.connect(self._count_files)
        self.format.currentIndexChanged.connect(lambda: self.box.update_for(self.exporter.extensions[0]))
        self.box.update_for(self.exporter.extensions[0])
        self._count_files()
        self._update_buttons()

    @property
    def exporter(self) -> Exporter:
        """The chosen output format."""
        return self.format.currentData()

    def _browse(self, edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, self.tr("Choose Folder"), edit.text() or str(Path.home())
        )
        if folder:
            edit.setText(folder)

    def files(self) -> list[Path]:
        """Model files that would be converted."""
        folder = Path(self.input.text().strip())
        if not self.input.text().strip() or not folder.is_dir():
            return []
        return find_model_files(folder, self.recursive.isChecked())

    def _count_files(self) -> None:
        text = self.input.text().strip()
        if not text:
            self.count.setText(self.tr("Choose a folder."))
        elif not Path(text).is_dir():
            self.count.setText(self.tr("This folder does not exist."))
        else:
            self.count.setText(self.tr("%1 model file(s) found.").replace("%1", str(len(self.files()))))
        self._update_buttons()

    def _update_buttons(self) -> None:
        running = self.runner.running
        self.start_button.setEnabled(not running and bool(self.files()))
        self.cancel_button.setEnabled(running)
        self.close_button.setEnabled(not running)

    def start(self) -> None:
        """Convert all files in the background."""
        files = self.files()
        if not files or self.runner.running:
            return
        out = self.output.text().strip() or self.input.text().strip()
        self.settings.set("batch/input", self.input.text().strip())
        self.settings.set("batch/output", self.output.text().strip())
        self.settings.set("batch/format", self.exporter.extensions[0])
        self.list.clear()
        self.summary_result = None
        self._done = 0
        self._total = len(files)
        self.bar.setRange(0, len(files))
        self.bar.setValue(0)
        self.runner.start(
            batch_convert,
            [str(f) for f in files],
            out,
            self.exporter.extensions[0],
            self.box.options(),
            self.import_options,
            name="batch",
        )
        self._update_buttons()

    def _progress(self, fraction: float, message: str) -> None:
        if message:
            self.status.setText(message)

    def _item_done(self, item: BatchItem) -> None:
        self._done += 1
        self.bar.setValue(self._done)
        name = Path(item.source).name
        if item.ok:
            row = QListWidgetItem(f"✔  {name}  →  {Path(item.target).name}")
            row.setToolTip(item.target)
        else:
            row = QListWidgetItem(f"✘  {name}: {tr_core(item.error)}")
            row.setForeground(Qt.GlobalColor.red)
            row.setToolTip(tr_core(item.error))
        self.list.addItem(row)
        self.list.scrollToBottom()

    def _finished(self, summary: BatchSummary) -> None:
        self.summary_result = summary
        text = self.tr("Finished: %1 converted, %2 failed.")
        self.status.setText(text.replace("%1", str(summary.succeeded)).replace("%2", str(summary.failed)))

    def _failed(self, message: str, details: str) -> None:
        self.status.setText(self.tr("The conversion stopped: %1").replace("%1", message))

    def _cancelled(self) -> None:
        self.status.setText(
            self.tr("Cancelled after %1 of %2 files.")
            .replace("%1", str(self._done))
            .replace("%2", str(self._total))
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self.runner.running:
            self.runner.cancel()
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc: do not close while converting."""
        if self.runner.running:
            return
        super().reject()
