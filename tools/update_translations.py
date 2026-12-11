"""Update the translation sources (.ts) and compile them (.qm).

Run in the activated environment::

    python tools/update_translations.py            # collect texts and compile
    python tools/update_translations.py --compile  # only compile after translating

Translate the new texts in between with Qt Linguist (``linguist`` / ``linguist6`` /
``pyside6-linguist``, whichever your installation provides).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "cadviewer" / "resources" / "translations"
LANGUAGES = ["de", "sl"]


def find_tool(name: str) -> str:
    """Locate a Qt tool (conda names it ``name6`` on Linux/macOS, ``name`` on Windows)."""
    candidates = [f"{name}6", name, f"pyside6-{name}"]
    extra_dirs = [Path(sys.prefix) / "Library" / "bin", Path(sys.prefix) / "bin"]
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            return found
        for folder in extra_dirs:
            for suffix in ("", ".exe"):
                path = folder / f"{candidate}{suffix}"
                if path.is_file():
                    return str(path)
    raise SystemExit(f"Qt tool '{name}' not found. Activate the cadviewer environment first.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compile", action="store_true", help="only compile .ts to .qm")
    args = parser.parse_args()
    ts_files = [str(FOLDER / f"cadviewer_{lang}.ts") for lang in LANGUAGES]
    if not args.compile:
        lupdate = find_tool("lupdate")
        for lang, ts in zip(LANGUAGES, ts_files):
            subprocess.run(
                [
                    lupdate,
                    "-extensions",
                    "py",
                    "-no-obsolete",
                    "-locations",
                    "none",
                    "-source-language",
                    "en",
                    "-target-language",
                    lang,
                    str(ROOT / "cadviewer"),
                    "-ts",
                    ts,
                ],
                check=True,
            )
    subprocess.run([find_tool("lrelease"), *ts_files], check=True)


if __name__ == "__main__":
    main()
