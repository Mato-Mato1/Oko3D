"""Copy the licence texts of the bundled Python packages and list all packages.

Run in the activated build environment before packaging (the build scripts do this)::

    python tools/collect_licenses.py

Writes ``oko3d/resources/licenses/texts/<package>-LICENSE.txt`` for the main Python
packages and ``oko3d/resources/licenses/PACKAGES.txt`` with name, version and licence
of every package in the environment (read from conda's metadata when available).
"""

from __future__ import annotations

import json
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "oko3d" / "resources" / "licenses"

# Python distributions whose own licence file is copied.
PYTHON_PACKAGES = [
    "numpy", "scipy", "trimesh", "ezdxf", "openpyxl", "networkx", "rtree", "lxml", "manifold3d",
]


def copy_package_licenses() -> None:
    """Copy LICENSE files from the installed distributions."""
    texts = OUT / "texts"
    texts.mkdir(parents=True, exist_ok=True)
    for name in PYTHON_PACKAGES:
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            print(f"  {name}: not installed, skipped")
            continue
        files = [
            f
            for f in (dist.files or [])
            if Path(str(f)).name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))
        ]
        if not files:
            print(f"  {name}: no licence file found in the package")
            continue
        text = "\n\n".join(
            Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace") for f in files
        )
        (texts / f"{name}-LICENSE.txt").write_text(text, encoding="utf-8")
        print(f"  {name}: copied")
    python_license = Path(sys.base_prefix) / (
        "LICENSE.txt"
        if sys.platform == "win32"
        else f"lib/python{sys.version_info.major}.{sys.version_info.minor}/LICENSE.txt"
    )
    if python_license.is_file():
        (texts / "Python-PSF-LICENSE.txt").write_text(
            python_license.read_text(encoding="utf-8", errors="replace"), encoding="utf-8"
        )
        print("  python: copied")


def write_package_list() -> None:
    """List every package of the environment with its licence."""
    rows: list[tuple[str, str, str]] = []
    meta = Path(sys.prefix) / "conda-meta"
    if meta.is_dir():
        for f in sorted(meta.glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            rows.append(
                (data.get("name", f.stem), data.get("version", "?"), data.get("license") or "see package")
            )
    else:
        for dist in metadata.distributions():
            lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or "see package"
            rows.append((dist.metadata["Name"], dist.version, lic.splitlines()[0][:80]))
    rows.sort(key=lambda r: r[0].lower())
    width = max(len(r[0]) for r in rows) + 2
    lines = [
        "Packages in the environment this copy of Oko3D was built from",
        "(name, version, licence). Not every package is part of the installed program.",
        "",
    ]
    lines += [f"{n:<{width}}{v:<16}{lic}" for n, v, lic in rows]
    (OUT / "PACKAGES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  PACKAGES.txt: {len(rows)} packages")


if __name__ == "__main__":
    copy_package_licenses()
    write_package_list()
