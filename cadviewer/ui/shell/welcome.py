"""Welcome screen (no file open): a large drop zone and the recent files as cards."""

from __future__ import annotations

import datetime
import hashlib
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from cadviewer.ui.icons import app_pixmap
from cadviewer.ui.theme import METRICS, icon, qcolor
from cadviewer.utils.paths import app_data_dir

THUMB_SIZE = QSize(232, 140)
MAX_CARDS = 8


def thumbnail_dir() -> Path:
    """Folder with the thumbnails of recently opened files."""
    folder = app_data_dir() / "thumbnails"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def thumbnail_path(model: Path | str) -> Path:
    """Where the thumbnail of a model file is stored."""
    key = hashlib.sha1(str(Path(model).resolve()).encode("utf-8")).hexdigest()[:20]
    return thumbnail_dir() / f"{key}.png"


class DropZone(QFrame):
    """Dashed area: "Drop a CAD file here or click to open"."""

    clicked = Signal()

    def __init__(self, formats: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(220)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 28, 24, 28)
        layout.setSpacing(8)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.icon)
        title = QLabel(self.tr("Drop a CAD file here or click to open"))
        title.setProperty("role", "title")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        title.setWordWrap(True)
        layout.addWidget(title)
        fmt = QLabel(formats)
        fmt.setProperty("role", "caption")
        fmt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        fmt.setWordWrap(True)
        layout.addWidget(fmt)
        self.setToolTip(self.tr("Open a file  (Ctrl+O)"))
        self.refresh_icons()

    def set_active(self, active: bool) -> None:
        """Highlight while files are dragged over the window."""
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def refresh_icons(self) -> None:
        """Re-create the icon (after a theme change)."""
        self.icon.setPixmap(icon("open", qcolor("accent").name()).pixmap(QSize(40, 40)))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class RecentCard(QFrame):
    """A recently opened file: thumbnail, name, folder and date."""

    def __init__(self, path: str, owner: "WelcomePage") -> None:
        super().__init__()
        self.path = path
        self.owner = owner
        self.setProperty("card", "true")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(THUMB_SIZE.width() + 16)
        self.setToolTip(path)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 10)
        layout.setSpacing(2)
        thumb = QLabel()
        thumb.setObjectName("Thumbnail")
        thumb.setFixedSize(THUMB_SIZE)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = thumbnail_path(path)
        pix = QPixmap(str(image)) if image.is_file() else QPixmap()
        if not pix.isNull():
            thumb.setPixmap(
                pix.scaled(
                    THUMB_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            thumb.setPixmap(icon("part", qcolor("text_disabled").name()).pixmap(QSize(36, 36)))
        layout.addWidget(thumb)
        layout.addSpacing(6)
        p = Path(path)
        name = QLabel(p.name)
        name.setProperty("role", "emphasis")
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(name)
        try:
            when = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
        except OSError:
            when = ""
        info = QLabel(f"{p.suffix.lstrip('.').upper()} · {when}" if when else p.suffix.lstrip(".").upper())
        info.setProperty("role", "caption")
        layout.addWidget(info)
        folder = QLabel(str(p.parent))
        folder.setProperty("role", "caption")
        folder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(folder)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.owner.openRequested.emit(self.path)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt name
        menu = QMenu(self)
        menu.addAction(
            QCoreApplication.translate("WelcomePage", "Open"),
            lambda: self.owner.openRequested.emit(self.path),
        )
        menu.addAction(
            QCoreApplication.translate("WelcomePage", "Remove from List"),
            lambda: self.owner.removeRequested.emit(self.path),
        )
        menu.exec(event.globalPos())


class WelcomePage(QScrollArea):
    """Shown when no file is open.

    Signals:
        openDialogRequested(): the drop zone was clicked.
        openRequested(str): a recent file was clicked.
        removeRequested(str): remove a file from the recent list.
        clearRequested(): clear the recent list.
    """

    openDialogRequested = Signal()
    openRequested = Signal(str)
    removeRequested = Signal(str)
    clearRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Welcome")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("WelcomeBody")
        self.setWidget(body)
        outer = QHBoxLayout(body)
        outer.addStretch(1)
        column = QVBoxLayout()
        column.setSpacing(METRICS.space_l)
        column.setContentsMargins(0, 48, 0, 32)
        outer.addLayout(column, 6)
        outer.addStretch(1)

        head = QHBoxLayout()
        head.setSpacing(12)
        logo = QLabel()
        pix = app_pixmap(48)
        if not pix.isNull():
            logo.setPixmap(pix)
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        from cadviewer.app_info import APP_NAME

        name = QLabel(APP_NAME)
        name.setProperty("role", "value")
        titles.addWidget(name)
        tagline = QLabel(self.tr("Open, inspect, measure and compare 3D CAD models."))
        tagline.setProperty("role", "secondary")
        titles.addWidget(tagline)
        head.addLayout(titles, 1)
        column.addLayout(head)

        self.drop = DropZone(self.tr("STEP · IGES · BREP · STL · OBJ · PLY · 3MF · glTF/GLB · OFF · DXF"))
        self.drop.clicked.connect(self.openDialogRequested)
        column.addWidget(self.drop)

        recent_head = QHBoxLayout()
        self.recent_label = QLabel(self.tr("Recent files").upper())
        self.recent_label.setProperty("role", "section")
        recent_head.addWidget(self.recent_label, 1)
        self.clear_button = QPushButton(self.tr("Clear List"))
        self.clear_button.setProperty("flat", "true")
        self.clear_button.clicked.connect(self.clearRequested)
        recent_head.addWidget(self.clear_button)
        column.addLayout(recent_head)
        self.grid_holder = QWidget()
        self.grid = QGridLayout(self.grid_holder)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(METRICS.space_m)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        column.addWidget(self.grid_holder)
        column.addStretch(1)
        self.cards: list[RecentCard] = []
        self._files: list[str] = []

    def set_recent(self, files: list[str]) -> None:
        """Show these recent files as cards."""
        self._files = list(files[:MAX_CARDS])
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()  # a card may still be handling the click that changed the list
        self.cards = [RecentCard(f, self) for f in self._files]
        self._layout_cards()
        has = bool(self.cards)
        self.recent_label.setVisible(has)
        self.clear_button.setVisible(has)
        self.grid_holder.setVisible(has)

    def _layout_cards(self) -> None:
        for card in self.cards:
            self.grid.removeWidget(card)
        width = max(1, self.drop.width() or self.viewport().width() * 6 // 8)
        per_row = max(1, (width + METRICS.space_m) // (THUMB_SIZE.width() + 16 + METRICS.space_m))
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // per_row, i % per_row)
            card.show()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._layout_cards()

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.drop.refresh_icons()
        self.set_recent(self._files)
