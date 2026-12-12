"""Carrying over settings and data from the earlier program name (CAD Viewer → Oko3D)."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from oko3d.utils.migration import DONE_KEY, migrate


def _ini(path) -> QSettings:
    return QSettings(str(path), QSettings.Format.IniFormat)


def test_old_settings_and_data_are_copied_once(tmp_path):
    old = _ini(tmp_path / "old.ini")
    old.setValue("ui/theme", "dark")
    old.setValue("files/recent", ["C:/models/a.step", "C:/models/b.stl"])
    old.setValue("window/geometry", b"\x01\x02\x03")
    old.sync()
    old_dir, new_dir = tmp_path / "old_data", tmp_path / "new_data"
    (old_dir / "sidecars").mkdir(parents=True)
    (old_dir / "sidecars" / "x.step.1234.cadview.json").write_text("{}", encoding="utf-8")
    (old_dir / "thumbnails").mkdir()
    (old_dir / "thumbnails" / "t.png").write_bytes(b"png")
    (old_dir / "logs").mkdir()
    (old_dir / "logs" / "cadviewer.log").write_text("old log", encoding="utf-8")

    new = _ini(tmp_path / "new.ini")
    result = migrate(new, old, old_dir, new_dir)
    assert result.ran and result.settings == 3 and result.files == 2
    assert new.value("ui/theme") == "dark"
    assert list(new.value("files/recent")) == ["C:/models/a.step", "C:/models/b.stl"]
    assert bytes(new.value("window/geometry")) == b"\x01\x02\x03"
    assert (new_dir / "sidecars" / "x.step.1234.cadview.json").exists()
    assert (new_dir / "thumbnails" / "t.png").read_bytes() == b"png"
    assert not (new_dir / "logs").exists()  # old logs stay with the old program
    # the old data is untouched
    assert old.value("ui/theme") == "dark" and (old_dir / "logs" / "cadviewer.log").exists()

    # a second start does nothing, even if the old settings change
    old.setValue("ui/theme", "light")
    new.setValue("ui/theme", "system")
    again = migrate(new, old, old_dir, new_dir)
    assert not again.ran and new.value("ui/theme") == "system"


def test_new_values_are_not_overwritten(tmp_path):
    old, new = _ini(tmp_path / "old.ini"), _ini(tmp_path / "new.ini")
    old.setValue("ui/theme", "dark")
    new.setValue("ui/theme", "light")
    migrate(new, old, None, None)
    assert new.value("ui/theme") == "light"


def test_without_old_data_it_only_marks_itself_done(tmp_path):
    old, new = _ini(tmp_path / "old.ini"), _ini(tmp_path / "new.ini")
    result = migrate(new, old, tmp_path / "missing", tmp_path / "new_data")
    assert result.ran and result.settings == 0 and result.files == 0
    assert new.value(DONE_KEY) in (True, "true")
    assert new.allKeys() == [DONE_KEY]


def test_icon_files_are_renamed_without_touching_their_content(tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "rename_icons", Path(__file__).resolve().parents[1] / "tools" / "rename_icons.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("cadviewer.ico", "cadviewer.png", "cadviewer_small.svg", "cadviewer_16.svg", "other.txt"):
        (tmp_path / name).write_bytes(name.encode())
    (tmp_path / "oko3d.png").write_bytes(b"already new")
    done = module.rename_icons(tmp_path)
    assert sorted(new.name for _, new in done) == ["oko3d.ico", "oko3d_16.svg", "oko3d_small.svg"]
    assert (tmp_path / "oko3d.ico").read_bytes() == b"cadviewer.ico"
    assert (tmp_path / "oko3d.png").read_bytes() == b"already new"  # never overwritten
    assert (tmp_path / "cadviewer.png").exists() and (tmp_path / "other.txt").exists()
    assert module.rename_icons(tmp_path) == []  # running it again changes nothing
