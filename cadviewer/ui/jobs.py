"""Running a :class:`~cadviewer.core.jobs.BackgroundJob` from the user interface."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QWidget

from cadviewer.core.jobs import BackgroundJob, JobState
from cadviewer.ui.i18n import tr_core

log = logging.getLogger(__name__)


class JobRunner(QObject):
    """Starts a job in a child process and turns its messages into Qt signals.

    Signals:
        progress(float, str): fraction (or -1) and translated message.
        event(object): an intermediate result sent by the job.
        finished(object): the job's result.
        failed(str, str): translated message and technical details.
        cancelled(): the user stopped the job.
        ended(): emitted after finished, failed or cancelled.
    """

    progress = Signal(float, str)
    event = Signal(object)
    finished = Signal(object)
    failed = Signal(str, str)
    cancelled = Signal()
    ended = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.job: Optional[BackgroundJob] = None
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)

    @property
    def running(self) -> bool:
        """True while a job runs."""
        return self.job is not None and self.job.state == JobState.RUNNING

    def start(self, target: Callable, *args: Any, name: str = "job") -> None:
        """Run ``target(report, *args)`` in a child process (one job at a time)."""
        if self.running:
            raise RuntimeError("A job is already running")
        self.job = BackgroundJob(target, *args, name=name)
        self.progress.emit(-1.0, "")
        self._timer.start()

    def cancel(self) -> None:
        """Stop the running job."""
        if self.running:
            self.job.cancel()
            self._timer.stop()
            self.cancelled.emit()
            self.ended.emit()

    def _poll(self) -> None:
        job = self.job
        if job is None:
            self._timer.stop()
            return
        job.poll()
        for payload in job.take_events():
            self.event.emit(payload)
        if job.state == JobState.RUNNING:
            self.progress.emit(job.fraction, tr_core(job.message))
            return
        self._timer.stop()
        if job.state == JobState.DONE:
            try:
                result = job.result()
            except Exception as exc:  # noqa: BLE001 - a broken result must not crash the program
                log.exception("Reading the job result failed")
                self.failed.emit(str(exc), "")
            else:
                self.finished.emit(result)
        elif job.state == JobState.FAILED:
            log.warning("Job failed: %s\n%s", job.error, job.error_details)
            self.failed.emit(tr_core(job.error), job.error_details)
        self.ended.emit()

    def wait(self, timeout_ms: int = 60000) -> None:
        """Block (processing events) until the job ends (tests)."""
        from PySide6.QtCore import QCoreApplication, QElapsedTimer

        clock = QElapsedTimer()
        clock.start()
        while self.running and clock.elapsed() < timeout_ms:
            QCoreApplication.processEvents()
        self._poll()


class JobProgressWidget(QWidget):
    """Status bar item: text, progress bar and Cancel button for a running job."""

    def __init__(self, runner: JobRunner, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.runner = runner
        self.title = title
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        self.label = QLabel(title)
        self.label.setMaximumWidth(360)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(160)
        self.bar.setMaximumHeight(16)
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.cancel = QToolButton()
        self.cancel.setText(self.tr("Cancel"))
        self.cancel.clicked.connect(runner.cancel)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addWidget(self.cancel)
        runner.progress.connect(self.set_progress)

    def set_progress(self, fraction: float, message: str) -> None:
        """Update the bar (fraction < 0 shows a busy indicator)."""
        if fraction < 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(max(0.0, min(1.0, fraction)) * 1000))
        self.label.setText(f"{self.title}: {message}" if message else self.title)
