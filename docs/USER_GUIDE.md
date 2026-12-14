# Oko3D user guide

Oko3D lets you open, measure and check 3D CAD models. It never changes the files you open.

You can use it in two ways:

* **Desktop app** for Windows, macOS and Linux, with all the tools.
* **Oko3D Online** at [oko3d.com/viewer](https://oko3d.com/viewer/), which runs in the
  browser with no install and has the basic tools.

<img src="images/main-window.png" alt="Oko3D main window with an assembly and a distance measurement">

## 1. Get Oko3D

**Online:** open [oko3d.com/viewer](https://oko3d.com/viewer/). Your file is read on your own
computer and is never uploaded.

**Desktop:** download the file for your system from the
[latest release](https://github.com/Mato-Mato1/Oko3D/releases/latest).

| System | File | Install |
|---|---|---|
| Windows 10 / 11 | `Oko3D_Setup.exe` | Double-click it and follow the steps. |
| macOS 12 or newer | `Oko3D.dmg` | Open it and drag Oko3D into Applications. |
| Linux (Ubuntu 22.04 or newer) | `Oko3D.AppImage` | Make it executable (`chmod +x Oko3D.AppImage`), then double-click it. |

The installers are not signed with a paid certificate, so your system warns you once:

* **Windows** says "Windows protected your PC": click **More info**, then **Run anyway**.
* **macOS** says the app "cannot be opened": right-click Oko3D in Applications, choose
  **Open**, then **Open** again (or **System Settings > Privacy & Security > Open Anyway**).
* **Linux:** if nothing happens, install `libfuse2` (`sudo apt install libfuse2`).

## 2. Quick start

1. Drag a model file into the window, or click the welcome screen to choose one.
   Online you can also click **Try a sample model**.
2. Turn the model with the left mouse button, move it with the middle button, zoom with the wheel.
3. Press **F** to see the whole model.
4. Pick a tool from the icons on the left (model tree, measure, section, explode, …).
5. Desktop only: press **Ctrl+K** and type to find any command.

## 3. Open files

* **Drag and drop** a file onto the window, or use **Ctrl+O**.
* Desktop: each file opens in its own tab. **Ctrl+Shift+O** adds a file to the current tab
  (needed for comparing and interference checks). Recent files are on the welcome screen.

| | Formats |
|---|---|
| Desktop | STEP, IGES, BREP, STL, OBJ, PLY, 3MF, glTF/GLB, OFF, DXF |
| Online | STEP, IGES, BREP, STL, OBJ, PLY, 3MF, glTF/GLB |

## 4. Mouse and keyboard

| Action | How |
|---|---|
| Rotate | Left drag |
| Pan | Middle drag |
| Zoom | Mouse wheel (zooms to the cursor) |
| Select a part | Click it; Ctrl+click adds more |
| Set the rotation centre | Double-click on the model |
| Fit all | **F** |
| Clear selection / cancel | **Esc** |

Desktop shortcuts you will use most:

| Key | Action | Key | Action |
|---|---|---|---|
| Ctrl+1 … 6, Ctrl+0 | Standard views, isometric | H / Shift+H | Hide selected / show all |
| P | Perspective on/off | I | Isolate selected |
| D | Measure distance | S | Section view |
| X | Exploded view | Ctrl+B | Bill of materials |
| Ctrl+E | Export | Ctrl+P | Print |

All shortcuts are in **Help > Keyboard Shortcuts** (desktop) or behind the keyboard icon
on the left (online, where **M** starts measuring).

## 5. Main tools

**Model tree.** Shows the parts of the model. Click a part to select it, click the eye to hide
it, type in the search box to find parts. In the desktop app, right-click a part for isolate,
transparency and colour. The panel on the right shows the size, volume and area of what is selected.

**Measure.** Click two points to get the distance. Points snap to corners and circle centres.
The desktop app also measures edge lengths, diameters, angles and the shortest distance
between two parts. Results stay on the model as labels.

**Section.** Click **X**, **Y** or **Z** to cut the model, then move the slider to move the cut.
The desktop app allows up to three cuts and a cut on a face you click.

**Explode.** Move the slider to pull the parts apart. In the desktop app you can also drag single parts.

**Screenshot.** The camera button saves the view as a PNG picture.

Only in the desktop app:

* **Notes and markups:** notes, arrows and circles on the model.
* **Saved views:** save the current view and get back to it with one click.
* **Bill of materials:** list of parts with quantity and weight, export to Excel or CSV.
* **Interference check:** finds parts that overlap or touch.
* **Compare:** shows the differences between two models as a colour map (green = same,
  red = different), with a PDF or HTML report.
* **Export:** save as STEP, STL, OBJ, 3MF and more. **File > Batch Conversion** converts a whole folder.
* **Print and PDF** of the view with a title block.

Notes, measurements, saved views and materials are saved automatically in a small file next
to the model (`model.step.oko3d.json`). Copy it with the model to share your notes.

## 6. Online or desktop?

| | Online | Desktop |
|---|---|---|
| Install | Not needed | Needed |
| Model tree, size, area, volume | Yes | Yes |
| Measure | Distance only | All measuring tools |
| Section | 1 plane | Up to 3 planes |
| Exploded view | Slider | Slider and drag parts |
| Screenshot | Yes | Yes, plus print and PDF |
| Notes, saved views, bill of materials, interference, compare, export | No | Yes |
| Several files in tabs | No | Yes |
| Very large models | Limited by the browser | Better |

## 7. Language and settings

Both versions are in **English, German and Slovenian**.

* **Online:** click **EN / DE / SL** in the top bar.
* **Desktop:** **⚙ Settings > General > Language**, then restart Oko3D.

Desktop settings (**⚙** or Ctrl+,) also set the theme (light or dark) and the units (mm, cm, m, inch).

## 8. Troubleshooting

| Problem | What to do |
|---|---|
| Windows or macOS will not start the app | See the security warnings in [Get Oko3D](#1-get-oko3d). |
| The Linux AppImage does nothing | Run `chmod +x Oko3D.AppImage` and install `libfuse2`. |
| The file does not open | Check the format list above. Online does not open OFF or DXF; use the desktop app. |
| An STL looks 10 or 25 times too big or small | STL has no units, so millimetres are assumed. In the desktop app, click the unit next to **File units** in the right panel and pick the right one. |
| Diameters show **≈** | Mesh files (STL, OBJ, …) have no exact circles, so the value is approximate. Use a STEP file for exact values. |
| A large model is slow online | Use the desktop app. |
| Something else goes wrong | Report it in [Issues](https://github.com/Mato-Mato1/Oko3D/issues) with your Oko3D version (**Help > About**) and the log file (**Help > Open Log Folder**). |
