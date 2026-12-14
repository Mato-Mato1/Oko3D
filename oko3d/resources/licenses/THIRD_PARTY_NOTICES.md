# Third-party software in Oko3D

Oko3D is built with the free, open-source components listed below. Each keeps its
own licence; the full licence texts are in the `texts` folder next to this file. The
complete list of packages in the build environment is in `PACKAGES.txt`.

| Component | Used for | Licence | Source code |
|---|---|---|---|
| Python | programming language | PSF License | https://www.python.org |
| Qt 6 | user interface | LGPL-3.0 | https://download.qt.io/official_releases/qt/ |
| PySide6 (Qt for Python) | Qt bindings | LGPL-3.0 | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| Open CASCADE Technology (OCCT) | exact geometry, 3D view | LGPL-2.1 with the Open CASCADE exception | https://github.com/Open-Cascade-SAS/OCCT |
| pythonocc-core | OCCT bindings | LGPL-3.0 | https://github.com/tpaviot/pythonocc-core |
| FreeType | text in the 3D view | FreeType License (FTL) | https://gitlab.freedesktop.org/freetype/freetype |
| FreeImage | image support in OCCT | FreeImage Public License (FIPL) | https://freeimage.sourceforge.io |
| trimesh | mesh files | MIT | https://github.com/mikedh/trimesh |
| numpy | numerics | BSD-3-Clause | https://github.com/numpy/numpy |
| scipy | numerics | BSD-3-Clause | https://github.com/scipy/scipy |
| ezdxf | DXF drawings | MIT | https://github.com/mozman/ezdxf |
| openpyxl | Excel export | MIT | https://foss.heptapod.net/openpyxl/openpyxl |
| manifold3d | mesh booleans (interference of mesh files) | Apache-2.0 | https://github.com/elalish/manifold |
| PyInstaller (bootloader) | starts the program | GPL-2.0 with the bootloader exception | https://github.com/pyinstaller/pyinstaller |
| networkx, rtree, lxml | helpers of trimesh | BSD / MIT / BSD | see `PACKAGES.txt` |
| Lucide | interface icons (`assets/ui-icons`) | ISC, © Lucide Icons and Contributors | https://lucide.dev |
| Inter | interface font (`assets/fonts`) | SIL Open Font License 1.1, © The Inter Project Authors | https://github.com/rsms/inter |

Portions of this software are copyright © The FreeType Project (www.freetype.org).
All rights reserved.

## LGPL components (Qt, PySide6, OCCT, pythonocc-core)

These libraries are used unchanged and as separate, dynamically loaded files (the DLL,
.so or .dylib files in the program folder). You may replace them with your own builds of
compatible versions. Their source code is available from the addresses above; on
request we also provide the exact source code of the versions used in this build.
