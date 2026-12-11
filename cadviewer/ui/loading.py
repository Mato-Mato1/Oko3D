"""Background loading of files with progress display and cancel support."""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QWidget

from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import ImportOptions
from cadviewer.core.io.worker import ImportJob, JobState
from cadviewer.ui.i18n import tr_core

log = logging.getLogger(__name__)
_ids = itertools.count(1)


@dataclass
class LoadRequest:
    """A file being loaded.

    Attributes:
        path: File to load.
        target: Opaque object telling the requester where the result goes
            (e.g. the tab to add the model to), or None for a new tab.
    """

    path: Path
    target: Any = None
    id: int = field(default_factory=lambda: next(_ids))
    job: Optional[ImportJob] = None


class LoadController(QObject):
    """Starts :class:`ImportJob` processes and reports their progress as Qt signals."""

    progress = Signal(object, float, str)  # request, fraction (-1 = unknown), message
    finished = Signal(object, object)  # request, ModelDocument
    failed = Signal(object, str, str)  # request, message, technical details
    cancelled = Signal(object)  # request

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._requests: dict[int, LoadRequest] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._poll)

    def load(self, path: Path, options: ImportOptions, target: Any = None) -> LoadRequest:
        """Start loading ``path`` in the background."""
        request = LoadRequest(path=Path(path), target=target)
        log.info("Loading %s", request.path)
        request.job = ImportJob(request.path, options)
        self._requests[request.id] = request
        self._timer.start()
        self.progress.emit(request, -1.0, request.job.message)
        return request

    def cancel(self, request: LoadRequest) -> None:
        """Stop a running load."""
        if request.id in self._requests and request.job is not None:
            request.job.cancel()
            del self._requests[request.id]
            log.info("Cancelled loading %s", request.path)
            self.cancelled.emit(request)

    def cancel_all(self) -> None:
        """Stop all running loads (used when the window closes)."""
        for request in list(self._requests.values()):
            self.cancel(request)

    @property
    def active(self) -> list[LoadRequest]:
        """Loads still running."""
        return list(self._requests.values())

    def _poll(self) -> None:
        for request in list(self._requests.values()):
            job = request.job
            assert job is not None
            job.poll()
            if job.state == JobState.RUNNING:
                self.progress.emit(request, job.fraction, job.message)
                continue
            del self._requests[request.id]
            if job.state == JobState.DONE:
                try:
                    doc = job.result()
                except Exception as exc:  # noqa: BLE001
                    log.exception("Could not read import result")
                    self.failed.emit(
                        request,
                        Text(
                            QT_TRANSLATE_NOOP("core", "The model could not be transferred: {details}"),
                            details=str(exc),
                        ),
                        "",
                    )
                    continue
                log.info("Loaded %s", request.path)
                self.finished.emit(request, doc)
            elif job.state == JobState.FAILED:
                log.error("Loading %s failed: %s\n%s", request.path, job.error, job.error_details)
                self.failed.emit(request, job.error, job.error_details)
        if not self._requests:
            self._timer.stop()


class LoadProgressWidget(QWidget):
    """Status bar item: file name, progress bar and Cancel button for one load."""

    cancelRequested = Signal(object)

    def __init__(self, request: LoadRequest, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.request = request
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        self.label = QLabel(self.tr("Opening %1").replace("%1", request.path.name))
        self.label.setMaximumWidth(360)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(160)
        self.bar.setMaximumHeight(16)
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.cancel = QToolButton()
        self.cancel.setText(self.tr("Cancel"))
        self.cancel.setToolTip(self.tr("Stop loading this file"))
        self.cancel.clicked.connect(lambda: self.cancelRequested.emit(self.request))
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addWidget(self.cancel)

    def set_progress(self, fraction: float, message: str) -> None:
        """Update the bar (fraction < 0 shows a busy indicator)."""
        if fraction < 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(max(0.0, min(1.0, fraction)) * 1000))
        self.label.setText(f"{self.request.path.name}: {tr_core(message)}")
        self.label.setToolTip(str(self.request.path))
