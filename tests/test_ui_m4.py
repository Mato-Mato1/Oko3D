"""M4 tests in the real window: exploded view, annotations, saved views and the sidecar file.

Need a display with OpenGL (on Linux without one: ``xvfb-run -a pytest``).
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pytest

pytest.importorskip("pytestqt")

if (
    sys.platform.startswith("linux")
    and not os.environ.get("DISPLAY")
    and not os.environ.get("WAYLAND_DISPLAY")
):
    pytest.skip("no display available for OpenGL tests", allow_module_level=True)

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from cadviewer.core.sidecar import load_sidecar, sidecar_path  # noqa: E402


@pytest.fixture
def window(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from cadviewer.ui.main_window import MainWindow
    from cadviewer.utils.settings import Settings

    settings = Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    win = MainWindow(settings)
    qtbot.addWidget(win)
    win.resize(1300, 900)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.close()


def _open(window, qtbot, path, parts):
    window.open_files([str(path)])

    def loaded():
        tab = window.current_tab()
        assert tab is not None and tab.documents and not window.loader.active
        assert len(tab.viewer.objects) == parts
        assert tab.sidecar_loaded

    qtbot.waitUntil(loaded, timeout=120_000)
    tab = window.current_tab()
    tab.viewer.set_projection("orthographic")
    tab.viewer.set_standard_view("isometric")
    tab.viewer.fit_all()
    qtbot.wait(100)
    return tab


def _screen(tab, point) -> QPoint:
    p = tab.viewer.project(point)
    return QPoint(round(p.x()), round(p.y()))


def _click(tab, qtbot, point, offset=(0, 0)):
    pos = _screen(tab, point) + QPoint(*offset)
    QTest.mouseMove(tab.viewer, pos)
    qtbot.wait(40)
    QTest.mouseClick(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    qtbot.wait(40)


def _ref(tab, name):
    return next(
        r
        for r in tab.scene.all_refs()
        if tab.scene.node(r).name.startswith(name) and tab.scene.object_for_ref(r)
    )


def _close_current(window, qtbot):
    window.close_tab(window.tabs.currentIndex())
    qtbot.wait(50)


def test_explode_slider_moves_parts_and_reset(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    a = tab.scene.object_for_ref(_ref(tab, "Block_A"))
    b = tab.scene.object_for_ref(_ref(tab, "Block_B"))
    window.explode_panel.slider.setValue(100)
    assert tab.explode.state.factor == pytest.approx(1.0)
    assert a.offset[0] < 0 < b.offset[0]
    # measuring uses the moved parts: the part tool reports the shown centre of mass
    window.set_measure_mode("part")
    centre = np.array([20.0, 10.0, 10.0]) + np.asarray(a.offset)
    _click(tab, qtbot, tuple(centre + [0, -10, 0]))  # front face of Block_A where it is shown now
    m = tab.measurements.items[-1]
    assert (m.values["cx"], m.values["cy"], m.values["cz"]) == pytest.approx(tuple(centre), abs=1e-6)
    window.explode_panel.reset_button.click()
    assert a.offset == (0.0, 0.0, 0.0) and b.offset == (0.0, 0.0, 0.0)
    assert window.explode_panel.slider.value() == 0


def test_note_follows_exploded_part(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    tab.annotation_tool.ask_text = lambda title, text: "Check weld"
    window.set_annotation_mode("note")
    _click(tab, qtbot, (5, 0, 10))  # front face of Block_A
    assert len(tab.annotations.items) == 1
    note = tab.annotations.items[0]
    assert note.text == "Check weld" and note.part
    before = np.asarray(tab.annotations.anchor(note))
    window.explode_panel.slider.setValue(100)
    a = tab.scene.object_for_ref(_ref(tab, "Block_A"))
    after = np.asarray(tab.annotations.anchor(note))
    assert after == pytest.approx(before + np.asarray(a.offset))
    assert window.annotations_panel.table.topLevelItemCount() == 1


def test_annotations_and_views_survive_reopening(window, qtbot, data_dir):
    """M4 acceptance: annotations and views are still there after closing and reopening."""
    path = data_dir / "assembly.step"
    tab = _open(window, qtbot, path, 4)
    tab.annotation_tool.ask_text = lambda title, text: "Inspect this edge"
    window.set_annotation_mode("note")
    _click(tab, qtbot, (5, 0, 10))
    window.set_annotation_mode("circle")
    _click(tab, qtbot, (60, 0, 10))
    _click(tab, qtbot, (60, 0, 10), (25, 0))
    window.set_measure_mode("edge")
    _click(tab, qtbot, (20, 0, 20))  # top front edge of Block_A: 40 mm
    window.set_measure_mode(None)
    assert len(tab.annotations.items) == 2 and len(tab.measurements.items) == 1

    # a saved view with a hidden part, a colour, a section plane and an exploded state
    block_b = _ref(tab, "Block_B")
    pin = _ref(tab, "Pin")
    tab.scene.set_visible([block_b], False)
    tab.scene.set_color([pin], (1.0, 0.0, 0.0))
    tab.section.add_axis_plane("x")
    tab.section.set_offset(0, 15.0)
    window.explode_panel.slider.setValue(40)
    tab.viewer.set_standard_view("top")
    camera = tab.viewer.camera_state()
    tab.views.save_current("Inspection")
    qtbot.waitUntil(lambda: sidecar_path(path).exists(), timeout=5_000)

    _close_current(window, qtbot)
    data = load_sidecar(path)
    assert len(data.annotations) == 2 and len(data.views) == 1 and len(data.measurements) == 1

    tab = _open(window, qtbot, path, 4)
    assert [a.kind for a in tab.annotations.items] == ["note", "circle"]
    assert tab.annotations.items[0].text == "Inspect this edge"
    assert window.annotations_panel.table.topLevelItemCount() == 2
    assert tab.measurements.items[0].values["length"] == pytest.approx(40, abs=1e-6)
    assert window.views_panel.list.count() == 1
    # reopening starts assembled with everything visible; the saved view brings the state back
    assert tab.explode.state.factor == 0 and not tab.section.planes
    window.views_panel.list.itemClicked.emit(window.views_panel.list.item(0))  # one click restores
    assert not tab.scene.is_visible(_ref(tab, "Block_B"))
    assert tab.scene.object_for_ref(_ref(tab, "Pin")).color_override == pytest.approx((1.0, 0.0, 0.0))
    assert len(tab.section.planes) == 1 and tab.section.planes[0].offset == pytest.approx(15.0)
    assert tab.explode.state.factor == pytest.approx(0.4)
    assert window.explode_panel.slider.value() == 40
    restored = tab.viewer.camera_state()
    assert restored["eye"] == pytest.approx(camera["eye"], abs=1e-6)
    assert restored["scale"] == pytest.approx(camera["scale"], rel=1e-6)
    # a new measurement continues the numbering
    window.set_measure_mode("edge")
    tab.viewer.set_standard_view("isometric")
    tab.explode.reset()
    tab.viewer.fit_all()
    qtbot.wait(50)
    tab.section.clear()
    tab.scene.show_all()
    _click(tab, qtbot, (10, 0, 20))
    assert tab.measurements.items[-1].name != tab.measurements.items[0].name


def test_deleting_everything_removes_the_sidecar(window, qtbot, data_dir):
    path = data_dir / "cube.step"
    tab = _open(window, qtbot, path, 1)
    tab.annotation_tool.ask_text = lambda title, text: "x"
    window.set_annotation_mode("note")
    _click(tab, qtbot, (10, 0, 10))
    tab.save_sidecar()
    assert sidecar_path(path).exists()
    tab.annotations.clear()
    tab.save_sidecar()
    assert not sidecar_path(path).exists()


def test_mesh_units_are_remembered(window, qtbot, data_dir):
    path = data_dir / "cube.stl"
    tab = _open(window, qtbot, path, 1)
    window._on_mesh_units_changed(0, "cm")
    tab.save_sidecar()
    _close_current(window, qtbot)
    tab = _open(window, qtbot, path, 1)
    assert tab.documents[0].source_units == "cm"


def test_drag_note_text(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    tab.annotation_tool.ask_text = lambda title, text: "Move me"
    window.set_annotation_mode("note")
    _click(tab, qtbot, (10, 0, 10))
    window.set_measure_mode(None)
    note = tab.annotations.items[0]
    before = np.asarray(note.label_offset, float)
    start = tab.viewer.project(np.add(tab.annotations.anchor(note), note.label_offset))
    grab = QPoint(round(start.x()) + 20, round(start.y()) - 8)  # inside the text box
    end = grab + QPoint(-80, 40)
    QTest.mouseMove(tab.viewer, grab)
    qtbot.wait(30)
    QTest.mousePress(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, grab)
    for i in range(1, 6):
        QTest.mouseMove(tab.viewer, grab + (end - grab) * (i / 5))
        qtbot.wait(20)
    QTest.mouseRelease(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    qtbot.wait(30)
    moved = tab.viewer.project(np.add(tab.annotations.anchor(note), note.label_offset))
    assert not np.allclose(note.label_offset, before)
    assert moved.x() == pytest.approx(start.x() - 80, abs=2)
    assert moved.y() == pytest.approx(start.y() + 40, abs=2)


def test_drag_part_along_x(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    panel = window.explode_panel
    panel.axis.setCurrentIndex(panel.axis.findData("x"))
    panel.drag.setChecked(True)
    b = tab.scene.object_for_ref(_ref(tab, "Block_B"))
    grab = _screen(tab, (60, 0, 10))  # front face of Block_B
    x_dir = _screen(tab, (70, 0, 10)) - grab  # screen direction of +X
    end = grab + x_dir * 3
    QTest.mouseMove(tab.viewer, grab)
    qtbot.wait(30)
    QTest.mousePress(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, grab)
    for i in range(1, 6):
        QTest.mouseMove(tab.viewer, grab + (end - grab) * (i / 5))
        qtbot.wait(20)
    QTest.mouseRelease(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    qtbot.wait(30)
    assert b.offset[0] == pytest.approx(30, abs=1.5)  # three times 10 mm along X
    assert b.offset[1] == pytest.approx(0, abs=1e-9) and b.offset[2] == pytest.approx(0, abs=1e-9)
    a = tab.scene.object_for_ref(_ref(tab, "Block_A"))
    assert a.offset == (0.0, 0.0, 0.0)
    panel.drag.setChecked(False)
    assert tab.explode.drag_tool not in tab.viewer.tools
