# Changelog

## 1.0.0
- M7: Windows installer `Oko3D_Setup.exe` (Inno Setup) with desktop shortcut, Start
  menu entry, optional file associations and a clean uninstaller; build scripts for
  Windows, macOS (.app and .dmg) and Linux (AppImage); GitHub Actions workflow.
- Save a screenshot of the view as PNG, optionally with a transparent background
  (Ctrl+Shift+S).
- Print the view or export it as PDF with a title block (file name, date, scale).
- macOS: files opened from Finder are passed to the running program.
- Fixed: edge colours did not follow a theme switch until the file was reopened.

## 0.7.1
- **Renamed from CAD Viewer to Oko3D.** New program name, Python package `oko3d`,
  conda environment `oko3d`, start command `python -m oko3d`, log file `oko3d.log`.
- Settings, recent files, window layout and app data of CAD Viewer are carried over
  once on the first start; the old data is kept.
- Notes next to models are now saved as `<model>.oko3d.json`; old `.cadview.json`
  files are still read and left unchanged.
- Exported STEP and IGES files name Oko3D as the originating system; glTF, 3MF and
  Excel files name it as their creator.
- `tools/rename_icons.py` renames the icon files to `oko3d.*`.

## 0.7.0
- M6: similarity check of two models (alignment, colour map, report as HTML and PDF).

## 0.6.0
- New user interface: top bar, tool rail, one panel at a time, inspector, welcome
  screen, command palette, light and dark theme.

## 0.5.0
- M5: bill of materials, interference check, export and batch conversion.

## 0.4.0
- M4: exploded view, annotations, saved views, notes saved next to the model.

## 0.3.1
- Fix: crash when hiding and showing measurements quickly.

## 0.3.0
- M3: measuring tools and section view; German and Slovenian translations.

## 0.2.0
- M2: model tree, show/hide/isolate, properties, display modes, themes.

## 0.1.0
- M1: main window, 3D view, opening files in the background, splash screen.
