"""Common interface for importers and exporters, and the format registry.

To add a new file format, write a subclass of :class:`Importer` (and/or
:class:`Exporter`) and register it with :func:`register_importer` /
:func:`register_exporter`. Nothing else in the program needs to change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.model import ModelDocument, ModelKind

ProgressCallback = Callable[[float, str], None]
"""Called with (fraction 0..1 or -1 for "unknown", message)."""


def no_progress(fraction: float, message: str) -> None:
    """Progress callback that ignores all updates."""


class ModelImportError(Exception):
    """A file could not be read. The message is shown to the user."""


class UnsupportedFormatError(ModelImportError):
    """The file extension is not supported."""


class ModelExportError(Exception):
    """A model could not be written. The message is shown to the user."""


@dataclass
class ImportOptions:
    """Options that influence importing.

    Attributes:
        linear_deflection: Tessellation chord tolerance relative to the model size
            (fraction of the bounding box diagonal).
        angular_deflection: Tessellation angle tolerance in radians.
        mesh_units_scale: Scale applied to unit-less mesh files (1.0 = millimetres).
    """

    linear_deflection: float = 0.001
    angular_deflection: float = 0.35
    mesh_units_scale: float = 1.0


class Importer(ABC):
    """Reads one family of file formats into a :class:`ModelDocument`."""

    #: Human readable format name, e.g. "STEP".
    format_name: str = ""
    #: Lower-case extensions including the dot, e.g. (".step", ".stp").
    extensions: tuple[str, ...] = ()
    #: Kind of model this importer produces.
    kind: ModelKind = ModelKind.BREP

    @abstractmethod
    def load(
        self, path: Path, options: ImportOptions, progress: ProgressCallback = no_progress
    ) -> ModelDocument:
        """Read ``path`` and return the document.

        Raises:
            ModelImportError: If the file is corrupt or cannot be read.
        """


class Exporter(ABC):
    """Writes a model (or a selection of its nodes) to one file format."""

    format_name: str = ""
    extensions: tuple[str, ...] = ()
    #: Model kinds this exporter accepts as input.
    accepts: tuple[ModelKind, ...] = (ModelKind.BREP, ModelKind.MESH)


_IMPORTERS: list[Importer] = []
_EXPORTERS: list[Exporter] = []


def register_importer(importer: Importer) -> None:
    """Add an importer to the registry."""
    _IMPORTERS.append(importer)


def register_exporter(exporter: Exporter) -> None:
    """Add an exporter to the registry."""
    _EXPORTERS.append(exporter)


def importers() -> list[Importer]:
    """All registered importers."""
    _ensure_builtin()
    return list(_IMPORTERS)


def exporters() -> list[Exporter]:
    """All registered exporters."""
    _ensure_builtin()
    return list(_EXPORTERS)


def importer_for(path: Path) -> Optional[Importer]:
    """Return the importer handling ``path``'s extension, or None."""
    ext = Path(path).suffix.lower()
    for imp in importers():
        if ext in imp.extensions:
            return imp
    return None


def supported_extensions() -> list[str]:
    """All extensions that can be opened, e.g. [".step", ".stp", ...]."""
    return [ext for imp in importers() for ext in imp.extensions]


def is_supported(path: Path) -> bool:
    """True if the file extension can be opened."""
    return importer_for(path) is not None


def supported_formats_text() -> str:
    """Readable list of supported formats for error messages."""
    return "\n".join(f"• {imp.format_name} ({', '.join(imp.extensions)})" for imp in importers())


def open_file_filters() -> list[str]:
    """File dialog filters: "All supported", then one per format, then "All files"."""
    all_patterns = " ".join(f"*{e}" for e in supported_extensions())
    filters: list[str] = [
        Text(QT_TRANSLATE_NOOP("core", "All supported files ({patterns})"), patterns=all_patterns)
    ]
    for imp in importers():
        filters.append(f"{imp.format_name} ({' '.join('*' + e for e in imp.extensions)})")
    filters.append(Text(QT_TRANSLATE_NOOP("core", "All files (*)")))
    return filters


_BUILTIN_LOADED = False


def _ensure_builtin() -> None:
    """Register the built-in formats on first use."""
    global _BUILTIN_LOADED
    if _BUILTIN_LOADED:
        return
    _BUILTIN_LOADED = True
    from cadviewer.core.io import builtin  # noqa: F401  (registers on import)


def load_model(
    path: Path,
    options: Optional[ImportOptions] = None,
    progress: ProgressCallback = no_progress,
) -> ModelDocument:
    """Load any supported file in the current process.

    Raises:
        UnsupportedFormatError: If the extension is unknown.
        ModelImportError: If reading fails.
    """
    path = Path(path)
    imp = importer_for(path)
    if imp is None:
        raise UnsupportedFormatError(
            Text(
                QT_TRANSLATE_NOOP(
                    "core", "The file type '{type}' is not supported.\n\nSupported formats:\n{formats}"
                ),
                type=path.suffix or path.name,
                formats=supported_formats_text(),
            )
        )
    if not path.is_file():
        raise ModelImportError(
            Text(QT_TRANSLATE_NOOP("core", "The file does not exist:\n{path}"), path=str(path))
        )
    doc = imp.load(path, options or ImportOptions(), progress)
    doc.assign_uids()
    return doc
