"""One tab of the main window: a 3D view with one or more loaded models."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from cadviewer.core.model import ModelDocument
from cadviewer.ui.scene import Scene
from cadviewer.ui.viewer import ViewerWidget


class DocumentTab(QWidget):
    """A tab showing a scene of one or more models.

    Signals:
        documentsChanged: emitted after a model was added or removed.
    """

    documentsChanged = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.viewer = ViewerWidget(self)
        self.scene = Scene(self.viewer, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewer)

    @property
    def documents(self) -> list[ModelDocument]:
        """Models shown in this tab."""
        return self.scene.documents

    def add_document(self, document: ModelDocument) -> None:
        """Add a model to this tab's scene."""
        self.scene.add_document(document)
        self.documentsChanged.emit()

    def title(self) -> str:
        """Tab title: the first file name, plus the number of further models."""
        if not self.documents:
            return self.tr("Loading…")
        name = self.documents[0].name
        if len(self.documents) > 1:
            name += f" (+{len(self.documents) - 1})"
        return name

    def tooltip(self) -> str:
        """Full paths of all models in the tab."""
        return "\n".join(str(d.path) for d in self.documents)

    def shutdown(self) -> None:
        """Release viewer resources before closing."""
        self.viewer.shutdown()
