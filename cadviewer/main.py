"""Program entry point: splash screen, main window, files from the command line."""

from __future__ import annotations

import faulthandler
import logging
import multiprocessing
import os
import sys
import time
import traceback
from pathlib import Path

log = logging.getLogger("cadviewer")
#: Objects that must live until the program exits (the crash log file).
_KEEP: list = []


def _set_windows_app_id() -> None:
    """Make Windows show the program's own icon in the taskbar (not Python's)."""
    if sys.platform == "win32":
        try:
            import ctypes

            from cadviewer.app_info import APP_USER_MODEL_ID

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def _make_splash(app):
    """Splash screen with the app icon, name and version."""
    from PySide6.QtCore import QCoreApplication, QRect, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtWidgets import QSplashScreen

    from cadviewer.app_info import APP_NAME, APP_VERSION
    from cadviewer.ui.icons import app_pixmap

    width, height = 440, 300
    ratio = app.primaryScreen().devicePixelRatio() if app.primaryScreen() else 1.0
    pix = QPixmap(int(width * ratio), int(height * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(QColor("#f4f6f9"))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setPen(QColor("#c9ced6"))
    painter.drawRect(0, 0, width - 1, height - 1)
    icon = app_pixmap(256)
    if not icon.isNull():
        painter.drawPixmap(QRect((width - 150) // 2, 28, 150, 150), icon)
    painter.setPen(QColor("#1d2430"))
    font = QFont()
    font.setPointSize(20)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QRect(0, 190, width, 40), Qt.AlignmentFlag.AlignCenter, APP_NAME)
    font.setPointSize(10)
    font.setBold(False)
    painter.setFont(font)
    painter.setPen(QColor("#5b6472"))
    painter.drawText(
        QRect(0, 228, width, 24),
        Qt.AlignmentFlag.AlignCenter,
        QCoreApplication.translate("main", "Version %1").replace("%1", APP_VERSION),
    )
    painter.end()
    splash = QSplashScreen(pix)
    splash.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    return splash


def files_from_args(argv: list[str]) -> list[str]:
    """File paths passed on the command line (options starting with '-' are ignored)."""
    return [a for a in argv[1:] if not a.startswith("-") and Path(a).exists()]


def main(argv: list[str] | None = None) -> int:
    """Start the program. Returns the exit code."""
    argv = list(sys.argv if argv is None else argv)
    _set_windows_app_id()

    from PySide6.QtCore import QCoreApplication, Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from cadviewer.app_info import APP_NAME, APP_VERSION, LEGACY_APP_NAME, ORG_DOMAIN, ORG_NAME

    QCoreApplication.setOrganizationName(ORG_NAME)
    if ORG_DOMAIN:
        QCoreApplication.setOrganizationDomain(ORG_DOMAIN)
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion(APP_VERSION)
    app = QApplication(argv)
    QApplication.setApplicationDisplayName(APP_NAME)

    from cadviewer.ui.i18n import install_translators
    from cadviewer.ui.theme import apply_theme
    from cadviewer.utils.migration import migrate_legacy_data
    from cadviewer.utils.settings import Settings

    # First start after the rename from "CAD Viewer": carry over settings and data once.
    migration = migrate_legacy_data()
    startup_settings = Settings()
    apply_theme(app, startup_settings.get("ui/theme"))
    install_translators(app, startup_settings.get("ui/language"))

    from cadviewer.ui.icons import app_icon

    app.setWindowIcon(app_icon())
    splash = _make_splash(app)
    splash.show()
    splash.showMessage(
        QCoreApplication.translate("main", "Starting…"),
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
    )
    app.processEvents()

    from cadviewer.utils.logging_setup import setup_logging
    from cadviewer.utils.paths import log_dir

    setup_logging(log_dir())
    if migration.ran and (migration.settings or migration.files):
        log.info(
            "Carried over %d settings and %d data files from %s",
            migration.settings,
            migration.files,
            LEGACY_APP_NAME,
        )
    # A crash inside a native library (Qt, OpenCASCADE) bypasses the Python error
    # handling; faulthandler still writes where it happened into crash.log.
    try:
        crash_file = open(log_dir() / "crash.log", "a", encoding="utf-8")  # noqa: SIM115 - open all session
        crash_file.write(f"\n--- {APP_NAME} started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        crash_file.flush()
        faulthandler.enable(crash_file, all_threads=True)
        _KEEP.append(crash_file)
    except OSError:
        log.warning("Could not open crash.log", exc_info=True)

    def excepthook(exc_type, exc, tb) -> None:
        log.critical("Unhandled error", exc_info=(exc_type, exc, tb))
        try:
            from PySide6.QtWidgets import QMessageBox

            box = QMessageBox()
            box.setIcon(QMessageBox.Icon.Critical)
            box.setWindowTitle(APP_NAME)
            box.setText(QCoreApplication.translate("main", "An unexpected error occurred:") + f"\n{exc}")
            box.setInformativeText(
                QCoreApplication.translate(
                    "main", "The program keeps running. Details were written to the log file."
                )
            )
            box.setDetailedText("".join(traceback.format_exception(exc_type, exc, tb)))
            box.exec()
        except Exception:
            pass

    sys.excepthook = excepthook

    splash.showMessage(
        QCoreApplication.translate("main", "Loading 3D engine…"),
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
    )
    app.processEvents()
    from cadviewer.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    splash.finish(window)

    files = files_from_args(argv)
    if files:
        QTimer.singleShot(0, lambda: window.open_files(files))

    code = app.exec()
    logging.shutdown()
    # OpenCASCADE's OpenGL objects can crash during Python's interpreter teardown
    # on some drivers; all state is saved at this point, so leave immediately.
    os._exit(code)


def run() -> None:
    """Console/GUI script entry point (also used by PyInstaller)."""
    multiprocessing.freeze_support()  # required for the import worker in frozen builds
    sys.exit(main())


if __name__ == "__main__":
    run()
