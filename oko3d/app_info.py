"""Name, version and identity of the application: the single source of truth.

Every place that shows or uses the program's name reads it from here. Build scripts
read it too (the PyInstaller spec imports this module; the installer script receives
the values from the build script).
"""


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:  # noqa: N802 - Qt's marker name
    """Marks a text for Qt's translation tools; it is translated where it is shown."""
    return text


APP_NAME = "Oko3D"  # display name: window title, About, installer, shortcuts
APP_ID = "oko3d"  # lower-case identifier: file names, folders, desktop entries
APP_TAGLINE = QT_TRANSLATE_NOOP("app_info", "3D CAD viewer for measuring, inspecting and comparing models")
APP_VERSION = "1.0.0"  # <major>.<minor>.<fix>
ORG_NAME = "Oko3D"  # publisher; also the folder name of the settings
ORG_DOMAIN = ""  # no web domain yet
AUTHOR = "OKO3D"  # shown in Help > About ("Ideas by ...")
HOMEPAGE = ""

EXE_NAME = APP_NAME  # Oko3D.exe, dist/Oko3D/
#: Windows taskbar grouping and pinning (AppUserModelID): "<org>.<app>".
APP_USER_MODEL_ID = f"{ORG_NAME}.{APP_NAME}"
#: macOS bundle identifier ("<org>.<app id>"; no web domain is used).
BUNDLE_ID = f"{ORG_NAME}.{APP_ID}"
#: File association ProgID on Windows.
PROG_ID = f"{APP_NAME}.Model"
#: Sidecar file written next to a model: "<model file>.oko3d.json".
SIDECAR_SUFFIX = f".{APP_ID}.json"

# --- Earlier name of the program ------------------------------------------------------
# Only used to carry over settings, app data and sidecar files written before the
# program was renamed from "CAD Viewer" to "Oko3D".
LEGACY_APP_NAME = "CAD Viewer"
LEGACY_ORG_NAME = "CADViewer"
LEGACY_SIDECAR_SUFFIX = ".cadview.json"
LEGACY_ICON_PREFIX = "cadviewer"  # assets/icon/cadviewer.* before tools/rename_icons.py


def full_title() -> str:
    """``Oko3D – <tagline>`` in the current language."""
    from PySide6.QtCore import QCoreApplication

    return f"{APP_NAME} – {QCoreApplication.translate('app_info', APP_TAGLINE)}"
