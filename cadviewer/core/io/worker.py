"""Import files in a separate process so the user interface never freezes.

The OpenCASCADE readers cannot be interrupted safely once they started. Running them
in a child process means Cancel stops the work immediately (the process is
terminated), and a crash inside a reader on a damaged file cannot take the
program down with it.

The child process sends progress messages through a queue and writes the finished
:class:`ModelDocument` to a temporary pickle file, which the parent then loads.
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
from dataclasses import asdict
from enum import Enum
from pathlib import Path
from typing import Optional

from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.io.base import ImportOptions, ModelImportError, load_model
from cadviewer.core.model import ModelDocument

log = logging.getLogger(__name__)


class JobState(str, Enum):
    """State of an :class:`ImportJob`."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _worker_main(path: str, options: dict, result_path: str, messages) -> None:
    """Entry point of the child process."""
    last = [0.0, ""]

    def progress(fraction: float, message: str) -> None:
        now = time.monotonic()
        if message != last[1] or now - last[0] > 0.1:
            last[0], last[1] = now, message
            messages.put(("progress", float(fraction), message))

    try:
        doc = load_model(Path(path), ImportOptions(**options), progress)
        messages.put(("progress", 1.0, Text(QT_TRANSLATE_NOOP("core", "Transferring model"))))
        with open(result_path, "wb") as fh:
            pickle.dump(doc, fh, protocol=pickle.HIGHEST_PROTOCOL)
        messages.put(("done", result_path, ""))
    except ModelImportError as exc:
        message = exc.args[0] if exc.args and isinstance(exc.args[0], Text) else str(exc)
        messages.put(("error", message, traceback.format_exc()))
    except MemoryError:
        messages.put(
            (
                "error",
                Text(QT_TRANSLATE_NOOP("core", "Not enough memory to open '{name}'."), name=Path(path).name),
                traceback.format_exc(),
            )
        )
    except Exception as exc:  # noqa: BLE001 - everything must be reported to the parent
        messages.put(
            (
                "error",
                Text(
                    QT_TRANSLATE_NOOP(
                        "core", "An unexpected error occurred while reading '{name}': {details}"
                    ),
                    name=Path(path).name,
                    details=str(exc),
                ),
                traceback.format_exc(),
            )
        )


class ImportJob:
    """One file being imported in a child process.

    The job is polled by the owner (for example with a timer in the user interface):
    call :meth:`poll` regularly, then read :attr:`state`, :attr:`fraction`,
    :attr:`message`, :attr:`error` and :meth:`result`.
    """

    def __init__(self, path: Path, options: Optional[ImportOptions] = None) -> None:
        self.path = Path(path)
        self.options = options or ImportOptions()
        self.state = JobState.RUNNING
        self.fraction = -1.0
        self.message: str = Text(QT_TRANSLATE_NOOP("core", "Starting import of {name}"), name=self.path.name)
        self.error = ""
        self.error_details = ""
        self._result_path = ""
        self._document: Optional[ModelDocument] = None
        ctx = mp.get_context("spawn")
        self._queue = ctx.Queue()
        fd, tmp = tempfile.mkstemp(prefix="cadviewer_", suffix=".pickle")
        os.close(fd)
        self._tmp = tmp
        self._process = ctx.Process(
            target=_worker_main,
            args=(str(self.path), asdict(self.options), tmp, self._queue),
            daemon=True,
            name=f"import-{self.path.name}",
        )
        self._process.start()
        self.started = time.monotonic()

    def poll(self) -> None:
        """Read all pending messages from the child and update the state."""
        if self.state != JobState.RUNNING:
            return
        while True:
            try:
                kind, a, b = self._queue.get_nowait()
            except queue_mod.Empty:
                break
            except (EOFError, OSError):
                break
            if kind == "progress":
                self.fraction, self.message = a, b
            elif kind == "done":
                self._result_path = a
                self.state = JobState.DONE
                break
            elif kind == "error":
                self.error, self.error_details = a, b
                self.state = JobState.FAILED
                break
        if self.state == JobState.RUNNING and not self._process.is_alive():
            # The child died without reporting (e.g. a crash inside a reader).
            try:  # a final message may still be in the pipe
                kind, a, b = self._queue.get(timeout=0.5)
                if kind == "done":
                    self._result_path, self.state = a, JobState.DONE
                    return
                if kind == "error":
                    self.error, self.error_details, self.state = a, b, JobState.FAILED
                    return
            except Exception:
                pass
            code = self._process.exitcode
            self.error = Text(
                QT_TRANSLATE_NOOP(
                    "core",
                    "Reading '{name}' stopped unexpectedly (exit code {code}). "
                    "The file is probably damaged or uses features that are not supported.",
                ),
                name=self.path.name,
                code=code,
            )
            self.error_details = f"Import process exit code: {code}"
            self.state = JobState.FAILED

        if self.state != JobState.RUNNING:
            self._process.join(timeout=2)

    def wait(self, timeout: Optional[float] = None) -> JobState:
        """Block until the job finishes (used by tests and batch tools)."""
        end = None if timeout is None else time.monotonic() + timeout
        while self.state == JobState.RUNNING:
            self.poll()
            if end is not None and time.monotonic() > end:
                break
            time.sleep(0.05)
        return self.state

    def result(self) -> ModelDocument:
        """Load the finished document. Only valid when :attr:`state` is DONE."""
        if self._document is None:
            if self.state != JobState.DONE:
                raise RuntimeError("Import job has no result")
            with open(self._result_path, "rb") as fh:
                self._document = pickle.load(fh)
            self._cleanup()
        return self._document

    def cancel(self) -> None:
        """Stop the import immediately."""
        if self.state == JobState.RUNNING:
            self.state = JobState.CANCELLED
            try:
                self._process.terminate()
                self._process.join(timeout=3)
                if self._process.is_alive():
                    self._process.kill()
            except Exception:  # pragma: no cover
                log.exception("Could not stop import process")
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
