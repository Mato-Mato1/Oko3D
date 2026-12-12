"""Long operations in a separate process (interference check, export, batch conversion).

OpenCASCADE algorithms cannot be interrupted once started, and Python threads would
hold the interpreter lock while they run. A child process keeps the user interface
responsive, can be stopped at once with Cancel, and a crash inside an algorithm
cannot close the program.

A job runs a module-level function ``target(report, *args)`` in the child. The
function calls ``report.progress(fraction, message)`` and may send intermediate
results with ``report.event(payload)`` (e.g. one per converted file). Its return
value is the job's result. Arguments, events and the result are pickled
(OpenCASCADE shapes can be pickled).
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import os
import pickle
import queue as queue_mod
import tempfile
import time
import traceback
from enum import Enum
from typing import Any, Callable, Optional

from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text

log = logging.getLogger(__name__)


class JobState(str, Enum):
    """State of a :class:`BackgroundJob`."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobError(Exception):
    """An expected failure inside a job; its message is shown to the user."""


class Reporter:
    """Passed to the job function in the child process."""

    def __init__(self, messages) -> None:
        self._messages = messages
        self._last = (0.0, "")

    def progress(self, fraction: float, message: str = "") -> None:
        """Report progress (fraction 0..1, or -1 if unknown). Rate-limited."""
        now = time.monotonic()
        if message != self._last[1] or now - self._last[0] > 0.1:
            self._last = (now, message)
            self._messages.put(("progress", float(fraction), message))

    def event(self, payload: Any) -> None:
        """Send an intermediate result to the parent."""
        self._messages.put(("event", payload, ""))


class _InlineReporter(Reporter):
    """Reporter for running a job function in the current process (tests, scripts)."""

    def __init__(self, on_progress=None, on_event=None) -> None:
        self._on_progress = on_progress
        self._on_event = on_event

    def progress(self, fraction: float, message: str = "") -> None:
        if self._on_progress:
            self._on_progress(fraction, message)

    def event(self, payload: Any) -> None:
        if self._on_event:
            self._on_event(payload)


def run_inline(target: Callable, *args, on_progress=None, on_event=None) -> Any:
    """Run a job function directly in this process."""
    return target(_InlineReporter(on_progress, on_event), *args)


def _child_main(target: Callable, args: tuple, result_path: str, messages) -> None:
    report = Reporter(messages)
    try:
        result = target(report, *args)
        with open(result_path, "wb") as fh:
            pickle.dump(result, fh, protocol=pickle.HIGHEST_PROTOCOL)
        messages.put(("done", result_path, ""))
    except JobError as exc:
        message = exc.args[0] if exc.args else str(exc)
        messages.put(("error", message, traceback.format_exc()))
    except MemoryError:
        messages.put(("error", Text(QT_TRANSLATE_NOOP("core", "Not enough memory.")), traceback.format_exc()))
    except Exception as exc:  # noqa: BLE001 - everything must be reported to the parent
        messages.put(
            (
                "error",
                Text(QT_TRANSLATE_NOOP("core", "An unexpected error occurred: {details}"), details=str(exc)),
                traceback.format_exc(),
            )
        )


class BackgroundJob:
    """A job function running in a child process. Poll it regularly (e.g. with a timer).

    After :meth:`poll`: read :attr:`state`, :attr:`fraction`, :attr:`message`,
    :meth:`take_events`, :attr:`error` and :meth:`result`.
    """

    def __init__(self, target: Callable, *args: Any, name: str = "job") -> None:
        self.state = JobState.RUNNING
        self.fraction = -1.0
        self.message = ""
        self.error = ""
        self.error_details = ""
        self._events: list[Any] = []
        self._result: Any = None
        self._has_result = False
        self._result_path = ""
        ctx = mp.get_context("spawn")
        self._queue = ctx.Queue()
        fd, tmp = tempfile.mkstemp(prefix="cadviewer_job_", suffix=".pickle")
        os.close(fd)
        self._tmp = tmp
        self._process = ctx.Process(
            target=_child_main, args=(target, args, tmp, self._queue), daemon=True, name=name
        )
        self._process.start()
        self.started = time.monotonic()

    def _handle(self, kind: str, a: Any, b: Any) -> None:
        if kind == "progress":
            self.fraction, self.message = a, b
        elif kind == "event":
            self._events.append(a)
        elif kind == "done":
            self._result_path, self.state = a, JobState.DONE
        elif kind == "error":
            self.error, self.error_details, self.state = a, b, JobState.FAILED

    def poll(self) -> None:
        """Read all pending messages from the child."""
        if self.state != JobState.RUNNING:
            return
        while self.state == JobState.RUNNING:
            try:
                kind, a, b = self._queue.get_nowait()
            except (queue_mod.Empty, EOFError, OSError):
                break
            self._handle(kind, a, b)
        if self.state == JobState.RUNNING and not self._process.is_alive():
            try:  # the last messages may still be in the pipe
                while self.state == JobState.RUNNING:
                    kind, a, b = self._queue.get(timeout=0.5)
                    self._handle(kind, a, b)
            except Exception:
                pass
            if self.state == JobState.RUNNING:
                code = self._process.exitcode
                self.error = Text(
                    QT_TRANSLATE_NOOP("core", "The operation stopped unexpectedly (exit code {code})."),
                    code=code,
                )
                self.error_details = f"Job process exit code: {code}"
                self.state = JobState.FAILED
        if self.state != JobState.RUNNING:
            self._process.join(timeout=2)

    def take_events(self) -> list[Any]:
        """Intermediate results received since the last call."""
        events, self._events = self._events, []
        return events

    def wait(self, timeout: Optional[float] = None) -> JobState:
        """Block until the job finishes (tests and scripts)."""
        end = None if timeout is None else time.monotonic() + timeout
        while self.state == JobState.RUNNING:
            self.poll()
            if end is not None and time.monotonic() > end:
                break
            time.sleep(0.05)
        return self.state

    def result(self) -> Any:
        """The job function's return value. Only valid when :attr:`state` is DONE."""
        if not self._has_result:
            if self.state != JobState.DONE:
                raise RuntimeError("Job has no result")
            with open(self._result_path, "rb") as fh:
                self._result = pickle.load(fh)
            self._has_result = True
            self._cleanup()
        return self._result

    def cancel(self) -> None:
        """Stop the job immediately."""
        if self.state == JobState.RUNNING:
            self.state = JobState.CANCELLED
            try:
                self._process.terminate()
                self._process.join(timeout=3)
                if self._process.is_alive():
                    self._process.kill()
            except Exception:  # pragma: no cover
                log.exception("Could not stop job process")
        self._cleanup()

    def _cleanup(self) -> None:
        try:
            os.remove(self._tmp)
        except OSError:
            pass
        try:
            self._queue.close()
        except Exception:
            pass
