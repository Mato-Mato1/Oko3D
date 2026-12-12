<div align="center">

<img src="assets/icon/oko3d.png" alt="Oko3D logo" width="160">

# Oko3D

**3D CAD viewer for measuring, inspecting and comparing models**

[![Build](https://github.com/Mato-Mato1/Oko3D/actions/workflows/build.yml/badge.svg)](https://github.com/Mato-Mato1/Oko3D/actions/workflows/build.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)
![Version](https://img.shields.io/badge/version-1.0.0-2DB4D8.svg)

[Download](#download) · [Features](#features) · [Screenshots](#screenshots) · [User guide](docs/USER_GUIDE.md) · [Building from source](docs/BUILDING.md)

</div>

<img src="docs/images/main-window.png" alt="Oko3D main window with a bearing block assembly, the selected housing and a distance measurement">

Oko3D is a free desktop program for engineers and technicians who need to look at,
measure and check 3D CAD models without a full CAD system. It opens STEP, IGES, STL
and other open formats, and it **never changes the files you open**.

*Oko* is the Slovenian word for *eye*.

## Features

- **Open** STEP, IGES, BREP, STL, OBJ, PLY, 3MF, glTF/GLB, OFF and DXF files, with
  assembly structure, part names and colours. Several files in tabs.
- **Model tree** with search, show/hide, isolate, transparency and colours.
- **Measure** distances, edge lengths, radii and diameters, angles, minimum distances,
  areas, volumes and centres of mass, with snapping to corners and circle centres.
- **Section view** with up to three cut planes and filled cut surfaces.
- **Exploded view**, automatic or by dragging parts.
- **Notes, arrows and markups** on the model, and **saved views**. They are kept in a
  small file next to the model.
- **Bill of materials** with materials and weights, exported to Excel or CSV.
- **Interference check** that finds overlapping and touching parts.
- **Compare two models** (also STEP against STL) with a colour map of the differences
  and a PDF or HTML report.
- **Export and batch conversion** between formats, for example STEP to STL.
- **Screenshots, printing and PDF** of the view with a title block.
- Light and dark theme, English, German and Slovenian.

## Screenshots

| Measuring | Section view |
|---|---|
| <img src="docs/images/measure.png" alt="Measure panel with two distance measurements"> | <img src="docs/images/section.png" alt="Section plane through the bearing block with red cut surfaces"> |
| **Comparing two versions of a part** | **Bill of materials** |
| <img src="docs/images/compare.png" alt="Colour map showing an added boss in red"> | <img src="docs/images/bill-of-materials.png" alt="Bill of materials panel with weights"> |
| **Exploded view, light theme** | |
| <img src="docs/images/exploded-light.png" alt="Exploded bearing block in the light theme"> | |

## Download

Download the file for your system from the
[**Releases**](https://github.com/Mato-Mato1/Oko3D/releases) page.

| System | File | How to install |
|---|---|---|
| Windows 10 / 11 (64-bit) | `Oko3D_Setup.exe` | Double-click it and follow the steps. |
| macOS 12 or newer | `Oko3D.dmg` | Open it and drag Oko3D into Applications. |
| Linux (Ubuntu 22.04 or newer) | `Oko3D.AppImage` | Make it executable (`chmod +x Oko3D.AppImage`) and double-click it. |

**Security warnings on first start.** The installers are not signed with a paid
certificate, so your system warns you once:

- **Windows:** "Windows protected your PC": click **More info**, then **Run anyway**.
- **macOS:** "cannot be opened": right-click Oko3D in Applications, choose **Open**,
  then **Open** again. Or go to **System Settings > Privacy & Security > Open Anyway**.
- **Linux:** if nothing happens, install `libfuse2` (`sudo apt install libfuse2`).

The Windows installer can make Oko3D open STEP, STL and the other model files by
double-click (a checkbox during setup). You can remove Oko3D in **Settings > Apps**.

## Getting started

1. Start Oko3D and drag a model file into the window, or click the welcome screen to choose one.
2. Turn the view with the left mouse button, move it with the middle button and zoom
   with the wheel. Press **F** to fit the whole model.
3. Pick a tool on the left: model tree, measure, section, explode, notes, saved views,
   bill of materials, interference or compare.
4. Press **Ctrl+K** and type to find any command.

| Key | Action | Key | Action |
|---|---|---|---|
| Ctrl+O | Open a file | H / Shift+H | Hide selected / show all |
| F | Fit all | I | Isolate selected |
| Ctrl+0 … 6 | Standard views | S | Section view |
| P | Perspective on/off | X | Exploded view |
| Ctrl+K | Search commands | Ctrl+B | Bill of materials |
| Ctrl+E | Export | Ctrl+P | Print the view |

All shortcuts are listed in **Help > Keyboard Shortcuts**. The
[user guide](docs/USER_GUIDE.md) explains every tool.

## Supported file formats

| Type | Formats | Open | Export |
|---|---|---|---|
| Exact 3D geometry | STEP (.step, .stp), IGES (.iges, .igs), BREP (.brep) | yes | yes |
| 3D mesh | STL, OBJ, PLY, 3MF, glTF/GLB, OFF | yes | yes (not OFF) |
| 2D drawing | DXF | yes | no |

A mesh (for example STL) cannot be turned back into exact STEP geometry; Oko3D says so
instead of making a poor copy.

## Building from source

Oko3D is written in Python with Qt (PySide6) and OpenCASCADE (pythonocc-core).
[docs/BUILDING.md](docs/BUILDING.md) explains how to run it from source, run the tests
and build the installers for Windows, macOS and Linux.

## Contributing

Bug reports and ideas are welcome in [Issues](https://github.com/Mato-Mato1/Oko3D/issues).
For a bug, please add the Oko3D version (**Help > About**), your operating system and,
if possible, the log file (**Help > Open Log Folder**).

## Licence

Oko3D is free software under the [MIT licence](LICENSE): you may use, change and
share it, also commercially.

It is built only with free, open-source components: Python, Qt for Python (PySide6),
OpenCASCADE (pythonocc-core), trimesh, NumPy, SciPy, ezdxf, manifold3d and openpyxl,
with Lucide icons and the Inter font. Their licences are listed in
**Help > About > Licences** and in
[THIRD_PARTY_NOTICES.md](oko3d/resources/licenses/THIRD_PARTY_NOTICES.md).
