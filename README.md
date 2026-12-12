# CAD Viewer

A fast, easy-to-use desktop program for opening, inspecting, measuring and comparing
3D CAD models in open file formats. CAD Viewer is a **viewer**: it never changes the
files you open.

| Type | Formats | Open | Export |
|---|---|---|---|
| Exact 3D geometry (B-rep) | STEP (.step, .stp), IGES (.iges, .igs), BREP (.brep) | yes | yes |
| 3D mesh | STL (ASCII and binary), OBJ, PLY, 3MF, glTF/GLB, OFF | yes | yes (not OFF) |
| 2D drawing | DXF | yes | no |

Built only with free, open-source software: Python, Qt (PySide6), OpenCASCADE
(pythonocc-core), trimesh, numpy, scipy, ezdxf, manifold3d and openpyxl. Toolbar icons: Tabler Icons (MIT).

> **Status:** milestones 1 to 5 of 7 are finished (main window, 3D view, opening
> files, model tree, show/hide, properties, themes, measuring, section view, exploded
> view, annotations, saved views, bill of materials, interference check, export and
> batch conversion). The remaining features (comparison, installer) are added
> milestone by milestone. See [PROMPT.md](PROMPT.md) for the full plan.

---

## 1. Install the tools (once)

You need **Miniconda**, a small installer for Python and the libraries CAD Viewer uses.
OpenCASCADE (the CAD geometry engine) installs reliably only this way.

1. Download Miniconda for your system from
   <https://docs.conda.io/en/latest/miniconda.html> (Windows: "Miniconda3 Windows 64-bit").
2. Run the installer. Keep the default options ("Just Me" is fine).
3. Open **Anaconda Prompt (Miniconda3)** from the Start menu. All commands below are
   typed in this window. (On macOS/Linux, use a normal terminal.)

