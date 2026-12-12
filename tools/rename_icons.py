"""Renames the icon files from the program's earlier name to the new one, once.

    python tools/rename_icons.py

``assets/icon/cadviewer.ico`` becomes ``assets/icon/oko3d.ico``, and likewise for
``.icns``, ``.png``, ``.svg``, ``cadviewer_small.svg``, ``cadviewer_16.svg`` and any
other file whose name starts with ``cadviewer``. Only the names change; the files'
contents (the artwork) are not touched. A file that already exists under the new name
is never overwritten. The build scripts run this automatically.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oko3d.app_info import APP_ID, LEGACY_ICON_PREFIX  # noqa: E402


def rename_icons(folder: Path) -> list[tuple[Path, Path]]:
    """Rename ``<old prefix>*`` files in ``folder``; returns the (old, new) pairs done."""
    done = []
    if not folder.is_dir():
        return done
    for old in sorted(folder.iterdir()):
        if not (old.is_file() and old.name.startswith(LEGACY_ICON_PREFIX)):
            continue
        new = old.with_name(APP_ID + old.name[len(LEGACY_ICON_PREFIX) :])
        if new.exists():
            continue
        old.rename(new)
        done.append((old, new))
    return done


def main() -> int:
    folder = ROOT / "assets" / "icon"
    done = rename_icons(folder)
    for old, new in done:
        print(f"  {old.name}  ->  {new.name}")
    missing = [k for k in ("ico", "icns", "png", "svg") if not (folder / f"{APP_ID}.{k}").exists()]
    if missing:
        print(f"Note: no {', '.join(APP_ID + '.' + k for k in missing)} in {folder}")
    elif not done:
        print("The icon files already have their new names.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
