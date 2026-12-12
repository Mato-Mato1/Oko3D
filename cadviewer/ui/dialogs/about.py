"""Help > About dialog."""

from __future__ import annotations

import platform
from pathlib import Path
from typing import Optional

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from cadviewer.app_info import APP_NAME, APP_TAGLINE, APP_VERSION, AUTHOR, LEGACY_APP_NAME
from cadviewer.ui.icons import app_pixmap
from cadviewer.utils.paths import package_resources, resource_root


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
    """Shows the icon, version, author and library information."""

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
        version = self.tr("Version %1").replace("%1", APP_VERSION)
        ideas = self.tr("Ideas by %1").replace("%1", AUTHOR)
        purpose = self.tr("A viewer for open 3D CAD formats. Opened files are never modified.")
        built = self.tr("Built with free, open-source software:")
        icons = self.tr("Interface icons: Lucide (ISC licence). Font: Inter (SIL Open Font License).")
        own = self.tr("Free software under the MIT licence: anyone may use, change and share it.")
        tagline = QCoreApplication.translate("app_info", APP_TAGLINE)
        renamed = self.tr("Renamed from %1 to %2.").replace("%1", LEGACY_APP_NAME).replace("%2", APP_NAME)
        text = QLabel(
            f"<h2>{APP_NAME}</h2><p>{tagline}</p><p>{version}</p><p><b>{ideas}</b></p><p>{purpose}</p>"
            f"<p>{built}</p><table>{libs}</table><p>{icons}</p><p>{own}</p>"
            f"<p style='color:gray'>{renamed}</p>"
        )
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setWordWrap(True)
        top.addWidget(text, 1)
        layout.addLayout(top)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        licences = buttons.addButton(self.tr("Licences…"), QDialogButtonBox.ButtonRole.ActionRole)
        licences.setToolTip(self.tr("Licences of the open-source components"))
        licences.clicked.connect(self.show_licences)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        text.setMinimumWidth(380)
        self.setMinimumWidth(540)
        self.adjustSize()

    def show_licences(self) -> None:
        """Show the third-party notices and the licence texts."""
        LicencesDialog(self).exec()


class LicencesDialog(QDialog):
    """Third-party notices plus every licence text, selectable from a list."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Open-Source Licences"))
        folder = package_resources() / "licenses"
        self._files: list[Path] = [folder / "THIRD_PARTY_NOTICES.md", folder / "PACKAGES.txt"]
        own = resource_root() / "LICENSE"
        if own.is_file():
            self._files.insert(0, own)
        self._files += sorted((folder / "texts").glob("*.txt"))
        self._files = [f for f in self._files if f.is_file()]
        layout = QHBoxLayout(self)
        self.list = QListWidget()
        for f in self._files:
            self.list.addItem(f"{APP_NAME} (MIT)" if f.name == "LICENSE" else f.stem.replace("_", " "))
        self.list.setMaximumWidth(220)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        right = QVBoxLayout()
        right.addWidget(self.view, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        right.addWidget(buttons)
        layout.addWidget(self.list)
        layout.addLayout(right, 1)
        self.list.currentRowChanged.connect(self._show)
        if self._files:
            self.list.setCurrentRow(0)
        self.resize(900, 600)

    def _show(self, row: int) -> None:
        if not 0 <= row < len(self._files):
            return
        path = self._files[row]
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".md":
            self.view.setMarkdown(text)
        else:
            self.view.setPlainText(text)
