"""M6 tests in the real window: similarity check, colour map and report.

Need a display with OpenGL (on Linux without one: ``xvfb-run -a pytest``).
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

from cadviewer.core.compare import NONE, ONLY_B, POINTS  # noqa: E402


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


def _open_pair(window, qtbot, first, second):
    window.open_files([str(first)])
    qtbot.waitUntil(
        lambda: window.current_tab() is not None and bool(window.current_tab().documents), timeout=120_000
    )
    qtbot.waitUntil(lambda: not window.loader.active, timeout=120_000)
    window.open_files([str(second)], add_to_current=True)
    qtbot.waitUntil(
        lambda: len(window.current_tab().documents) == 2 and not window.loader.active, timeout=120_000
    )
    return window.current_tab()


def _run(window, qtbot):
    panel = window.compare_panel
    panel.run_button.click()
    qtbot.waitUntil(lambda: not panel.runner.running, timeout=180_000)
    return panel.state.result


def test_panel_needs_two_models(window, qtbot, data_dir):
    window.open_files([str(data_dir / "cube.step")])
    qtbot.waitUntil(
        lambda: window.current_tab() is not None and bool(window.current_tab().documents), timeout=120_000
    )
    window.act_compare.trigger()
    panel = window.compare_panel
    assert window.current_panel() == "compare"
    assert panel.empty.isVisible() and not panel.body.isVisible()
    assert panel.add_button.isEnabled()


def test_modified_copy_shows_change_in_red(window, qtbot, data_dir, tmp_path):
    """M6 acceptance: the boss added in the modified copy is found and coloured red."""
    tab = _open_pair(window, qtbot, data_dir / "cylinder_hole.step", data_dir / "cylinder_hole_modified.stl")
    window.act_compare.trigger()
    panel = window.compare_panel
    assert panel.body.isVisible()
    assert panel.row_a.combo.currentText() == "cylinder_hole.step"
    assert panel.row_b.combo.currentText() == "cylinder_hole_modified.stl"
    result = _run(window, qtbot)
    assert result is not None, panel.status.text()
    assert 97.0 < result.score < 100.0
    assert result.max_deviation == pytest.approx(3.0, abs=0.05)
    assert result.regions[0].kind == ONLY_B
    assert panel.region_cards.card_count() == len(result.regions)

    # the colour map replaces the models; red pieces exist
    display = tab.compare_display
    assert display.active and tab.viewer.suspended
    assert display._objects
    panel.region_cards.click_card("0", False)
    qtbot.wait(50)
    assert display._region_objects

    for view in ("overlay", "side", "map"):
        panel.view_buttons[view].click()
        qtbot.wait(30)
        assert display.active and panel.state.view == view
    panel.transparency.setValue(70)

    # a looser tolerance re-evaluates at once without comparing again
    panel.tolerance.setValue(5.0)
    assert panel.state.result.score == pytest.approx(100.0)
    assert panel.state.result.regions == []
    panel.tolerance.setValue(0.1)
    assert panel.state.result.score == pytest.approx(result.score)

    html = panel.export_report("html", str(tmp_path / "report.html"))
    text = html.read_text(encoding="utf-8")
    assert "data:image/png;base64," in text and "cylinder_hole_modified.stl" in text
    assert text.count("<img") == 3
    pdf = panel.export_report("pdf", str(tmp_path / "report.pdf"))
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 20_000
    assert display.active  # the report screenshots do not change what is shown

    # closing the panel shows the normal models again
    window.close_panel()
    assert not display.active and not tab.viewer.suspended
    window.act_compare.trigger()
    assert display.active


def test_identical_models_score_100(window, qtbot, data_dir):
    """M6 acceptance: identical parts score 100 %."""
    _open_pair(window, qtbot, data_dir / "cylinder_hole.step", data_dir / "cylinder_hole.step")
    window.act_compare.trigger()
    panel = window.compare_panel
    panel.align_buttons[NONE].click()
    result = _run(window, qtbot)
    assert result.score == pytest.approx(100.0)
    assert result.max_deviation < 1e-6
    assert panel.region_cards.card_count() == 0


def test_point_picking_and_swap(window, qtbot, data_dir):
    tab = _open_pair(window, qtbot, data_dir / "cube.step", data_dir / "cube.stl")
    window.act_compare.trigger()
    panel = window.compare_panel
    panel.align_buttons[POINTS].click()
    assert panel.points_box.isVisible() and not panel.run_button.isEnabled()

    tool = tab.compare_points
    a_objs = tool._objects(panel.state.a)
    b_objs = tool._objects(panel.state.b)
    before = [o.color_override for o in a_objs + b_objs]
    panel.pick_button.click()
    assert tool.active and any(b_objs[0].offset)
    for p in ((0, 0, 0), (20, 0, 0), (0, 20, 20)):
        panel.state.points_a.append(p)
        panel.state.points_b.append(p)
    tool.changed.emit()
    panel.pick_button.click()  # stop picking: colours and positions are restored
    assert not tool.active
    assert [o.color_override for o in a_objs + b_objs] == before
    assert not any(b_objs[0].offset)
    assert panel.run_button.isEnabled()
    result = _run(window, qtbot)
    assert result.score == pytest.approx(100.0)

    names = (panel.row_a.combo.currentText(), panel.row_b.combo.currentText())
    panel.swap_button.click()
    assert (panel.row_a.combo.currentText(), panel.row_b.combo.currentText()) == names[::-1]
    assert panel.state.result is None and not tab.compare_display.active
