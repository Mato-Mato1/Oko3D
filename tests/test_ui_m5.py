"""M5 tests in the real window: BOM, interference check, export and batch conversion.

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

from PySide6.QtWidgets import QDialog, QFileDialog  # noqa: E402

from cadviewer.core.bom import Material  # noqa: E402
from cadviewer.core.interference import OVERLAP  # noqa: E402
from cadviewer.core.io import load_model  # noqa: E402
from cadviewer.core.properties import node_properties  # noqa: E402
from cadviewer.core.sidecar import load_sidecar  # noqa: E402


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
    return window.current_tab()


def test_interference_finds_overlap_and_isolates(window, qtbot, data_dir):
    """M5 acceptance: the deliberate overlap of the test assembly is found and shown."""
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    window.act_interference.trigger()
    panel = window.interference_panel
    assert window.current_panel() == "interference"
    panel.run_button.click()
    qtbot.waitUntil(
        lambda: tab.interference_results is not None and not panel.runner.running, timeout=120_000
    )
    overlaps = [r for r in tab.interference_results if r.kind == OVERLAP]
    assert len(overlaps) == 1
    assert {overlaps[0].name_a, overlaps[0].name_b} == {"Block_A", "Block_B"}
    assert overlaps[0].volume == pytest.approx(4000.0, rel=1e-3)
    assert panel.cards.card_count() == len(tab.interference_results)

    row = next(i for i, r in enumerate(tab.interference_results) if r.kind == OVERLAP)
    panel.cards.click_card(str(row), False)
    qtbot.wait(100)
    visible = {tab.scene.node(r).name for r in tab.scene.all_refs() if tab.scene.is_visible(r)}
    assert "Block_A" in visible and "Block_B" in visible
    assert "Pin:1" not in visible and "Pin:2" not in visible
    assert tab.interference_overlay  # the red overlap body is shown

    csv = data_dir / "interference.csv"
    assert panel.export_csv(str(csv)) == csv
    text = csv.read_text(encoding="utf-8-sig")
    assert "Block_A" in text and "Block_B" in text

    panel.show_all_button.click()
    qtbot.wait(50)
    assert not tab.interference_overlay
    assert all(tab.scene.is_visible(r) for r in tab.scene.all_refs())


def test_bom_material_weight_and_excel(window, qtbot, data_dir):
    """M5 acceptance: the BOM shows the parts and exports to Excel; materials are saved."""
    import openpyxl

    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    window.act_bom.trigger()
    assert window.current_panel() == "bom"
    qtbot.waitUntil(lambda: window.bom_panel.cards.card_count() == 3, timeout=30_000)
    window.show_bom()  # the full table from the panel's "…" menu
    dialog = window.bom_dialog
    qtbot.waitUntil(lambda: bool(dialog.rows), timeout=30_000)
    names = {r.name: r for r in dialog.rows}
    assert set(names) == {"Block_A", "Block_B", "Pin"}
    assert names["Pin"].quantity == 2

    index = dialog.rows.index(names["Block_A"])
    dialog.set_material(index, Material("steel"))
    block = next(r for r in dialog.rows if r.name == "Block_A")
    assert block.weight == pytest.approx(16.0 * 7.85, rel=1e-3)  # 16 cm³ of steel, in grams

    xlsx = data_dir / "bom.xlsx"
    assert dialog.export_xlsx(str(xlsx)) == xlsx
    sheet = openpyxl.load_workbook(xlsx).active
    values = [c for row in sheet.iter_rows(values_only=True) for c in row if c is not None]
    assert "Block_A" in values and "Pin" in values

    tab.save_sidecar()
    data = load_sidecar(tab.documents[0].path)
    assert any(v.get("key") == "steel" for v in data.materials.values())

    # reopen: the material is still there
    window.close_tab(window.tabs.currentIndex())
    tab = _open(window, qtbot, data_dir / "assembly.step", 4)
    window.show_bom()
    qtbot.waitUntil(lambda: bool(window.bom_dialog.rows), timeout=30_000)
    block = next(r for r in window.bom_dialog.rows if r.name == "Block_A")
    assert block.material.key == "steel"
    window.bom_dialog.close()


def test_export_step_to_stl(window, qtbot, data_dir, monkeypatch):
    """M5 acceptance: File > Export writes the STEP model as STL."""
    from cadviewer.ui.dialogs import export as export_dialogs

    tab = _open(window, qtbot, data_dir / "cylinder_hole.step", 1)
    target = data_dir / "out" / "cylinder.stl"
    target.parent.mkdir()

    def fake_exec(dialog):
        index = next(
            i for i in range(dialog.format.count()) if ".stl" in dialog.format.itemData(i).extensions
        )
        dialog.format.setCurrentIndex(index)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(export_dialogs.ExportDialog, "exec", fake_exec)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    window.export_dialog()
    qtbot.waitUntil(lambda: window._export_job is None and target.exists(), timeout=60_000)
    original = node_properties(tab.documents[0].root, tab.documents[0])
    exported = load_model(target)
    props = node_properties(exported.root, exported)
    assert props.volume == pytest.approx(original.volume, rel=5e-3)


def test_export_dialog_explains_mesh_to_step(window, qtbot, data_dir):
    from cadviewer.ui.dialogs.export import ExportDialog

    tab = _open(window, qtbot, data_dir / "cube.stl", 1)
    dialog = ExportDialog(tab.documents, False, window.settings, window)
    index = next(i for i in range(dialog.format.count()) if ".step" in dialog.format.itemData(i).extensions)
    dialog.format.setCurrentIndex(index)
    ok = dialog.buttons.button(dialog.buttons.StandardButton.Ok)
    assert not ok.isEnabled()
    assert dialog.explanation.text()
    index = next(i for i in range(dialog.format.count()) if ".obj" in dialog.format.itemData(i).extensions)
    dialog.format.setCurrentIndex(index)
    assert ok.isEnabled()
    assert not dialog.selection.isEnabled()


def test_batch_dialog_converts_folder(window, qtbot, data_dir, tmp_path):
    from cadviewer.ui.dialogs.export import BatchDialog

    source = tmp_path / "batch_in"
    source.mkdir()
    for name in ("cube.step", "cylinder_hole.step"):
        (source / name).write_bytes((data_dir / name).read_bytes())
    (source / "broken.step").write_text("not a step file")
    out = tmp_path / "batch_out"
    dialog = BatchDialog(window.settings, None, window)
    dialog.input.setText(str(source))
    dialog.output.setText(str(out))
    index = next(i for i in range(dialog.format.count()) if ".stl" in dialog.format.itemData(i).extensions)
    dialog.format.setCurrentIndex(index)
    assert len(dialog.files()) == 3
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.summary_result is not None, timeout=120_000)
    assert dialog.summary_result.succeeded == 2
    assert dialog.summary_result.failed == 1
    assert (out / "cube.stl").exists() and (out / "cylinder_hole.stl").exists()
    assert dialog.list.count() == 3
    qtbot.waitUntil(lambda: dialog.close_button.isEnabled(), timeout=5_000)
    dialog.close()
