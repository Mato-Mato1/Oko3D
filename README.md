# Oko3D

**Oko3D – 3D CAD viewer for measuring, inspecting and comparing models**

*Oko* is the Slovenian word for *eye*. Oko3D was called **CAD Viewer** before version
0.7.1; see [Renamed from CAD Viewer](#renamed-from-cad-viewer) below.

A fast, easy-to-use desktop program for opening, inspecting, measuring and comparing
3D CAD models in open file formats. Oko3D is a **viewer**: it never changes the
files you open.

| Type | Formats | Open | Export |
|---|---|---|---|
| Exact 3D geometry (B-rep) | STEP (.step, .stp), IGES (.iges, .igs), BREP (.brep) | yes | yes |
| 3D mesh | STL (ASCII and binary), OBJ, PLY, 3MF, glTF/GLB, OFF | yes | yes (not OFF) |
| 2D drawing | DXF | yes | no |

Built only with free, open-source software: Python, Qt (PySide6), OpenCASCADE
(pythonocc-core), trimesh, numpy, scipy, ezdxf, manifold3d and openpyxl. Interface icons: Lucide (ISC); interface font: Inter (SIL OFL 1.1).

> **Status:** version 1.0.0, all 7 milestones of [PROMPT.md](PROMPT.md) are finished.

---

## Installing Oko3D

**Most people only need this section.** Sections 1 to 4 are for building Oko3D yourself.

### Windows 10 and 11
1. Double-click **`Oko3D_Setup.exe`**.
2. If Windows shows "Windows protected your PC" (the installer has no paid code-signing
   certificate), click **More info**, then **Run anyway**.
3. Follow the steps. You can choose the folder (default `C:\Program Files\Oko3D`), a
   desktop shortcut, and whether STEP, STP, IGES, IGS, BREP, STL, OBJ, PLY, 3MF, glTF,
   GLB and DXF files open with Oko3D by double-click.
4. Start Oko3D from the desktop icon or the Start menu.

Windows 10 and 11 may still ask once which program should open a file type ("How do
you want to open this file?"): choose **Oko3D** and tick "Always use this app".

**Updating:** run the newer `Oko3D_Setup.exe`; it replaces the old version, and your
settings stay. **Uninstalling:** Windows **Settings > Apps > Installed apps > Oko3D >
Uninstall**. This removes the program, its shortcuts and its file associations. Your
settings and the `.oko3d.json` notes next to your models are kept.

### macOS 12 or newer
1. Open **`Oko3D.dmg`** and drag **Oko3D** onto the **Applications** folder.
2. The first start shows a warning ("Oko3D cannot be opened because Apple cannot check
   it for malicious software"), because the app is not signed with a paid Apple
   developer certificate. To open it anyway:
   * **Right-click** (or Ctrl-click) Oko3D in Applications, choose **Open**, then
     **Open** again; or
   * open **System Settings > Privacy & Security**, scroll down and click
     **Open Anyway** next to the message about Oko3D.

   This is needed only once.

### Linux (Ubuntu 22.04 or newer)
1. Save **`Oko3D.AppImage`**, for example in your home folder.
2. Make it executable: right-click > **Properties > Permissions > Allow executing file
   as program**, or in a terminal: `chmod +x Oko3D.AppImage`.
3. Double-click it to start. If nothing happens, run it from a terminal to see the
   message. Ubuntu 22.04 and newer may need `sudo apt install libfuse2` for AppImages,
   and minimal systems `sudo apt install libopengl0 libegl1 libxcb-cursor0`.

---

## 1. Install the tools (once)

You need **Miniconda**, a small installer for Python and the libraries Oko3D uses.
OpenCASCADE (the CAD geometry engine) installs reliably only this way.

1. Download Miniconda for your system from
   <https://docs.conda.io/en/latest/miniconda.html> (Windows: "Miniconda3 Windows 64-bit").
2. Run the installer. Keep the default options ("Just Me" is fine).
3. Open **Anaconda Prompt (Miniconda3)** from the Start menu. All commands below are
   typed in this window. (On macOS/Linux, use a normal terminal.)

## 2. Create the Oko3D environment (once)

First get the source code: on the GitHub page click **Code > Download ZIP** and unpack
it, or run `git clone https://github.com/Mato-Mato1/3D.git`. Put the folder where you
like; the examples below use `Documents\Oko3D` in your user folder
(`%USERPROFILE%\Documents\Oko3D`). If you chose another place, use that path in the
`cd` commands instead.

In Anaconda Prompt, go to the project folder and create the environment. This
downloads about 1 GB and takes 5–15 minutes:

```bat
cd "%USERPROFILE%\Documents\Oko3D"
conda env create -f environment.yml
```

If you later receive an updated `environment.yml`, update with
`conda env update -f environment.yml --prune`.

## 3. Start the program from source

Every time you open a new Anaconda Prompt:

```bat
cd "%USERPROFILE%\Documents\Oko3D"
conda activate oko3d
python -m oko3d
```

You can also pass files to open directly:

```bat
python -m oko3d tests\data\assembly.step tests\data\cube.stl
```

## 4. Building the installers

The installers are built from the source on the system they are for: the Windows
installer on Windows, the macOS app on a Mac, the AppImage on Linux. Each build takes
5 to 15 minutes. The icon files must be in `assets\icon` (`oko3d.ico`, `oko3d.icns`,
`oko3d.png`; files still named `cadviewer.*` are renamed automatically).

### Windows: `dist\Oko3D_Setup.exe`
1. Install **Inno Setup 6** (free) from <https://jrsoftware.org/isdl.php> with the
   default options.
2. In Anaconda Prompt:

   ```bat
   cd "%USERPROFILE%\Documents\Oko3D"
   conda activate oko3d
   build_windows.bat
   ```

3. At the end it prints where the installer is: `dist\Oko3D_Setup.exe`.

The script checks the environment, the icons and Inno Setup, builds the program folder
`dist\Oko3D` with PyInstaller (`oko3d.spec`) and then the installer with Inno Setup
(`installer\oko3d.iss`). `dist\Oko3D\Oko3D.exe` also runs without installing, which is
handy for a quick test.

### macOS: `dist/Oko3D.dmg`
On a Mac with Miniconda and the `oko3d` environment (sections 1 and 2):

```bash
conda activate oko3d
./build_macos.sh
```

The app is built for the Mac's own processor (Apple silicon or Intel).

### Linux: `dist/Oko3D.AppImage`
On Linux with Miniconda and the `oko3d` environment:

```bash
conda activate oko3d
./build_linux.sh
```

The first run downloads `appimagetool` from GitHub into `build/`.

### All three on GitHub (optional)
If the project is kept in a GitHub repository (with the icon files), the workflow in
`.github/workflows/build.yml` builds all three on GitHub's computers: open
**Actions > Build Oko3D > Run workflow**, or push a tag such as `v1.0.0`. The results
can be downloaded from the finished run ("Artifacts").

## 5. Using Oko3D

### The window at a glance
```
┌──────────────────────────────────────────────────────────────────────┐
│ ☰  │ assembly.step × │ part.stl × │ +        [Search commands  Ctrl+K] ⚙ │
├──┬─────────────┬───────────────────────────────────────┬─────────────┤
│▣ │ PANEL       │                               [cube]  │ INSPECTOR   │
│📏│ (one tool   │            3D VIEW                    │ (only while │
│✂ │  at a time) │                                       │  something  │
│💥│             │     ┌───────────────────────────┐     │  is         │
│💬│             │     │ floating toolbar          │     │  selected)  │
├──┴─────────────┴─────┴───────────────────────────┴─────┴─────────────┤
│ mm · 4 parts · 1 selected                          hint for the tool  │
└──────────────────────────────────────────────────────────────────────┘
```
* **Top bar:** the **☰** menu (File, Edit, View, Tools, Help; on macOS the normal menu
  bar), one tab per file, **+** to open another file, **Search commands** (Ctrl+K) and
  **⚙** Settings.
* **Tool rail (left):** Model tree, Measure, Section, Explode, Annotate, Saved views,
  Bill of materials and Interference. Click an icon to open its panel, click it again to
  collapse it. Only one panel is open at a time; a small orange dot on an icon means
  that tool is still in effect (for example a section plane is on).
* Every panel has the same layout: title, a **…** menu with less common commands, the
  tool buttons, the options of the active tool, then the results as cards. Hover a card
  to see its eye, edit and delete buttons; right-click it for more.
* **Inspector (right):** appears when you select something and slides away when the
  selection is cleared. Click a value to copy it.
* **Floating toolbar (bottom of the 3D view):** select, fit all, measure, section,
  display mode, standard views and projection, full screen (F11).
* **Command palette (Ctrl+K):** type a few letters of any command, panel, setting
  (theme, units) or recent file and press Enter.
* Short messages such as "Opened assembly.step" appear briefly at the top of the 3D view.

### Opening files
* With no file open you see the **welcome screen**: click the large area to open a file,
  or click one of the **recent files** (with a small picture of the model).
* **Drag and drop** one or more files onto the window. Each file opens in its own tab.
* Hold **Ctrl** while dropping to add the files to the **current tab** instead (used later
  for comparing models and checking interference).
* **File > Open** (Ctrl+O), **File > Add to Current Tab** (Ctrl+Shift+O),
  **File > Recent Files** (the last 10 files), all in the ☰ menu.
* Large files load in the background with a progress bar and a **Cancel** button in the
  status bar. You can keep working in other tabs meanwhile.
* Unsupported or damaged files show a clear message; the program keeps running and the
  technical details go to the log file (**Help > Open Log Folder**).

### Moving the view
| Action | Mouse |
|---|---|
| Rotate | Left button drag |
| Pan | Middle button drag (or Ctrl + left drag) |
| Zoom | Mouse wheel (zooms towards the cursor) or Shift + left drag |
| Set rotation centre | Double-click on the model |
| Standard view | Click a face, edge or corner of the view cube (top right) |

Keyboard: **F** fit all, **Ctrl+1…6** front/back/left/right/top/bottom, **Ctrl+0**
isometric, **P** perspective on/off, **Alt+1…4** display modes (shaded, shaded with
edges, wireframe, transparent). **Help > Keyboard Shortcuts** lists all shortcuts.

The status bar shows the model coordinates under the cursor, in the unit chosen in
**Settings**.

### Model tree and selecting parts
* The **Model** panel (first rail icon) shows the assembly structure: assembly >
  sub-assembly > part > body, with a dot in each part's colour. Click a part to select
  it; it is highlighted in the accent colour (cyan) in the 3D view.
  Ctrl+click or Shift+click selects several parts.
* Clicking a part in the 3D view selects it in the tree as well. Ctrl+click adds to the
  selection. **Esc** clears the selection.
* **Search:** type part of a name into the search field above the tree. Only matching
  parts (and the assemblies they belong to) stay in the list, and they are highlighted
  in the 3D view.
* Double-click a tree entry, or press **Z**, to zoom to the selected parts.

### Show, hide and colours
* Hover a tree entry and click the **eye** on the right to hide it; hidden entries are
  greyed out and keep a crossed-out eye to show them again. Hiding an assembly hides
  everything in it.
* Right-click a part (in the tree or in the 3D view) for: **Hide**, **Show**, **Isolate**
  (show only the selection), **Show All**, **Invert Visibility**, **Make Transparent**,
  **Change Colour**, **Reset Colour** and **Zoom to Selection**. The same commands are in
  the **Edit** menu (☰).
* Keyboard: **H** hide selected, **Shift+H** show all, **I** isolate, **T** transparent on/off.

### Properties
The **inspector** (right) appears when something is selected and shows: name, source file, file units, size and bounding box, volume,
surface area, centre of mass and the number of bodies, faces and edges (or triangles for
mesh files). For several selected parts the values are added up.

Mesh files (STL, OBJ, …) do not store units; millimetres are assumed. If a mesh was made
in another unit, click the unit chip next to **File units** in the inspector: the model is
rescaled at once (the file itself is not changed).

For very large assemblies (more than 150 parts) volume and area are calculated when
you click **Calculate for … parts**, so selecting stays fast.

### Measuring
Open the **Measure** panel (ruler icon on the rail or the floating toolbar, or press
one of the tool keys below). Pick a tool in the row of icons at the top; the panel and
the status bar say what to click next. **Esc** cancels the current measurement, a
second **Esc** (or **N**) goes back to selecting.

| Tool | Key | Click | Result |
|---|---|---|---|
| Distance | D | two points | distance and dX, dY, dZ. Points snap to corners, edge midpoints and circle centres (orange marker) |
| Edge / Diameter / Area | E | an edge or a face | length of a straight edge; diameter and radius of a circle edge or cylinder; area of a flat face |
| Angle | A | two straight edges or flat faces | angle in degrees |
| Minimum distance | M | two parts, faces or edges (choose **Between** in the panel) | shortest distance, shown as a line |
| Part properties | V | a part | volume, surface area, centre of mass, bounding box size |

* Results appear as orange labels in the 3D view and as cards in the panel. Double-click
  a card's name to rename it; hover a card for the eye (hide/show), edit and delete
  buttons; **Del** deletes the selected card.
* The **unit chip** (for example **mm ▾**) in the panel header sets the unit (mm, cm, m,
  inch) and decimal places for all values; it is the same setting as in Settings.
* **… > Export CSV…** saves the list for Excel or LibreOffice (with `;` and decimal comma
  when the program runs in German or Slovenian).
* **Mesh files** (STL, OBJ, …) have no exact circles: diameters are fitted to the
  triangles and marked with **≈** (approximate). Flat faces are found by the angle
  between neighbouring triangles.

### Section view
Open the **Section** panel (**S** or the scissors icon).

* **X / Y / Z** under **Add a plane** adds a plane through the middle of the model (up to
  three planes). **Face** places a plane on a flat face you click.
* Move a plane with its **slider**, by typing the position, or by **dragging its orange
  frame** in the 3D view (the cursor changes to a cross over the frame).
* Each plane is a card: the **eye** switches it off, **flip** shows the other side, the
  bin removes it.
* Cut surfaces are filled in red (or in the part colours, optionally hatched), and the
  cut outlines are drawn in black (choose in the **…** menu). With very large assemblies
  the outlines appear a moment after the plane stops; if turning the view becomes slow,
  switch off **… > Fill Cut Surfaces**.
* All measuring tools work on the cut: click the outline circles for diameters, or
  points on the red surface for distances.

### Exploded view
Open the **Explode** panel (**X**).

* Move the **slider** from 0 % (assembled) to 100 % (fully exploded). Parts move away
  from the centre of their own assembly, sub-assemblies from the centre of the whole
  model; the bodies of one part stay together.
* **Drag Parts:** switch it on, choose a **Direction** (**Auto** = the part's explode
  direction, or the X, Y or Z axis) and drag a part in the 3D view. Dragging empty space
  still rotates the view.
* **Reset** (shown while something is moved) puts everything back together.
* Measuring and section planes work on the parts where they are shown. Measurements
  made in the exploded state stay where they were made.

### Annotations
Open the **Annotate** panel and pick a tool in the row of icons:

| Tool | Key | How |
|---|---|---|
| Note | Shift+N | click a point on the model, type the text |
| Arrow | Shift+A | click the point the arrow points to, then where it starts |
| Circle | Shift+C | click the centre, then click to set the size |
| Highlight | Shift+L | like the circle, filled with a see-through colour |

* Annotations stick to the part they were placed on: they stay in place when you turn
  the view and move with the part in the exploded view.
* **Drag** a note's text, an arrow's ends or a circle's centre to move them.
* The panel lists them as cards with a dot in their colour: hover for the eye, edit
  and delete buttons; double-click to change the text; right-click for **Colour…**.
  **… > Delete All…** removes all of them.
* **Esc** cancels a half-drawn arrow or circle, a second **Esc** goes back to navigating.

### Saved views
Open the **Saved Views** panel (**W**).

* **Save Current View…** stores the camera, which parts are hidden, colours and
  transparency, the display mode, the section planes and the exploded state.
* **One click** on a view card restores it. Double-click renames it; right-click for
  **Update with Current View** and **Delete…**.

### Bill of materials (BOM)
The **Bill of Materials** panel (Ctrl+B) lists every different part with its quantity,
material, volume and weight, and shows the total weight at the top. Right-click a part
to choose its material, or use **… > Material for All Parts**. **… > Open Full Table…**
opens the complete table with position number, name, quantity, volume, size, material,
density and weight:

* **Flat list** gives one row per different part with the total quantity (the two
  `Pin` instances of the test assembly are one row with quantity 2). **Structured by
  sub-assembly** shows the assembly tree with numbered positions (3, 3.1, …).
* Choose a **material** per part in the Material column, or for all parts at once with
  **Material for all parts** and **Apply to All**. Available: steel, stainless steel,
  aluminium, brass, copper, ABS, PLA, or **User-defined…** with your own density.
  Weight = volume × density. The total weight is shown once every part has a material.
* Clicking a row selects the part in the 3D view and the model tree.
* **Export CSV…** and **Export Excel…** (.xlsx) save the table. Weights are in kg.
* The chosen materials are saved with the model (see *Saved with the model*).

### Interference check
**Interference** on the rail (Ctrl+I) opens the interference panel.

* **Check** finds all pairs of parts that **overlap**. Optionally it also reports parts
  that **touch** and parts **closer than** a distance you choose (clearance).
* Each result is a card: part A ↔ part B, the overlap volume or the minimum distance and
  the type (overlaps have a red dot).
* **Clicking a result** shows only these two parts, transparent, with the overlapping
  material in **red** (for touching or close parts, orange markers show the closest
  points). **Show All Parts** goes back to the normal view.
* **… > Export CSV…** saves the results. The check runs in the background and can be cancelled.
* Pairs are first filtered by their bounding boxes, so only parts that are near each
  other are checked exactly. Mesh models are checked with triangle meshes (they must be
  closed for an overlap volume).

### Comparing two models (similarity check)
Comparing needs two models in the **same tab**: open the first model, then use
**File > Add to Current Tab…** (or the button in the Compare panel) for the second one.
They may be different formats, for example a STEP file against an STL file.
**Compare** on the rail (Ctrl+Shift+C) opens the comparison panel.

1. **Models:** A is the reference, B is compared with it. ⇅ swaps them.
2. **Alignment:**
   * **Automatic:** the models are first lined up by their centres and main axes,
     then fine-tuned with ICP (Iterative Closest Point), which moves B in small steps
     until its surface lies as close as possible to A.
   * **3 Points:** click **Pick Points**, then click a point on A (blue) and the same
     point on B (orange), three times. Backspace undoes the last point, Esc stops.
     **Refine with ICP** fine-tunes the result with the whole surface.
   * **None:** use this when both models were made in the same coordinate system.
3. **Tolerance:** deviations up to this value count as equal (green).
4. **Compare** runs in the background and can be cancelled. On the test parts it takes
   a few seconds.

**Result:**
* **Similarity in %**: 20 000 points are spread evenly over each surface. For every point
  the distance to the other model is measured. The score is the share of all points
  (of A and of B) that are within the tolerance. Identical models score 100 %.
* **Colour map** on A, on B or on both: green = within the tolerance, yellow = just
  outside, red = the largest deviation. The legend shows the values. Changing the
  tolerance recolours the map immediately, without comparing again.
* **Overlay** shows A in blue and B in orange on top of each other (with a transparency
  slider); **Side by Side** shows them next to each other.
* Numbers: maximum deviation (Hausdorff), mean and RMS deviation, the share within the
  tolerance for each model, differences in volume, surface area and size, and for exact
  models the number of bodies, faces, edges and holes.
* **Areas that differ:** places with material only in A (removed in B), only in B
  (added in B) or with a different shape. Clicking a card zooms to it and marks it
  with a red box.
* **… > Export HTML Report… / Export PDF Report…** saves a report with all numbers, the
  explanation of the score and pictures of the colour map and the overlay.

Notes: distances are measured exactly to the triangles of the other model (curved
surfaces of exact models are divided finely for this). Added and removed material can
only be told apart for closed models; for open meshes the areas are shown as
"Shape differs". Holes are counted as inner cylindrical faces.

### Export and batch conversion
**File > Export…** (Ctrl+E) saves the model, or only the selected parts, in another format.
The original file is never changed.

* Exact models (STEP, IGES, BREP) can be exported to **STEP, IGES, BREP, STL, OBJ, PLY,
  3MF and glTF/GLB**. STEP keeps part names, colours and the assembly structure.
* Mesh models can be exported to **STL, OBJ, PLY, 3MF and glTF/GLB**. A mesh cannot be
  turned into exact geometry, so STEP, IGES and BREP are not offered for meshes; the
  dialog explains why.
* Settings: **units** of the written file (mm, cm, m, inch), **mesh quality** (coarse,
  medium, fine; how finely curved surfaces are divided into triangles) and **STL as text
  (ASCII)** or binary (smaller, the default).
* Exporting runs in the background; the status bar shows progress and a Cancel button.

**File > Batch Conversion…** (Ctrl+Shift+B) converts all model files in a folder (and
optionally its subfolders) to one format, with the same settings. You see the progress,
a line per file and a summary of successes and failures. If two input files would get
the same output name (for example `part.step` and `part.stl` to STL), the second one is
named `part_stl.stl`. Input files are never overwritten.

### Screenshots, printing and PDF
All three are in the **☰ > File** menu and use the current view as you see it,
including measurement labels, annotations, section planes and the exploded state.

* **Save Screenshot…** (Ctrl+Shift+S) saves the 3D view as a PNG image in the size it has
  on the screen. Tick **Transparent background** to leave out the background, for
  example to put the picture into a document or a presentation.
* **Print View…** (Ctrl+P) prints the view on an A4 page (landscape) with a thin frame
  and a **title block**: title (file name), file path, scale, date, units and "Created
  with Oko3D". The printer dialog lets you choose the printer, paper and orientation.
* **Export View as PDF…** saves exactly that page as a PDF file.

Printed pages use a white background and dark edges, so they print well. **Scale:** in
the orthographic view (the default) the title block states the scale of the drawing,
e.g. "1 : 2.5" (1 mm on paper is 2.5 mm on the model). It is calculated for the printed
page, so a printer that shrinks the page to fit changes it. In the perspective view
(P) near parts are drawn larger than far ones, so the page says
"Not to scale (perspective view)".

### Saved with the model: the `.oko3d.json` file
Annotations, measurements, saved views, BOM materials and the unit chosen for a mesh file are saved
automatically in a small file next to the model, named after the full file name, for
example `bracket.step.oko3d.json`. (The full name is used so that `bracket.step` and
`bracket.stl` in the same folder each keep their own notes.) When you open the model
again, everything is back. **The model file itself is never changed.**

* If the model's folder is read-only, the file is kept in the app-data folder instead
  (`sidecars` sub-folder, see section 9).
* Deleting all annotations, measurements and views also deletes the file.
* Files from before the rename (`bracket.step.cadview.json`) are still read. The next
  time something is saved, a new `bracket.step.oko3d.json` is written; the old file is
  left as it was.
* Copy the `.oko3d.json` file together with the model to share your notes.
* The file belongs to the first model of a tab; models added with
  **Add to Current Tab** keep no notes of their own.

### Language
Oko3D is available in **English, German (Deutsch) and Slovenian (Slovenščina)**.
By default it follows the language of the operating system (English if that language
is not available). Choose another one in **Settings > General > Language** and restart
the program.

### Settings and themes
**⚙ Settings** (Ctrl+,) has four pages: **General** (theme: follow the system, light or
dark; language), **3D view** (mouse buttons, projection and display mode for new tabs),
**Units** (length unit and decimal places) and **Import** (how finely curved surfaces
are drawn; applies to files opened afterwards). The theme can also be switched from the
command palette (Ctrl+K, type "theme"). Window size, panel widths, the open panel and
the last measuring tool are remembered.

## 6. Updating the translations

The texts are translated with Qt's translation tools (they come with the environment).
After changing texts in the program, collect the new texts into the translation files:

```bat
conda activate oko3d
python tools\update_translations.py
```

Open `oko3d\resources\translations\oko3d_de.ts` and `oko3d_sl.ts` with
**Qt Linguist** (`linguist` in the activated environment), translate the new texts and
save. Then compile them (the program reads the compiled `.qm` files):

```bat
python tools\update_translations.py --compile
```

A new language needs a new `oko3d_<code>.ts` file and an entry in `LANGUAGES` in
`oko3d/ui/i18n.py`.

## 7. Licences

Oko3D itself is free software under the **MIT licence** (see `LICENSE`): anyone
may use, change and share it, also commercially, as long as the licence text is kept.


Oko3D only uses free, open-source components. **Help > About > Licences** shows the
list of components (`oko3d/resources/licenses/THIRD_PARTY_NOTICES.md`), every
licence text and the full package list of the build environment. Before a release,
`python tools\collect_licenses.py` refreshes the package list and licence files (the
build scripts do this automatically).

## 8. Running the tests

The tests use small models with exactly known dimensions. They are generated by
`tests/make_test_models.py` (already done; the files are in `tests/data`). To recreate
them: `python tests\make_test_models.py`.

```bat
conda activate oko3d
python -m pytest
```

All tests should pass. The user interface tests open real windows for a moment.
On Linux without a screen, run `xvfb-run -a python -m pytest`.

## 9. Where the program stores its data

Settings, the recent files list and the window layout are stored in the operating
system's standard place (Windows: the registry under `HKEY_CURRENT_USER\Software\Oko3D`).
Log files are in the user's app-data folder (Windows:
`%LOCALAPPDATA%\Oko3D\Oko3D\logs`); **Help > Open Log Folder** opens it.
Annotations of models in read-only folders are kept in the `sidecars` folder next to
`logs`. Everything else you add to a model is stored next to the model (see
*Saved with the model* above).

### Renamed from CAD Viewer
Up to version 0.7.0 the program was called **CAD Viewer**. On the first start of Oko3D,
everything from CAD Viewer is copied over once: window size and layout, theme,
language, recent files and all other settings, plus the `sidecars` and `thumbnails`
folders. The old settings and folders (`HKEY_CURRENT_USER\Software\CADViewer`,
`%LOCALAPPDATA%\CADViewer`) are not changed or deleted; you can delete them yourself
once Oko3D works. Notes saved next to models as `.cadview.json` keep working (see
*Saved with the model*).

The icon files in `assets\icon` are renamed from `cadviewer.*` to `oko3d.*` with
`python tools\rename_icons.py` (the build scripts do this automatically). Only the
file names change, not the pictures.

## 10. Project layout

```
oko3d/                the program (Python package)
  main.py             start-up: splash screen, main window, files from the command line
  core/               geometry and file formats, no user interface code
    model.py          model tree (assembly > part > body) in millimetres
    geometry.py       bounding box, tessellation, mesh helpers
    units.py          length units
    properties.py     volume, area, centre of mass, bounding box of parts
    measure.py        snapping, distances, angles, radii, mesh fitting, CSV export
    section.py        section planes and cut outlines
    explode.py        exploded view: directions and offsets of the parts
    sidecar.py        the .oko3d.json file: annotations, measurements, saved views
    jobs.py           background jobs in a separate process (progress, cancel)
    bom.py            bill of materials: materials, weights, CSV and Excel export
    interference.py   overlapping, touching and close parts
    compare.py        similarity check: alignment (ICP), deviations, colour map
    report.py         comparison report as HTML
    io/               one importer per format behind a common interface
      base.py         Importer / Exporter interface and registry
      xcaf.py         STEP and IGES (assembly, names, colours, units)
      brep.py mesh.py dxf.py
      worker.py       imports run in a separate process (cancel, crash-safe)
      export.py       exporters (STEP, IGES, BREP, mesh formats) and batch conversion
  ui/                 windows and widgets, no geometry algorithms
    main_window.py    actions, menus, panels, tabs, status bar, opening files
    print_view.py     printed page and PDF of the view: frame, title block, scale note
    shell/            window frame: top bar, tool rail, panel host, inspector area,
                      floating toolbar, welcome screen, command palette, toasts,
                      shared panel widgets (tool row, cards, empty states)
    theme/            design tokens, Qt stylesheet, fonts and icons (light and dark)
    viewer.py         the 3D view (OpenCASCADE in a Qt widget)
    loading.py        background loading with progress and cancel
    scene.py          visibility, selection and colours of the parts in a tab
    model_tree.py     model tree panel with search
    properties_panel.py  the inspector: properties of the selection
    measure/          measuring tool, labels in the 3D view, Measure panel
    section.py        section planes: clipping with caps, dragging, panel
    explode.py        exploded view: moving parts, dragging, panel
    annotations.py    notes, arrows, circles and highlights in the 3D view
    annotation_panel.py  the Annotate panel
    saved_views.py    saved views panel
    bom.py            bill of materials panel and full table
    interference.py   interference check panel and red overlap display
    compare.py        Compare panel: colour map, point picking, PDF/HTML report
    jobs.py           runs background jobs and shows their progress
    i18n.py           languages (loads the translation files)
    dialogs/          settings, keyboard shortcuts, about, export, batch conversion, screenshot
  resources/          translations (.ts/.qm), licence texts
  utils/              settings, folders, logging
tests/                pytest tests and the test model generator
tools/                translation and licence helper scripts
assets/icon/          application icons
oko3d.spec            PyInstaller build description (all systems)
build_windows.bat     builds dist\Oko3D_Setup.exe (Windows)
build_macos.sh        builds dist/Oko3D.dmg (macOS)
build_linux.sh        builds dist/Oko3D.AppImage (Linux)
installer/oko3d.iss   Inno Setup script for the Windows installer
.github/workflows/    optional automatic builds on GitHub
tools/                translations, licence list, icon renaming
assets/icon/          the program icon (oko3d.ico, .icns, .png, .svg)
assets/ui-icons/      interface icons (Lucide, ISC licence)
assets/fonts/         Inter font (SIL Open Font License), used where the system font is missing
```

## 11. Technical notes

* **Background loading.** Files are read in a separate process. Cancel stops it at once,
  and a crash on a damaged file cannot close the program. The worker also creates the
  display mesh, so the window stays responsive. A 55 MB STEP assembly with 1200 parts
  opened in about 24 s on a 4-core test machine.
* **Units.** All geometry is converted to millimetres internally. The unit stated in a
  STEP, IGES or DXF file is read and shown; mesh files have no units and are assumed to
  be in millimetres.
* **3D engine.** The view uses OpenCASCADE's own renderer (also for meshes), so exact
  geometry, picking, section caps and dimension labels all come from one engine.
* **Measuring.** Exact values come from the B-rep geometry (OpenCASCADE `BRepGProp`,
  `BRepExtrema`, curve and surface types), not from the display mesh. On meshes the
  cylinder axis is estimated from the triangle normals and the radius by a least-squares
  circle fit; such values are marked as approximate.
* **Section view.** Planes are OpenGL clipping planes with capping, so moving a plane is
  instant even for large models. The cut outlines are computed with a boolean section
  shortly after the plane stops moving.
* **Exploded view.** Parts are moved with OpenCASCADE object locations, so the geometry
  is not copied and the slider is fast. Picking, measuring and section outlines use the
  moved positions.
* **Annotations** are stored in the coordinates of the part they belong to (by its
  position in the model tree), so they follow the part in the exploded view.
* **Interference check.** Candidate pairs come from a sweep over the bounding boxes.
  For exact models the overlap is the boolean common volume (OpenCASCADE `BRepAlgoAPI_Common`),
  distances come from `BRepExtrema`; for meshes manifold3d computes the intersection.
  The check runs in a separate process.
* **Screenshots and printing.** The view is captured with OpenCASCADE's own image
  dump at the size of the 3D view on screen (on a high-resolution display at its full
  pixel size), which gives about 150 dpi on an A4 page. A transparent background is made
  by rendering the view once on black and once on white: the difference of the two
  images is each pixel's transparency, so smooth edges stay smooth.
* **Export.** STEP and IGES are written through an OCAF document, so names, colours,
  assembly structure and shared parts are kept. Mesh formats are written with trimesh
  from the OpenCASCADE triangulation at the chosen quality. Batch conversion and export
  run in separate processes and can be cancelled.
