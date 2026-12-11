"""M2 tests: model tree, search, show/hide/isolate, selection sync, properties, theme.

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


@pytest.fixture
def window(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from cadviewer.ui.main_window import MainWindow
    from cadviewer.utils.settings import Settings

    settings = Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    win = MainWindow(settings)
    qtbot.addWidget(win)
    win.resize(1200, 800)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.close()


@pytest.fixture
def assembly(window, qtbot, data_dir):
    window.open_files([str(data_dir / "assembly.step")])

    def loaded():
        tab = window.current_tab()
        assert tab is not None and tab.documents and not window.loader.active
        assert len(tab.viewer.objects) == 4
        assert all(o.ais is not None for o in tab.viewer.objects)

    qtbot.waitUntil(loaded, timeout=120_000)
    qtbot.waitUntil(lambda: window.current_tab().viewer.initialized, timeout=10_000)
    return window.current_tab()


def _ref(scene, name):
    return next(r for r in scene.all_refs() if scene.node(r).name == name)


def _visible_names(scene):
    return sorted(o.node.name for o in scene.viewer.objects if o.visible)


def test_tree_shows_assembly_structure(window, assembly):
    view = window.tree_panel.current_view()
    assert view is not None
    root = view.topLevelItem(0)
    assert root.text(0) == "TestAssembly"
    names = {root.child(i).text(0) for i in range(root.childCount())}
    assert names == {"Block_A", "Block_B", "PinGroup"}


def test_search_finds_parts_by_name(window, assembly, qtbot):
    window.tree_panel.search.setText("pin:")
    scene = assembly.scene
    names = sorted(scene.node(r).name for r in scene.selected)
    assert names == ["Pin:1", "Pin:2"]
    view = window.tree_panel.current_view()
    assert view.item_for(_ref(scene, "Block_A")).isHidden()
    assert not view.item_for(_ref(scene, "Pin:1")).isHidden()
    # highlighted in the 3D view
    assert len(assembly.viewer.selected_objects()) == 2
    window.tree_panel.search.setText("")
    assert not view.item_for(_ref(scene, "Block_A")).isHidden()
    window.tree_panel.search.setText("nothing like this")
    assert window.tree_panel.match_label.text() == "No matches"


def test_hide_isolate_show_all_invert(window, assembly):
    scene = assembly.scene
    all_names = ["Block_A", "Block_B", "Pin:1", "Pin:2"]
    assert _visible_names(scene) == all_names

    scene.select([_ref(scene, "Block_A")])
    window.hide_selected()
    assert _visible_names(scene) == ["Block_B", "Pin:1", "Pin:2"]

    window.show_all()
    assert _visible_names(scene) == all_names

    scene.select([_ref(scene, "Block_B")])
    window.isolate_selected()
    assert _visible_names(scene) == ["Block_B"]

    window.invert_visibility()
    assert _visible_names(scene) == ["Block_A", "Pin:1", "Pin:2"]

    window.show_all()
    # hiding a parent hides its children; the tree checkbox follows
    from PySide6.QtCore import Qt

    view = window.tree_panel.current_view()
    view.item_for(_ref(scene, "PinGroup")).setCheckState(0, Qt.CheckState.Unchecked)
    assert _visible_names(scene) == ["Block_A", "Block_B"]
    view.item_for(_ref(scene, "PinGroup")).setCheckState(0, Qt.CheckState.Checked)
    assert _visible_names(scene) == all_names


def test_keyboard_shortcuts(window, assembly, qtbot):
    from PySide6.QtCore import Qt

    scene = assembly.scene
    scene.select([_ref(scene, "Pin:1")])
    window._update_actions()
    from PySide6.QtWidgets import QApplication

    window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is window, timeout=5000)
    qtbot.keyClick(assembly.viewer, Qt.Key.Key_I)
    assert _visible_names(scene) == ["Pin:1"]
    qtbot.keyClick(assembly.viewer, Qt.Key.Key_H, Qt.KeyboardModifier.ShiftModifier)
    assert len(_visible_names(scene)) == 4
    scene.select([_ref(scene, "Block_A")])
    window._update_actions()
    qtbot.keyClick(assembly.viewer, Qt.Key.Key_H)
    assert "Block_A" not in _visible_names(scene)


def test_tree_selection_highlights_in_view_and_shows_properties(window, assembly):
    scene = assembly.scene
    view = window.tree_panel.current_view()
    view.item_for(_ref(scene, "Block_A")).setSelected(True)
    assert [o.node.name for o in assembly.viewer.selected_objects()] == ["Block_A"]
    props = window.properties
    rows = {
        props.table.topLevelItem(i).text(0): props.table.topLevelItem(i).text(1)
        for i in range(props.table.topLevelItemCount())
    }
    assert "Block_A" in props.title.text()
    assert rows["Volume"].startswith("16000.000")
    assert rows["Size (X × Y × Z)"].startswith("40.000 × 20.000 × 20.000")


def test_click_in_view_selects_in_tree(window, assembly, qtbot):
    from PySide6.QtCore import QPoint, Qt

    viewer = assembly.viewer
    viewer.set_standard_view("front")
    qtbot.wait(200)
    # Find a pixel that hits a part, then click it.
    hit = None
    for x in range(40, viewer.width() - 40, 25):
        pos = QPoint(x, viewer.height() // 2)
        if viewer.object_at(pos) is not None:
            hit = pos
            break
    assert hit is not None
    expected = viewer.object_at(hit).node.name
    qtbot.mouseMove(viewer, hit)
    qtbot.mouseClick(viewer, Qt.MouseButton.LeftButton, pos=hit)
    qtbot.waitUntil(lambda: bool(assembly.scene.selected), timeout=5000)
    view = window.tree_panel.current_view()
    selected = [view.scene.node(r).name for r in view.selected_refs()]
    assert selected and selected[0] == expected


def test_colour_transparency_and_theme(window, assembly):
    scene = assembly.scene
    ref = _ref(scene, "Block_B")
    scene.select([ref])
    window.toggle_transparent()
    assert scene.is_transparent([ref])
    window.toggle_transparent()
    assert not scene.is_transparent([ref])
    scene.set_color([ref], (0.0, 0.0, 1.0))
    assert scene.objects([ref])[0].color_override == (0.0, 0.0, 1.0)
    window.reset_color()
    assert scene.objects([ref])[0].color_override is None

    window.settings.set("ui/theme", "dark")
    window.apply_theme()
    assert window.dark
    window.settings.set("ui/theme", "light")
    window.apply_theme()
    assert not window.dark


def test_mesh_units_change_rescales(window, qtbot, data_dir):
    window.open_files([str(data_dir / "cube.stl")])
    qtbot.waitUntil(lambda: bool(window.current_tab() and window.current_tab().documents), timeout=60_000)
    tab = window.current_tab()
    window._on_mesh_units_changed(0, "cm")
    from cadviewer.core.geometry import bounding_box

    lo, hi = bounding_box([n.shape for n in tab.documents[0].leaf_nodes()])
    assert abs((hi[0] - lo[0]) - 200.0) < 1e-6  # 20 "cm" = 200 mm


def test_settings_dialog_applies(window, assembly):
    from cadviewer.ui.dialogs.settings import SettingsDialog

    dialog = SettingsDialog(window.settings, window)
    dialog.unit.setCurrentIndex(dialog.unit.findData("in"))
    dialog.decimals.setValue(2)
    dialog.mouse.setCurrentIndex(dialog.mouse.findData("middle_rotate"))
    dialog._save()
    window.apply_settings()
    assert window.properties.unit == "in" and window.properties.decimals == 2
    assert assembly.viewer._mouse_preset == "middle_rotate"
    assert window.settings.get("units/length") == "in"


def test_german_user_interface(qtbot, tmp_path, qapp):
    from PySide6.QtCore import QSettings

    from cadviewer.ui.i18n import install_translators
    from cadviewer.ui.main_window import MainWindow
    from cadviewer.utils.settings import Settings

    install_translators(qapp, "de")
    try:
        settings = Settings(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
        win = MainWindow(settings)
        qtbot.addWidget(win)
        menus = [a.text() for a in win.menuBar().actions()]
        assert menus[:3] == ["&Datei", "&Bearbeiten", "&Ansicht"]
        assert win.tree_dock.windowTitle() == "Modellbaum"
        win.close()
    finally:
        install_translators(qapp, "en")


def test_about_and_licences(window):
    from cadviewer.ui.dialogs.about import AboutDialog, LicencesDialog

    about = AboutDialog(window)
    from PySide6.QtWidgets import QLabel

    assert any("Ideas by OKO3D" in w.text() for w in about.findChildren(QLabel))
    lic = LicencesDialog(about)
    names = [lic.list.item(i).text() for i in range(lic.list.count())]
    assert "THIRD PARTY NOTICES" in names and "LGPL-3.0" in names and "TablerIcons-MIT" in names
    assert names[0] == "CAD Viewer (MIT)" and "MIT License" in lic.view.toPlainText()
    lic.list.setCurrentRow(names.index("THIRD PARTY NOTICES"))
    assert "Open CASCADE" in lic.view.toPlainText()
