"""Interface icons: Lucide (ISC licence), outline SVGs in ``assets/ui-icons``.

Code refers to icons by a *role* name (``"measure"``, ``"hide"``…); :data:`ICONS` maps
roles to Lucide file names, so the icon set can be changed in one place. Icons are
recoloured by the theme: normal, hover/active, checked (accent) and disabled.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from oko3d.utils.paths import assets_dir

#: Role → Lucide icon file name (without .svg).
ICONS: dict[str, str] = {
    # app and files
    "menu": "menu",
    "open": "folder-open",
    "add-file": "file-plus",
    "new-tab": "plus",
    "close": "x",
    "settings": "settings",
    "search": "search",
    "command": "command",
    "export": "file-output",
    "batch": "files",
    "folder": "folder",
    "recent": "clock",
    # tool rail
    "model": "list-tree",
    "measure": "ruler",
    "section": "scissors",
    "explode": "expand",
    "annotate": "message-square-plus",
    "views": "bookmark",
    "bom": "list-ordered",
    "interference": "squares-intersect",
    "compare": "git-compare-arrows",
    # viewport
    "select": "mouse-pointer-2",
    "fit": "scan",
    "display-shaded": "box",
    "display-shaded_edges": "cuboid",
    "display-wireframe": "frame",
    "display-transparent": "blend",
    "standard-views": "rotate-3d",
    "perspective": "cone",
    "fullscreen": "fullscreen",
    "fullscreen-exit": "minimize-2",
    "zoom-selection": "scan-eye",
    # measure tools
    "measure-distance": "ruler-dimension-line",
    "measure-edge": "diameter",
    "measure-angle": "triangle-right",
    "measure-min_distance": "move-horizontal",
    "measure-part": "sigma",
    # annotate tools
    "annotate-note": "sticky-note",
    "annotate-arrow": "arrow-up-right",
    "annotate-circle": "circle",
    "annotate-highlight": "highlighter",
    # visibility and colour
    "show": "eye",
    "hide": "eye-off",
    "isolate": "focus",
    "invert": "contrast",
    "transparent": "blend",
    "color": "palette",
    "reset": "rotate-ccw",
    # generic actions
    "more": "ellipsis",
    "delete": "trash-2",
    "edit": "pencil",
    "copy": "copy",
    "add": "plus",
    "remove": "minus",
    "flip": "flip-horizontal-2",
    "save-view": "bookmark-plus",
    "refresh": "refresh-ccw",
    "drag": "grip-vertical",
    "move": "move-3d",
    "table": "table-2",
    "options": "sliders-horizontal",
    "image": "image",
    "camera": "camera",
    "printer": "printer",
    "file-down": "file-down",
    "history": "history",
    # tree
    "assembly": "layers",
    "part": "box",
    "body": "shapes",
    # status and feedback
    "check": "check",
    "warning": "triangle-alert",
    "success": "circle-check",
    "error": "circle-x",
    "info": "info",
    "help": "circle-help",
    "keyboard": "keyboard",
    "log": "file-text",
    "theme-light": "sun",
    "theme-dark": "moon",
    "theme-system": "monitor",
    "chevron-down": "chevron-down",
    "chevron-up": "chevron-up",
    "chevron-right": "chevron-right",
    "chevron-left": "chevron-left",
    "crosshair": "crosshair",
    # comparison
    "swap": "arrow-up-down",
    "report": "file-text",
}

STROKE_WIDTH = "1.75"
_SIZES = (16, 20, 24, 32, 40, 48, 64)

_colors = {"normal": "#C9CEDA", "active": "#E8EAF0", "checked": "#2DB4D8", "disabled": "#5C6375"}


def set_icon_colors(normal: str, active: str, checked: str, disabled: str) -> None:
    """Colours for the icon states (set by the theme). Clears the icon cache."""
    _colors.update(normal=normal, active=active, checked=checked, disabled=disabled)
    icon.cache_clear()
    svg_data.cache_clear()


def icon_path(role: str):
    """Path of the SVG for ``role`` (a role from :data:`ICONS` or a Lucide name)."""
    return assets_dir() / "ui-icons" / f"{ICONS.get(role, role)}.svg"


@lru_cache(maxsize=512)
def svg_data(role: str, color: str) -> bytes:
    """The SVG of ``role`` drawn in ``color`` (empty if the file is missing)."""
    path = icon_path(role)
    if not path.exists():
        return b""
    text = path.read_text(encoding="utf-8")
    text = text.replace("currentColor", color).replace('stroke-width="2"', f'stroke-width="{STROKE_WIDTH}"')
    return text.encode("utf-8")


def render(role: str, size: int, color: str, ratio: float = 1.0) -> QPixmap:
    """A sharp pixmap of ``role`` at ``size`` logical pixels for a device pixel ``ratio``."""
    data = svg_data(role, color)
    pix = QPixmap(int(round(size * ratio)), int(round(size * ratio)))
    pix.fill(Qt.GlobalColor.transparent)
    if data:
        renderer = QSvgRenderer(QByteArray(data))
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, pix.width(), pix.height()))
        painter.end()
    pix.setDevicePixelRatio(ratio)
    return pix


def _raw(role: str, size: int, color: str) -> QPixmap:
    return render(role, size, color, 1.0)


@lru_cache(maxsize=512)
def icon(role: str, color: str = "") -> QIcon:
    """Theme-coloured icon for ``role``.

    Contains pixmaps for many sizes (Qt picks the sharpest one for 100 %, 150 % and 200 %
    scaling) and for the states normal, active (hover), selected, checked and disabled.
    With ``color`` the icon uses that colour for every state.
    """
    result = QIcon()
    if not icon_path(role).exists():
        return result
    normal = color or _colors["normal"]
    states = [
        (normal, QIcon.Mode.Normal, QIcon.State.Off),
        (color or _colors["active"], QIcon.Mode.Active, QIcon.State.Off),
        (color or _colors["active"], QIcon.Mode.Selected, QIcon.State.Off),
        (color or _colors["checked"], QIcon.Mode.Normal, QIcon.State.On),
        (color or _colors["checked"], QIcon.Mode.Active, QIcon.State.On),
        (color or _colors["checked"], QIcon.Mode.Selected, QIcon.State.On),
        (_colors["disabled"], QIcon.Mode.Disabled, QIcon.State.Off),
        (_colors["disabled"], QIcon.Mode.Disabled, QIcon.State.On),
    ]
    for col, mode, state in states:
        for size in _SIZES:
            result.addPixmap(_raw(role, size, col), mode, state)
    return result


def has_icon(role: str) -> bool:
    """True if an SVG exists for ``role``."""
    return icon_path(role).exists()