## 2. Create the CAD Viewer environment (once)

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
conda activate cadviewer
python -m cadviewer
```

You can also pass files to open directly:

```bat
python -m cadviewer tests\data\assembly.step tests\data\cube.stl
```

## 4. Using CAD Viewer

### Opening files
* **Drag and drop** one or more files onto the window. Each file opens in its own tab.
* Hold **Ctrl** while dropping to add the files to the **current tab** instead (used later
  for comparing models and checking interference).
* **File > Open** (Ctrl+O), **File > Add to Current Tab** (Ctrl+Shift+O),
  **File > Recent Files** (the last 10 files).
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
**Edit > Settings**.

### Model tree and selecting parts
* The **Model Tree** panel (left) shows the assembly structure: assembly > sub-assembly >
  part > body. Click a part to select it; it is highlighted in orange in the 3D view.
  Ctrl+click or Shift+click selects several parts.
* Clicking a part in the 3D view selects it in the tree as well. Ctrl+click adds to the
  selection. **Esc** clears the selection.
* **Search:** type part of a name into the search field above the tree. Only matching
  parts (and the assemblies they belong to) stay in the list, and they are highlighted
  in the 3D view.
* Double-click a tree entry, or press **Z**, to zoom to the selected parts.

### Show, hide and colours
* The **checkbox** in front of each tree entry shows or hides it. Hiding an assembly hides
  everything in it.
* Right-click a part (in the tree or in the 3D view) for: **Hide**, **Show**, **Isolate**
  (show only the selection), **Show All**, **Invert Visibility**, **Make Transparent**,
  **Change Colour**, **Reset Colour** and **Zoom to Selection**. The same commands are in
  the **Edit** menu and the toolbar.
* Keyboard: **H** hide selected, **Shift+H** show all, **I** isolate, **T** transparent on/off.

### Properties
The **Properties** panel (right) shows the selected item, or the whole model when
nothing is selected: name, source file, file units, size and bounding box, volume,
surface area, centre of mass and the number of bodies, faces and edges (or triangles for
mesh files). For several selected parts the values are added up.

Mesh files (STL, OBJ, …) do not store units; millimetres are assumed. If a mesh was made
in another unit, choose it under **File units** in the Properties panel: the model is
rescaled at once (the file itself is not changed).

For very large assemblies (more than 150 parts) volume and area are calculated when
you click **Calculate volume, area and centre of mass**, so selecting stays fast.

### Measuring
Choose a tool in the **Measure** menu, on the toolbar or in the **Measurements** panel.
Then click in the 3D view. The status bar always says what to click next; **Esc**
cancels the current measurement, a second **Esc** (or **N**) goes back to navigating.

| Tool | Key | Click | Result |
|---|---|---|---|
| Distance | D | two points | distance and dX, dY, dZ. Points snap to corners, edge midpoints and circle centres (orange marker) |
| Edge / Diameter / Area | E | an edge or a face | length of a straight edge; diameter and radius of a circle edge or cylinder; area of a flat face |
| Angle | A | two straight edges or flat faces | angle in degrees |
| Minimum distance | M | two parts, faces or edges (choose in the panel) | shortest distance, shown as a line |
| Part properties | V | a part | volume, surface area, centre of mass, bounding box size |

* Results appear as blue labels in the 3D view and in the **Measurements** list. Double-click
  a name to rename it, untick it to hide it, and use **Delete**, **Delete All** or the
  right-click menu.
* **Unit** (mm, cm, m, inch) and **Decimals** in the panel change all values at once and
  are the same as in Edit > Settings.
* **Export CSV…** saves the list for Excel or LibreOffice (with `;` and decimal comma
  when the program runs in German or Slovenian).
* **Mesh files** (STL, OBJ, …) have no exact circles: diameters are fitted to the
  triangles and marked with **≈** (approximate). Flat faces are found by the angle
  between neighbouring triangles.

### Section view
Open the **Section View** panel (**S** or the scissors button).

* **+ X plane / + Y plane / + Z plane** adds a plane through the middle of the model
  (up to three planes). **+ From face** places a plane on a flat face you click.
* Move a plane with its **slider**, by typing the position, or by **dragging its orange
  frame** in the 3D view (the cursor changes to a cross over the frame).
* **Flip** (⇄) shows the other side, the tick box switches a plane off, **×** removes it.
* Cut surfaces are filled in red (or in the part colours, optionally hatched), and the
  cut outlines are drawn in black. With very large assemblies the outlines appear a
  moment after the plane stops; if turning the view becomes slow, switch off
  **Fill cut surfaces**.
* All measuring tools work on the cut: click the outline circles for diameters, or
  points on the red surface for distances.

### Exploded view
Open the **Exploded View** panel (**X**).

* Move the **slider** from 0 % (assembled) to 100 % (fully exploded). Parts move away
  from the centre of their own assembly, sub-assemblies from the centre of the whole
  model; the bodies of one part stay together.
* **Move parts by dragging:** tick it, choose a **Direction** (the part's explode
  direction or the X, Y or Z axis) and drag a part in the 3D view. Dragging empty space
  still rotates the view.
* **Reset** puts everything back together.
* Measuring and section planes work on the parts where they are shown. Measurements
  made in the exploded state stay where they were made.

### Annotations
Use the **Annotate** menu or the toolbar buttons:

| Tool | Key | How |
|---|---|---|
| Note | Shift+N | click a point on the model, type the text |
| Arrow | Shift+A | click the point the arrow points to, then where it starts |
| Circle | Shift+C | click the centre, then click to set the size |
| Highlight | Shift+L | like the circle, filled with a see-through colour |

* Annotations stick to the part they were placed on: they stay in place when you turn
  the view and move with the part in the exploded view.
* **Drag** a note's text, an arrow's ends or a circle's centre to move them.
* The **Annotations** panel lists them: untick to hide, double-click or **Edit Text…**
  to change the text, **Colour…**, **Delete**, **Delete All**.
* **Esc** cancels a half-drawn arrow or circle, a second **Esc** goes back to navigating.

### Saved views
Open the **Saved Views** panel (**W**).

* **Save Current View…** stores the camera, which parts are hidden, colours and
  transparency, the display mode, the section planes and the exploded state.
* **One click** on a view restores it. Double-click renames it, **Update** replaces it
  with the current view, **Delete** removes it.

### Bill of materials (BOM)
**Tools > Bill of Materials** (Ctrl+B) opens a window with all parts: position number,
name, quantity, volume, size, material, density and weight.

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
**Tools > Interference Check** (Ctrl+I) opens a panel on the right.

* **Check** finds all pairs of parts that **overlap**. Optionally it also reports parts
  that **touch** and parts **closer than** a distance you choose (clearance).
* The table lists part A, part B, the type, the overlap volume or the minimum distance.
* **Clicking a row** shows only these two parts, transparent, with the overlapping
  material in **red** (for touching or close parts, orange markers show the closest
  points). **Show All Parts** goes back to the normal view.
* **Export CSV…** saves the table. The check runs in the background and can be cancelled.
* Pairs are first filtered by their bounding boxes, so only parts that are near each
  other are checked exactly. Mesh models are checked with triangle meshes (they must be
  closed for an overlap volume).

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

### Saved with the model: the `.cadview.json` file
Annotations, measurements, saved views, BOM materials and the unit chosen for a mesh file are saved
automatically in a small file next to the model, named after the full file name, for
example `bracket.step.cadview.json`. (The full name is used so that `bracket.step` and
`bracket.stl` in the same folder each keep their own notes.) When you open the model
again, everything is back. **The model file itself is never changed.**

* If the model's folder is read-only, the file is kept in the app-data folder instead
  (`sidecars` sub-folder, see section 8).
* Deleting all annotations, measurements and views also deletes the file.
* Copy the `.cadview.json` file together with the model to share your notes.
* The file belongs to the first model of a tab; models added with
  **Add to Current Tab** keep no notes of their own.

### Language
CAD Viewer is available in **English, German (Deutsch) and Slovenian (Slovenščina)**.
By default it follows the language of the operating system (English if that language
is not available). Choose another one in **Edit > Settings > Language** and restart
the program.

### Settings and themes
**Edit > Settings** (Ctrl+,): theme (follow the system, light or dark), mouse buttons,
projection and display mode for new tabs, length unit (mm, cm, m, inch) and decimal
places, and tessellation quality (how finely curved surfaces are drawn; applies to files
opened afterwards). Window size and panel layout are remembered; panels can be moved,
closed and brought back with **View > Panels**.

## 5. Updating the translations

The texts are translated with Qt's translation tools (they come with the environment).
After changing texts in the program, collect the new texts into the translation files:

```bat
conda activate cadviewer
python tools\update_translations.py
```

Open `cadviewer\resources\translations\cadviewer_de.ts` and `cadviewer_sl.ts` with
**Qt Linguist** (`linguist` in the activated environment), translate the new texts and
save. Then compile them (the program reads the compiled `.qm` files):

```bat
python tools\update_translations.py --compile
```

A new language needs a new `cadviewer_<code>.ts` file and an entry in `LANGUAGES` in
`cadviewer/ui/i18n.py`.

## 6. Licences

CAD Viewer itself is free software under the **MIT licence** (see `LICENSE`): anyone
may use, change and share it, also commercially, as long as the licence text is kept.


CAD Viewer only uses free, open-source components. **Help > About > Licences** shows the
list of components (`cadviewer/resources/licenses/THIRD_PARTY_NOTICES.md`), every
licence text and the full package list of the build environment. Before a release,
`python tools\collect_licenses.py` refreshes the package list and licence files (the
build scripts do this automatically).

## 7. Running the tests

The tests use small models with exactly known dimensions. They are generated by
`tests/make_test_models.py` (already done; the files are in `tests/data`). To recreate
them: `python tests\make_test_models.py`.

```bat
conda activate cadviewer
python -m pytest
```

All tests should pass. The user interface tests open real windows for a moment.
On Linux without a screen, run `xvfb-run -a python -m pytest`.

## 8. Where the program stores its data

Settings, the recent files list and the window layout are stored in the operating
system's standard place (Windows: the registry under `HKEY_CURRENT_USER\Software\CADViewer`).
Log files are in the user's app-data folder (Windows:
`%LOCALAPPDATA%\CADViewer\CAD Viewer\logs`); **Help > Open Log Folder** opens it.
Annotations of models in read-only folders are kept in the `sidecars` folder next to
`logs`. Everything else you add to a model is stored next to the model (see
*Saved with the model* above).

## 9. Project layout

```
cadviewer/            the program (Python package)
  main.py             start-up: splash screen, main window, files from the command line
  core/               geometry and file formats, no user interface code
    model.py          model tree (assembly > part > body) in millimetres
    geometry.py       bounding box, tessellation, mesh helpers
    units.py          length units
    properties.py     volume, area, centre of mass, bounding box of parts
    measure.py        snapping, distances, angles, radii, mesh fitting, CSV export
    section.py        section planes and cut outlines
    explode.py        exploded view: directions and offsets of the parts
    sidecar.py        the .cadview.json file: annotations, measurements, saved views
    jobs.py           background jobs in a separate process (progress, cancel)
    bom.py            bill of materials: materials, weights, CSV and Excel export
    interference.py   overlapping, touching and close parts
    io/               one importer per format behind a common interface
      base.py         Importer / Exporter interface and registry
      xcaf.py         STEP and IGES (assembly, names, colours, units)
      brep.py mesh.py dxf.py
      worker.py       imports run in a separate process (cancel, crash-safe)
      export.py       exporters (STEP, IGES, BREP, mesh formats) and batch conversion
  ui/                 windows and widgets, no geometry algorithms
    main_window.py    menus, toolbar, tabs, status bar, opening files
    viewer.py         the 3D view (OpenCASCADE in a Qt widget)
    loading.py        background loading with progress and cancel
    scene.py          visibility, selection and colours of the parts in a tab
    model_tree.py     model tree panel with search
    properties_panel.py  properties of the selection
    measure/          measuring tool, labels in the 3D view, Measurements panel
    section.py        section planes: clipping with caps, dragging, panel
    explode.py        exploded view: moving parts, dragging, panel
    annotations.py    notes, arrows, circles, highlights and their panel
    saved_views.py    saved views panel
    bom.py            bill of materials window
    interference.py   interference check panel and red overlap display
    jobs.py           runs background jobs and shows their progress
    theme.py          light and dark theme
    i18n.py           languages (loads the translation files)
    dialogs/          settings, keyboard shortcuts, about, export, batch conversion
  resources/          toolbar icons, translations (.ts/.qm), licence texts
  utils/              settings, folders, logging
tests/                pytest tests and the test model generator
tools/                translation and licence helper scripts
assets/icon/          application icons
```

## 10. Technical notes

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
* **Export.** STEP and IGES are written through an OCAF document, so names, colours,
  assembly structure and shared parts are kept. Mesh formats are written with trimesh
  from the OpenCASCADE triangulation at the chosen quality. Batch conversion and export
  run in separate processes and can be cancelled.
