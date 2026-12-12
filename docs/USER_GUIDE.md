# Oko3D user guide

How to use every tool of Oko3D. For installing, see the [README](../README.md).


## The window at a glance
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

## Opening files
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

## Moving the view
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

## Model tree and selecting parts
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

## Show, hide and colours
* Hover a tree entry and click the **eye** on the right to hide it; hidden entries are
  greyed out and keep a crossed-out eye to show them again. Hiding an assembly hides
  everything in it.
* Right-click a part (in the tree or in the 3D view) for: **Hide**, **Show**, **Isolate**
  (show only the selection), **Show All**, **Invert Visibility**, **Make Transparent**,
  **Change Colour**, **Reset Colour** and **Zoom to Selection**. The same commands are in
  the **Edit** menu (☰).
* Keyboard: **H** hide selected, **Shift+H** show all, **I** isolate, **T** transparent on/off.

## Properties
The **inspector** (right) appears when something is selected and shows: name, source file, file units, size and bounding box, volume,
surface area, centre of mass and the number of bodies, faces and edges (or triangles for
mesh files). For several selected parts the values are added up.

Mesh files (STL, OBJ, …) do not store units; millimetres are assumed. If a mesh was made
in another unit, click the unit chip next to **File units** in the inspector: the model is
rescaled at once (the file itself is not changed).

For very large assemblies (more than 150 parts) volume and area are calculated when
you click **Calculate for … parts**, so selecting stays fast.

## Measuring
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

## Section view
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

## Exploded view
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

## Annotations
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

## Saved views
Open the **Saved Views** panel (**W**).

* **Save Current View…** stores the camera, which parts are hidden, colours and
  transparency, the display mode, the section planes and the exploded state.
* **One click** on a view card restores it. Double-click renames it; right-click for
  **Update with Current View** and **Delete…**.

## Bill of materials (BOM)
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

## Interference check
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

## Comparing two models (similarity check)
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

## Export and batch conversion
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

## Screenshots, printing and PDF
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

## Saved with the model: the `.oko3d.json` file
Annotations, measurements, saved views, BOM materials and the unit chosen for a mesh file are saved
automatically in a small file next to the model, named after the full file name, for
example `bracket.step.oko3d.json`. (The full name is used so that `bracket.step` and
`bracket.stl` in the same folder each keep their own notes.) When you open the model
again, everything is back. **The model file itself is never changed.**

* If the model's folder is read-only, the file is kept in the app-data folder instead
  (`sidecars` sub-folder, see [Where the program stores its data](#where-the-program-stores-its-data)).
* Deleting all annotations, measurements and views also deletes the file.
* Files from before the rename (`bracket.step.cadview.json`) are still read. The next
  time something is saved, a new `bracket.step.oko3d.json` is written; the old file is
  left as it was.
* Copy the `.oko3d.json` file together with the model to share your notes.
* The file belongs to the first model of a tab; models added with
  **Add to Current Tab** keep no notes of their own.

## Language
Oko3D is available in **English, German (Deutsch) and Slovenian (Slovenščina)**.
By default it follows the language of the operating system (English if that language
is not available). Choose another one in **Settings > General > Language** and restart
the program.

## Settings and themes
**⚙ Settings** (Ctrl+,) has four pages: **General** (theme: follow the system, light or
dark; language), **3D view** (mouse buttons, projection and display mode for new tabs),
**Units** (length unit and decimal places) and **Import** (how finely curved surfaces
are drawn; applies to files opened afterwards). The theme can also be switched from the
command palette (Ctrl+K, type "theme"). Window size, panel widths, the open panel and
the last measuring tool are remembered.


## Where the program stores its data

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
