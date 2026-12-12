"""M3 tests in the real window: measuring by clicking, the measurement list and section planes.

The clicks are sent to screen positions of known 3D points, so these tests check the
whole chain: picking, snapping, measuring and the values shown to the user.
Need a display with OpenGL (on Linux without one: ``xvfb-run -a pytest``).
"""

from __future__ import annotations

import csv
import math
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

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from cadviewer.core.measure import MeasureKind  # noqa: E402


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

    qtbot.waitUntil(loaded, timeout=120_000)
    tab = window.current_tab()
    qtbot.waitUntil(lambda: tab.viewer.initialized, timeout=10_000)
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


def _last(tab):
    return tab.measurements.items[-1]


def test_distance_snaps_to_cube_corners(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    window.set_measure_mode("distance")
    # clicks a few pixels away from the corners: snapping must find the exact corners
    _click(tab, qtbot, (20, 0, 20), (3, 2))
    _click(tab, qtbot, (0, 20, 20), (-2, 3))
    assert len(tab.measurements.items) == 1
    m = _last(tab)
    assert m.kind == MeasureKind.DISTANCE
    assert m.values["distance"] == pytest.approx((2 * 20**2) ** 0.5, abs=1e-6)
    assert abs(m.values["dx"]) == pytest.approx(20, abs=1e-6)
    assert abs(m.values["dz"]) == pytest.approx(0, abs=1e-6)
    # the list in the panel shows it
    assert len(window.measure_panel.card_values()) == 1
    assert "28.284" in window.measure_panel.card_values()[0]


def test_edge_length_and_angle(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    window.set_measure_mode("edge")
    _click(tab, qtbot, (10, 0, 20))  # middle of a top edge
    m = _last(tab)
    assert m.kind == MeasureKind.EDGE
    assert m.values["length"] == pytest.approx(20, abs=1e-6)

    window.set_measure_mode("angle")
    _click(tab, qtbot, (10, 10, 20))  # top face
    _click(tab, qtbot, (10, 0, 10))  # front face
    m = _last(tab)
    assert m.kind == MeasureKind.ANGLE
    assert m.values["angle"] == pytest.approx(90, abs=1e-6)


def test_hole_and_outer_diameter(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cylinder_hole.step", 1)
    tab.viewer.set_standard_view("top")
    tab.viewer.fit_all()
    qtbot.wait(100)
    window.set_measure_mode("edge")
    _click(tab, qtbot, (15, 0, 40))  # outer circle edge on top
    m = _last(tab)
    assert m.kind == MeasureKind.DIAMETER
    assert m.values["diameter"] == pytest.approx(30, abs=1e-6)
    _click(tab, qtbot, (0, 5, 40))  # hole edge on top
    assert _last(tab).values["diameter"] == pytest.approx(10, abs=1e-6)
    _click(tab, qtbot, (10, 0, 40))  # ring face: area
    m = _last(tab)
    assert m.kind == MeasureKind.AREA
    assert m.values["area"] == pytest.approx(3.141592653589793 * (15**2 - 5**2), rel=1e-6)


def test_stl_diameter_is_fitted_and_approximate(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cylinder_hole.stl", 1)
    window.set_measure_mode("edge")
    angle = 1.25 * math.pi  # a point on the outer cylinder facing the isometric camera (-x, -y)
    _click(tab, qtbot, (15 * math.cos(angle), 15 * math.sin(angle), 20))
    m = _last(tab)
    assert m.kind == MeasureKind.DIAMETER
    assert m.approximate
    assert m.values["diameter"] == pytest.approx(30, rel=5e-3)
    assert window.measure_panel.card_values()[0].startswith("≈")


def test_min_distance_between_parts_and_part_properties(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    window.set_measure_mode("min_distance")
    pins = [o for o in tab.viewer.objects if o.node.name.startswith("Pin")]
    centres = []
    for obj in pins:
        props = tab._part_properties(obj)
        centres.append(props.center_of_mass)
    # click the side of each pin facing the camera, half way up
    for cx, cy, cz in centres:
        _click(tab, qtbot, (cx - 2.9 * 0.7071, cy - 2.9 * 0.7071, cz))
    m = _last(tab)
    assert m.kind == MeasureKind.MIN_DISTANCE
    assert m.values["distance"] == pytest.approx(44, abs=1e-6)

    window.set_measure_mode("part")
    block = next(o for o in tab.viewer.objects if o.node.name == "Block_A")
    _click(tab, qtbot, (5, 0, 5))
    m = _last(tab)
    assert m.kind == MeasureKind.PART
    assert m.name == block.node.name
    assert m.values["volume"] == pytest.approx(16000, rel=1e-9)
    assert (m.values["size_x"], m.values["size_y"], m.values["size_z"]) == pytest.approx((40, 20, 20))


def test_list_rename_hide_delete_units_and_csv(window, qtbot, data_dir, tmp_path):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    window.set_measure_mode("edge")
    _click(tab, qtbot, (10, 0, 20))
    _click(tab, qtbot, (20, 10, 20))
    panel = window.measure_panel
    assert panel.cards.card_count() == 2
    panel.cards.renamed.emit(panel.cards.cards[0].uid, "Top edge")
    assert tab.measurements.items[0].name == "Top edge"
    panel.cards.visibilityToggled.emit(panel.cards.cards[0].uid, False)
    assert not tab.measurements.items[0].visible
    # unit chip: inch with 2 decimals
    panel.unit_chip._choose("in", 2)
    assert window.settings.get("units/length") == "in"
    assert panel.unit_chip.text().startswith("in")
    assert panel.card_values()[1] == "L 0.79 in"
    path = panel.export_csv(str(tmp_path / "m.csv"))
    rows = list(csv.reader(path.open(encoding="utf-8-sig"), delimiter=","))
    assert rows[1][0] == "Top edge" and rows[1][2] == "0.79" and rows[1][3] == "in"
    panel.cards.select([panel.cards.cards[1].uid])
    panel.delete_selected()
    assert [m.name for m in tab.measurements.items] == ["Top edge"]


def test_escape_cancels_and_stops(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    window.set_measure_mode("distance")
    _click(tab, qtbot, (20, 0, 20))
    assert len(tab.measure_tool.picks) == 1
    window.escape()
    assert tab.measure_tool.picks == [] and tab.measure_tool.active
    window.escape()
    assert not tab.measure_tool.active and window.act_navigate.isChecked()


def test_section_plane_caps_and_measuring_on_cut(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cylinder_hole.step", 1)
    section = tab.section
    index = section.add_axis_plane("z")
    assert index == 0
    assert section.planes[0].offset == pytest.approx(20, abs=1.0)  # middle of the model
    section.set_offset(0, 20.0)
    section.update_outlines(blocking=True)
    assert len(section._outlines) == 1
    # the panel shows the plane
    window.open_panel("section")
    assert len(window.section_panel._rows) == 1
    assert window.section_panel._rows[0].spin.value() == pytest.approx(20)

    tab.viewer.set_standard_view("top")
    tab.viewer.fit_all()
    qtbot.wait(100)
    # measure on the cut: the cut outline circles give the diameters
    window.set_measure_mode("edge")
    _click(tab, qtbot, (0, 15, 20))
    assert _last(tab).values["diameter"] == pytest.approx(30, abs=1e-3)
    _click(tab, qtbot, (5, 0, 20))
    assert _last(tab).values["diameter"] == pytest.approx(10, abs=1e-3)
    # distance between two points on the filled cut surface (not on an edge)
    window.set_measure_mode("distance")
    _click(tab, qtbot, (9, 0, 20))
    _click(tab, qtbot, (-9, 0, 20))
    m = _last(tab)
    assert abs(m.values["dz"]) < 1e-6
    assert m.points[0][2] == pytest.approx(20, abs=1e-6)
    assert m.values["distance"] == pytest.approx(18, abs=0.5)

    # flip and remove
    section.set_flipped(0, True)
    assert not section.planes[0].kept((0, 0, 0)) and section.planes[0].kept((0, 0, 30))
    assert len(section.planes) == 1
    section.add_axis_plane("x")
    section.add_axis_plane("y")
    assert section.add_axis_plane("z") is None  # at most three planes
    assert not window.section_panel.add_buttons["x"].isEnabled()
    section.clear()
    assert section.planes == [] and section.drag_tool not in tab.viewer.tools


def test_section_plane_drag(window, qtbot, data_dir):
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    section = tab.section
    section.add_axis_plane("x")
    tab.viewer.set_standard_view("front")
    tab.viewer.fit_all()
    qtbot.wait(100)
    start = section.planes[0].offset
    corners = section.frame_corners()[0][1]
    edge_mid = [(a + b) / 2 for a, b in zip(corners[0], corners[3])]
    pos = _screen(tab, edge_mid)
    if not tab.viewer.rect().contains(pos):
        edge_mid = [(a + b) / 2 for a, b in zip(corners[0], corners[1])]
        pos = _screen(tab, edge_mid)
    QTest.mousePress(tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseMove(tab.viewer, pos + QPoint(40, 0))
    QTest.mouseRelease(
        tab.viewer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos + QPoint(40, 0)
    )
    assert section.planes[0].offset > start + 1.0


def test_eye_button_keeps_the_card(window, qtbot, data_dir):
    """Hiding/showing with the mouse must not delete the clicked card (crashed on Windows)."""
    tab = _open(window, qtbot, data_dir / "cube.step", 1)
    window.set_measure_mode("edge")
    _click(tab, qtbot, (10, 0, 20))
    cards = window.measure_panel.cards
    card = cards.cards[0]
    presentation = tab.measurements._presentations[tab.measurements.items[0].uid]
    for visible in (False, True, False, True):
        QTest.mouseClick(card.eye, Qt.MouseButton.LeftButton)
        qtbot.wait(50)
        assert tab.measurements.items[0].visible is visible
        assert presentation.visible is visible and presentation.objects  # label hidden, not deleted
        assert cards.cards[0] is card  # same card object: nothing was deleted
    # rename in place: Enter saves
    cards.request_edit(card.uid)
    assert card.editor is not None
    card.editor.setText("Edge")
    QTest.keyClick(card.editor, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: tab.measurements.items[0].name == "Edge", timeout=2000)
    assert cards.cards[0] is card and card.title.text() == "Edge"
    # Del key deletes the selected card
    cards.click_card(card.uid, False)
    cards.delete_action.trigger()
    assert not tab.measurements.items
    assert cards.currentWidget() is cards.empty
