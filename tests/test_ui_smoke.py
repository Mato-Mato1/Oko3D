"""Smoke tests of the main window (need a display with OpenGL).

On Linux without a display, run them with ``xvfb-run -a pytest``. They are skipped
automatically when no display is available.
"""

from __future__ import annotations

import os
import sys

import pytest

pytest.importorskip("pytestqt")

if (
    sys.platform.startswith("linux")
    and not os.environ.get("DISPLAY")
    and not os.environ.get("WAYLAND_DISPLAY")
):
    pytest.skip("no display available for OpenGL tests", allow_module_level=True)


@pytest.fixture
def window(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from oko3d.ui.main_window import MainWindow
    from oko3d.utils.settings import Settings

    settings = Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    win = MainWindow(settings)
    qtbot.addWidget(win)
    win.resize(1000, 700)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.close()


def _wait_loaded(qtbot, win, count: int) -> None:
    def loaded():
        tabs = [win.tabs.widget(i) for i in range(win.tabs.count())]
        assert sum(len(t.documents) for t in tabs) == count
        assert not win.loader.active

    qtbot.waitUntil(loaded, timeout=120_000)


def test_open_step_and_stl_in_tabs(window, qtbot, data_dir):
    window.open_files([str(data_dir / "assembly.step"), str(data_dir / "cube.stl")])
    _wait_loaded(qtbot, window, 2)
    assert window.tabs.count() == 2
    assert window.tabs.tabText(0) == "assembly.step"
    assert window.tabs.tabText(1) == "cube.stl"
    viewer = window.tabs.widget(0).viewer
    assert len(viewer.objects) == 4  # two blocks, two pins
    assert any(p.endswith("assembly.step") for p in window.settings.recent_files())


def test_add_to_current_tab(window, qtbot, data_dir):
    window.open_files([str(data_dir / "cylinder_hole.step")])
    _wait_loaded(qtbot, window, 1)
    window.open_files([str(data_dir / "cylinder_hole_modified.stl")], add_to_current=True)
    _wait_loaded(qtbot, window, 2)
    assert window.tabs.count() == 1
    assert window.tabs.tabText(0) == "cylinder_hole.step (+1)"


def test_corrupt_file_closes_tab_and_keeps_running(window, qtbot, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    bad = tmp_path / "bad.step"
    bad.write_bytes(b"not a step file")
    window.open_files([str(bad)])
    qtbot.waitUntil(lambda: not window.loader.active, timeout=60_000)
    boxes = [w for w in window.findChildren(QMessageBox) if w.isVisible()]
    assert boxes and "bad.step" in boxes[0].text()
    boxes[0].close()
    assert window.tabs.count() == 0


def test_cancel_load(window, qtbot, data_dir):
    window.open_files([str(data_dir / "assembly.step")])
    request = window.loader.active[0]
    window.loader.cancel(request)
    assert not window.loader.active
    assert window.tabs.count() == 0  # the empty tab is closed


def test_view_commands_do_not_fail(window, qtbot, data_dir):
    window.open_files([str(data_dir / "cube.step")])
    _wait_loaded(qtbot, window, 1)
    for name in window.view_actions:
        window.set_standard_view(name)
    for mode in window.display_actions:
        window.set_display_mode(mode)
    window.act_perspective.setChecked(True)
    window.toggle_perspective()
    assert window.current_tab().viewer.projection() == "perspective"
    window.fit_all()


def test_app_icon_is_used_when_present(monkeypatch, tmp_path, qtbot):
    from PySide6.QtGui import QColor, QPixmap

    from oko3d.ui import icons

    png = tmp_path / "oko3d.png"
    pix = QPixmap(64, 64)
    pix.fill(QColor("red"))
    pix.save(str(png))
    monkeypatch.setattr(icons, "icon_file", lambda kind="png": tmp_path / f"oko3d.{kind}")
    icons.app_icon.cache_clear()
    try:
        assert not icons.app_icon().isNull()
        assert not icons.app_pixmap(32).isNull()
    finally:
        icons.app_icon.cache_clear()


def test_macos_file_open_event_reaches_the_window(qapp):
    """Finder double-click: QFileOpenEvent before and after the window exists."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QFileOpenEvent

    from oko3d.main import _file_open_catcher

    catcher = _file_open_catcher(qapp)
    try:
        QCoreApplication.sendEvent(qapp, QFileOpenEvent("/models/early.step"))

        class Window:
            opened: list = []

            def open_files(self, files):
                self.opened.extend(files)

        window = Window()
        catcher.connect(window)
        QCoreApplication.sendEvent(qapp, QFileOpenEvent("/models/late.stl"))
        assert window.opened == ["/models/early.step", "/models/late.stl"]
    finally:
        qapp.removeEventFilter(catcher)
