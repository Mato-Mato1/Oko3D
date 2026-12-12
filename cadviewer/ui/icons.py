"""Application icon and toolbar icons."""

from __future__ import annotations

import sys
from functools import lru_cache

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap

from cadviewer.utils.paths import icon_file


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """The application icon (empty icon if the asset files are missing)."""
    icon = QIcon()
    candidates = ["ico", "png", "svg"] if sys.platform == "win32" else ["png", "svg", "ico"]
    for kind in candidates:
        path = icon_file(kind)
        if path.exists():
            if kind == "png":
                icon.addFile(str(path), QSize(512, 512))
            else:
                icon.addFile(str(path))
    return icon


def app_pixmap(size: int) -> QPixmap:
    """The application icon as a pixmap of the given size (null pixmap if missing)."""
    path = icon_file("png")
    if path.exists():
        from PySide6.QtCore import Qt

        return QPixmap(str(path)).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    icon = app_icon()
    return icon.pixmap(size, size) if not icon.isNull() else QPixmap()


#: Icon names used by older code → roles of the new icon set (cadviewer.ui.theme.icons).
LEGACY_NAMES = {
    "search": "search",
    "x": "close",
    "scissors": "section",
    "arrows-exchange": "flip",
    "zoom-in-area": "zoom-selection",
    "table-export": "export",
    "square-x": "close",
    "perspective": "perspective",
    "palette-off": "reset",
    "palette": "color",
    "note": "annotate-note",
    "message-plus": "annotate-note",
    "list-numbers": "bom",
    "list-details": "annotate",
    "layers-subtract": "interference",
    "keyboard": "keyboard",
    "info-circle": "info",
    "folder-open": "open",
    "focus-2": "isolate",
    "files": "batch",
    "file-plus": "add-file",
    "file-export": "export",
    "box-model-2": "measure-part",
    "bookmark": "views",
    "arrows-maximize": "explode",
    "adjustments-horizontal": "settings",
    "vector": "measure-min_distance",
    "ruler-measure": "measure-distance",
    "ruler-2": "measure",
    "highlight": "annotate-highlight",
    "circle-dot": "measure-edge",
    "angle": "measure-angle",
    "maximize": "fit",
    "cube": "body",
    "box": "part",
    "cube-3d-sphere": "display-shaded_edges",
    "border-outer": "display-wireframe",
    "eye": "show",
    "eye-closed": "hide",
    "eye-off": "hide",
    "stack-2": "assembly",
    "arrow-up-right": "annotate-arrow",
    "circle": "annotate-circle",
    "help": "help",
    "settings": "settings",
}


def tool_icon(name: str) -> QIcon:
    """Theme-coloured icon by its old name or a role of :mod:`cadviewer.ui.theme.icons`."""
    from cadviewer.ui.theme.icons import icon

    return icon(LEGACY_NAMES.get(name, name))
