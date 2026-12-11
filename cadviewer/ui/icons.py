"""Application icon and toolbar icons."""

from __future__ import annotations

import sys
from functools import lru_cache

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap

from cadviewer.utils.paths import icon_file, package_resources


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


_icon_color = "#303438"


def set_icon_color(color: str) -> None:
    """Colour used for toolbar icons (set by the theme). Clears the icon cache."""
    global _icon_color
    _icon_color = color
    tool_icon.cache_clear()


@lru_cache(maxsize=256)
def tool_icon(name: str) -> QIcon:
    """Toolbar icon ``resources/icons/<name>.svg`` drawn in the theme's icon colour.

    The icons are from Tabler Icons (MIT licence) and use ``currentColor`` strokes,
    which are replaced by the current icon colour.
    """
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgRenderer

    path = package_resources() / "icons" / f"{name}.svg"
    if not path.exists():
        return QIcon()
    svg = path.read_text(encoding="utf-8").replace("currentColor", _icon_color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = QIcon()
    for size in (16, 20, 24, 32, 48):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pix)
    return icon
