"""Help > About dialog."""

from __future__ import annotations

import platform
from typing import Optional

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from cadviewer.app_info import APP_NAME, VERSION
from cadviewer.ui.icons import app_pixmap


def library_versions() -> list[tuple[str, str]]:
    """Versions of the main open-source libraries in use."""
    versions = [("Python", platform.python_version()), ("Qt / PySide6", pyside_version)]
    try:
        import OCC

        versions.append(("OpenCASCADE (pythonocc-core)", OCC.VERSION))
    except Exception:
        pass
    for module in ("trimesh", "numpy", "scipy", "ezdxf"):
        try:
            mod = __import__(module)
            versions.append((module, getattr(mod, "__version__", "?")))
        except Exception:
            pass
    return versions


class AboutDialog(QDialog):
    """Shows the icon, version and library information."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("About %1").replace("%1", APP_NAME))
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        icon = QLabel()
        pix = app_pixmap(128)
        if not pix.isNull():
            icon.setPixmap(pix)
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(icon)
        libs = "".join(f"<tr><td>{n}</td><td>&nbsp;{v}</td></tr>" for n, v in library_versions())
        text = QLabel(
            f"<h2>{APP_NAME}</h2>"
            f"<p>{self.tr('Version')} {VERSION}</p>"
            f"<p>{self.tr('A viewer for open 3D CAD formats. Opened files are never modified.')}</p>"
            f"<p>{self.tr('Built with free, open-source software:')}</p><table>{libs}</table>"
            f"<p>{self.tr('Toolbar icons: Tabler Icons (MIT licence).')}</p>"
        )
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setWordWrap(True)
        top.addWidget(text, 1)
        layout.addLayout(top)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        self.resize(480, 300)
