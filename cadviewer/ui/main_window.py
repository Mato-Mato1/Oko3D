"""The main window: menus, toolbar, document tabs, status bar and file opening."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from cadviewer.app_info import APP_NAME
from cadviewer.core.io.base import (
    is_supported,
    open_file_filters,
    supported_formats_text,
)
from cadviewer.core.model import ModelDocument
from cadviewer.core.units import format_number, to_unit
from cadviewer.ui.annotations import MODES as ANNOTATION_MODES
from cadviewer.ui.annotations import AnnotationsPanel
from cadviewer.ui.bom import BomDialog
from cadviewer.ui.document_tab import DocumentTab
from cadviewer.ui.explode import ExplodePanel
from cadviewer.ui.i18n import tr_core, translate
from cadviewer.ui.icons import app_icon, app_pixmap, tool_icon
from cadviewer.ui.interference import InterferencePanel
from cadviewer.ui.jobs import JobProgressWidget, JobRunner
from cadviewer.ui.loading import LoadController, LoadProgressWidget, LoadRequest
from cadviewer.ui.measure.panel import MeasurementsPanel
from cadviewer.ui.measure.tool import MODES
from cadviewer.ui.model_tree import ModelTreePanel
from cadviewer.ui.properties_panel import PropertiesPanel
from cadviewer.ui.saved_views import SavedViewsPanel
from cadviewer.ui.scene import NodeRef
from cadviewer.ui.section import SectionPanel
from cadviewer.ui.theme import apply_theme, resolve_dark
from cadviewer.ui.viewer import DISPLAY_MODES, STANDARD_VIEWS
from cadviewer.utils.paths import app_data_dir, log_dir
from cadviewer.utils.settings import Settings

log = logging.getLogger(__name__)


class WelcomePage(QWidget):
    """Shown when no file is open."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addStretch(2)
        icon = QLabel()
        pix = app_pixmap(128)
        if not pix.isNull():
            icon.setPixmap(pix)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        title = QLabel(f"<h2>{APP_NAME}</h2>")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        hint = QLabel(
            self.tr(
                "Drag and drop CAD files here, or use <b>File &gt; Open</b> (Ctrl+O).<br>"
                "Hold <b>Ctrl</b> while dropping to add the files to the current tab."
            )
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        formats = QLabel(self.tr("Supported: STEP, IGES, BREP, STL, OBJ, PLY, 3MF, glTF/GLB, OFF, DXF"))
        formats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        formats.setEnabled(False)
        layout.addWidget(formats)
        layout.addStretch(3)


class MainWindow(QMainWindow):
    """The CAD Viewer main window."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        super().__init__()
        self.settings = settings or Settings()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.resize(1280, 800)

        self.loader = LoadController(self)
        self.loader.progress.connect(self._on_load_progress)
        self.loader.finished.connect(self._on_load_finished)
        self.loader.failed.connect(self._on_load_failed)
        self.loader.cancelled.connect(self._on_load_cancelled)
        self._progress_widgets: dict[int, LoadProgressWidget] = {}

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.welcome = WelcomePage()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)
        self.dark = resolve_dark(self.settings.get("ui/theme"))

        self._create_actions()
        self._create_docks()
        self._create_menus()
        self._create_toolbar()
        self._create_statusbar()
        self._update_actions()
        self._restore_window_state()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)

    # ------------------------------------------------------------------ UI construction
    def _action(
        self,
        text: str,
        slot,
        shortcut: Optional[str | QKeySequence] = None,
        icon: str = "",
        tip: str = "",
        checkable: bool = False,
    ) -> QAction:
        action = QAction(text, self)
        if icon:
            action.setIcon(tool_icon(icon))
            action.setProperty("icon_name", icon)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            hint = (
                f"{tip} ({action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
                if shortcut
                else tip
            )
            action.setToolTip(hint)
            action.setStatusTip(tip)
        action.setCheckable(checkable)
        if slot is not None:
            action.triggered.connect(slot)
        self.addAction(action)  # shortcuts work even when menus are hidden
        return action

    def _create_actions(self) -> None:
        self.act_open = self._action(
            self.tr("&Open…"),
            self.open_dialog,
            QKeySequence.StandardKey.Open,
            "folder-open",
            self.tr("Open one or more model files in new tabs"),
        )
        self.act_add = self._action(
            self.tr("&Add to Current Tab…"),
            self.add_dialog,
            "Ctrl+Shift+O",
            "file-plus",
            self.tr("Load another model into the current tab (for comparison and interference)"),
        )
        self.act_close_tab = self._action(
            self.tr("&Close Tab"),
            lambda: self.close_tab(self.tabs.currentIndex()),
            QKeySequence.StandardKey.Close,
            "",
            self.tr("Close the current tab"),
        )
        self.act_export = self._action(
            self.tr("&Export…"),
            self.export_dialog,
            "Ctrl+E",
            "file-export",
            self.tr("Save the model or the selected parts in another format"),
        )
        self.act_batch = self._action(
            self.tr("&Batch Conversion…"),
            self.batch_dialog,
            "Ctrl+Shift+B",
            "files",
            self.tr("Convert all model files in a folder to another format"),
        )
        self.act_bom = self._action(
            self.tr("&Bill of Materials…"),
            self.show_bom,
            "Ctrl+B",
            "list-numbers",
            self.tr("List of all parts with quantity, material and weight"),
        )
        self.act_exit = self._action(
            self.tr("E&xit"), self.close, QKeySequence.StandardKey.Quit, "", self.tr("Quit")
        )

        self.act_fit = self._action(
            self.tr("&Fit All"), self.fit_all, "F", "maximize", self.tr("Zoom to show the whole model")
        )
        self.view_actions: dict[str, QAction] = {}
        view_names = {
            "front": (self.tr("&Front"), "Ctrl+1", self.tr("Look at the model from the front")),
            "back": (self.tr("&Back"), "Ctrl+2", self.tr("Look at the model from the back")),
            "left": (self.tr("&Left"), "Ctrl+3", self.tr("Look at the model from the left")),
            "right": (self.tr("&Right"), "Ctrl+4", self.tr("Look at the model from the right")),
            "top": (self.tr("&Top"), "Ctrl+5", self.tr("Look at the model from above")),
            "bottom": (self.tr("B&ottom"), "Ctrl+6", self.tr("Look at the model from below")),
            "isometric": (self.tr("&Isometric"), "Ctrl+0", self.tr("Isometric view")),
        }
        for key in STANDARD_VIEWS:
            text, shortcut, tip = view_names[key]
            self.view_actions[key] = self._action(
                text,
                lambda checked=False, k=key: self.set_standard_view(k),
                shortcut,
                "cube" if key == "isometric" else "",
                tip,
            )
        self.act_perspective = self._action(
            self.tr("&Perspective"),
            self.toggle_perspective,
            "P",
            "perspective",
            self.tr("Switch between perspective and orthographic projection"),
            checkable=True,
        )
        self.act_perspective.setChecked(self.settings.get("view/default_projection") == "perspective")

        self.display_group = QActionGroup(self)
        mode_names = {
            "shaded": (self.tr("&Shaded"), "box", "Alt+1"),
            "shaded_edges": (self.tr("Shaded with &Edges"), "cube-3d-sphere", "Alt+2"),
            "wireframe": (self.tr("&Wireframe"), "border-outer", "Alt+3"),
            "transparent": (self.tr("&Transparent"), "eye", "Alt+4"),
        }
        self.display_actions: dict[str, QAction] = {}
        for mode in DISPLAY_MODES:
            text, icon, shortcut = mode_names[mode]
            act = self._action(
                text,
                lambda checked=False, m=mode: self.set_display_mode(m),
                shortcut,
                icon,
                self.tr("Display mode: %1").replace("%1", text.replace("&", "")),
                checkable=True,
            )
            self.display_group.addAction(act)
            self.display_actions[mode] = act
        current_mode = self.settings.get("view/display_mode")
        self.display_actions.get(current_mode, self.display_actions["shaded_edges"]).setChecked(True)

        # --- show / hide / appearance of the selected parts
        self.act_hide = self._action(
            self.tr("&Hide"), self.hide_selected, "H", "eye-closed", self.tr("Hide the selected parts")
        )
        self.act_show = self._action(
            self.tr("&Show"), self.show_selected, None, "eye", self.tr("Show the selected parts")
        )
        self.act_isolate = self._action(
            self.tr("&Isolate"),
            self.isolate_selected,
            "I",
            "zoom-in-area",
            self.tr("Show only the selected parts"),
        )
        self.act_show_all = self._action(
            self.tr("Show &All"), self.show_all, "Shift+H", "stack-2", self.tr("Show all parts")
        )
        self.act_invert = self._action(
            self.tr("In&vert Visibility"),
            self.invert_visibility,
            None,
            "arrows-exchange",
            self.tr("Show the hidden parts and hide the visible ones"),
        )
        self.act_transparent = self._action(
            self.tr("Make &Transparent"),
            self.toggle_transparent,
            "T",
            "box-model-2",
            self.tr("Make the selected parts see-through (again: opaque)"),
        )
        self.act_color = self._action(
            self.tr("Change &Colour…"),
            self.change_color,
            None,
            "palette",
            self.tr("Give the selected parts a colour"),
        )
        self.act_reset_color = self._action(
            self.tr("&Reset Colour"),
            self.reset_color,
            None,
            "palette-off",
            self.tr("Restore the colour from the file"),
        )
        self.act_zoom_selected = self._action(
            self.tr("&Zoom to Selection"),
            self.zoom_to_selection,
            "Z",
            "zoom-in-area",
            self.tr("Zoom to the selected parts"),
        )
        self.act_clear_selection = self._action(
            self.tr("Clear &Selection"),
            self.escape,
            "Esc",
            "square-x",
            self.tr("Deselect everything"),
        )
        self._create_measure_actions()
        self.act_settings = self._action(
            self.tr("&Settings…"),
            self.show_settings,
            "Ctrl+,",
            "adjustments-horizontal",
            self.tr("Units, theme, mouse buttons and other options"),
        )

        self.act_shortcuts = self._action(
            self.tr("&Keyboard Shortcuts"),
            self.show_shortcuts,
            None,
            "keyboard",
            self.tr("List all keyboard shortcuts"),
        )
        self.act_log = self._action(
            self.tr("Open &Log Folder"),
            self.open_log_folder,
            None,
            "",
            self.tr("Show the folder with the program's log files"),
        )
        self.act_about = self._action(
            self.tr("&About %1").replace("%1", APP_NAME),
            self.show_about,
            None,
            "info-circle",
            self.tr("Version and licence information"),
        )

    def _create_measure_actions(self) -> None:
        self.tool_group = QActionGroup(self)
        self.act_navigate = self._action(
            self.tr("&Navigate"),
            lambda: self.set_measure_mode(None),
            "N",
            "focus-2",
            self.tr("Rotate, pan and select parts (stops measuring)"),
            checkable=True,
        )
        self.act_navigate.setChecked(True)
        self.tool_group.addAction(self.act_navigate)
        specs = {
            "distance": (
                self.tr("&Distance"),
                "D",
                "ruler-measure",
                self.tr("Distance between two points, with dX, dY, dZ"),
            ),
            "edge": (
                self.tr("&Edge / Diameter / Area"),
                "E",
                "circle-dot",
                self.tr("Length of an edge, diameter of a circle or cylinder, or area of a face"),
            ),
            "angle": (
                self.tr("&Angle"),
                "A",
                "angle",
                self.tr("Angle between two straight edges or flat faces"),
            ),
            "min_distance": (
                self.tr("&Minimum Distance"),
                "M",
                "vector",
                self.tr("Shortest distance between two parts, faces or edges"),
            ),
            "part": (
                self.tr("&Part Properties"),
                "V",
                "box-model-2",
                self.tr("Volume, surface area, centre of mass and size of a part"),
            ),
        }
        self.measure_actions: dict[str, QAction] = {}
        for mode in MODES:
            text, shortcut, icon, tip = specs[mode]
            act = self._action(
                text,
                lambda checked=False, m=mode: self.set_measure_mode(m),
                shortcut,
                icon,
                tip,
                checkable=True,
            )
            self.tool_group.addAction(act)
            self.measure_actions[mode] = act
        self.act_export_measurements = self._action(
            self.tr("E&xport Measurements…"),
            lambda: self.measure_panel.export_csv(),
            None,
            "table-export",
            self.tr("Save the measurement list as a CSV file"),
        )
        annotation_specs = {
            "note": (
                self.tr("&Note"),
                "Shift+N",
                "message-plus",
                self.tr("Text note with a leader line to a point on the model"),
            ),
            "arrow": (self.tr("A&rrow"), "Shift+A", "arrow-up-right", self.tr("Arrow pointing at the model")),
            "circle": (self.tr("&Circle"), "Shift+C", "circle", self.tr("Circle around an area")),
            "highlight": (
                self.tr("&Highlight"),
                "Shift+L",
                "highlight",
                self.tr("Coloured, see-through marking of an area"),
            ),
        }
        self.annotation_actions: dict[str, QAction] = {}
        for mode in ANNOTATION_MODES:
            text, shortcut, icon, tip = annotation_specs[mode]
            act = self._action(
                text,
                lambda checked=False, m=mode: self.set_annotation_mode(m),
                shortcut,
                icon,
                tip,
                checkable=True,
            )
            self.tool_group.addAction(act)
            self.annotation_actions[mode] = act

    def _create_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu(self.tr("&File"))
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_add)
        self.recent_menu = file_menu.addMenu(self.tr("&Recent Files"))
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        file_menu.addSeparator()
        file_menu.addAction(self.act_export)
        file_menu.addAction(self.act_batch)
        file_menu.addSeparator()
        file_menu.addAction(self.act_close_tab)
        file_menu.addSeparator()
        file_menu.addAction(self.act_exit)

        edit_menu = bar.addMenu(self.tr("&Edit"))
        self._add_selection_actions(edit_menu)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_clear_selection)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_settings)

        view_menu = bar.addMenu(self.tr("&View"))
        view_menu.addAction(self.act_fit)
        views = view_menu.addMenu(self.tr("Standard &Views"))
        for act in self.view_actions.values():
            views.addAction(act)
        view_menu.addAction(self.act_perspective)
        view_menu.addSeparator()
        for act in self.display_actions.values():
            view_menu.addAction(act)
        view_menu.addSeparator()
        view_menu.addAction(self.act_zoom_selected)
        panels = view_menu.addMenu(self.tr("&Panels"))
        panels.addAction(self.tree_dock.toggleViewAction())
        panels.addAction(self.props_dock.toggleViewAction())
        panels.addAction(self.measure_dock.toggleViewAction())
        panels.addAction(self.section_dock.toggleViewAction())
        panels.addAction(self.explode_dock.toggleViewAction())
        panels.addAction(self.annotations_dock.toggleViewAction())
        panels.addAction(self.views_dock.toggleViewAction())
        panels.addAction(self.interference_dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addAction(self.act_explode)
        view_menu.addAction(self.act_views)

        measure_menu = bar.addMenu(self.tr("&Measure"))
        measure_menu.addAction(self.act_navigate)
        measure_menu.addSeparator()
        for act in self.measure_actions.values():
            measure_menu.addAction(act)
        measure_menu.addSeparator()
        measure_menu.addAction(self.act_export_measurements)
        measure_menu.addSeparator()
        measure_menu.addAction(self.act_section)

        annotate_menu = bar.addMenu(self.tr("&Annotate"))
        annotate_menu.addAction(self.act_navigate)
        annotate_menu.addSeparator()
        for act in self.annotation_actions.values():
            annotate_menu.addAction(act)
        annotate_menu.addSeparator()
        annotate_menu.addAction(self.act_annotations)

        tools_menu = bar.addMenu(self.tr("&Tools"))
        tools_menu.addAction(self.act_bom)
        tools_menu.addAction(self.act_interference)
        tools_menu.addSeparator()
        tools_menu.addAction(self.act_export)
        tools_menu.addAction(self.act_batch)

        help_menu = bar.addMenu(self.tr("&Help"))
        help_menu.addAction(self.act_shortcuts)
        help_menu.addAction(self.act_log)
        help_menu.addSeparator()
        help_menu.addAction(self.act_about)

    def _create_toolbar(self) -> None:
        tb = QToolBar(self.tr("Main toolbar"))
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addAction(self.act_open)
        tb.addAction(self.act_add)
        tb.addSeparator()
        tb.addAction(self.act_fit)
        tb.addAction(self.view_actions["isometric"])
        tb.addAction(self.act_perspective)
        tb.addSeparator()
        for act in self.display_actions.values():
            tb.addAction(act)
        tb.addSeparator()
        for act in (self.act_hide, self.act_isolate, self.act_show_all, self.act_transparent, self.act_color):
            tb.addAction(act)
        tb.addSeparator()
        tb.addAction(self.act_navigate)
        for act in self.measure_actions.values():
            tb.addAction(act)
        tb.addAction(self.act_section)
        tb.addAction(self.act_explode)
        tb.addSeparator()
        for act in self.annotation_actions.values():
            tb.addAction(act)
        tb.addAction(self.act_views)
        tb.addSeparator()
        tb.addAction(self.act_bom)
        tb.addAction(self.act_interference)
        tb.addAction(self.act_export)
        self.toolbar = tb

    def _add_selection_actions(self, menu: QMenu) -> None:
        for act in (self.act_hide, self.act_show, self.act_isolate, self.act_show_all, self.act_invert):
            menu.addAction(act)
        menu.addSeparator()
        for act in (self.act_transparent, self.act_color, self.act_reset_color):
            menu.addAction(act)

    def _create_docks(self) -> None:
        self.tree_panel = ModelTreePanel()
        self.tree_panel.nodesSelected.connect(self._on_tree_selection)
        self.tree_panel.contextMenuRequested.connect(self._show_context_menu)
        self.tree_panel.zoomRequested.connect(self.zoom_to_selection)
        self.tree_dock = QDockWidget(self.tr("Model Tree"), self)
        self.tree_dock.setObjectName("model_tree_dock")
        self.tree_dock.setWidget(self.tree_panel)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tree_dock)

        self.properties = PropertiesPanel()
        self.properties.set_units(self.settings.get("units/length"), int(self.settings.get("units/decimals")))
        self.properties.meshUnitsChanged.connect(self._on_mesh_units_changed)
        self.props_dock = QDockWidget(self.tr("Properties"), self)
        self.props_dock.setObjectName("properties_dock")
        self.props_dock.setWidget(self.properties)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.props_dock)

        unit, decimals = self.settings.get("units/length"), int(self.settings.get("units/decimals"))
        self.measure_panel = MeasurementsPanel([self.act_navigate, *self.measure_actions.values()])
        self.measure_panel.set_units(unit, decimals)
        self.measure_panel.unitsChanged.connect(self.set_units)
        self.measure_panel.minDistanceTargetChanged.connect(self._on_min_distance_target)
        self.measure_dock = QDockWidget(self.tr("Measurements"), self)
        self.measure_dock.setObjectName("measurements_dock")
        self.measure_dock.setWidget(self.measure_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.measure_dock)

        self.section_panel = SectionPanel()
        self.section_panel.set_units(unit, decimals)
        self.section_panel.statusMessage.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.section_dock = QDockWidget(self.tr("Section View"), self)
        self.section_dock.setObjectName("section_dock")
        self.section_dock.setWidget(self.section_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.section_dock)
        self.tabifyDockWidget(self.measure_dock, self.section_dock)
        self.measure_dock.raise_()
        self.act_section = self.section_dock.toggleViewAction()
        self.act_section.setText(self.tr("&Section View"))
        self.act_section.setIcon(tool_icon("scissors"))
        self.act_section.setProperty("icon_name", "scissors")
        self.act_section.setShortcut(QKeySequence("S"))
        self.act_section.setToolTip(self.tr("Show the section planes panel (S)"))
        self.act_section.setStatusTip(self.tr("Cut the model with up to three planes"))
        self.addAction(self.act_section)

        self.explode_panel = ExplodePanel()
        self.explode_panel.statusMessage.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.explode_dock = self._add_tool_dock(self.explode_panel, self.tr("Exploded View"), "explode_dock")
        self.act_explode = self._dock_action(
            self.explode_dock,
            self.tr("E&xploded View"),
            "arrows-maximize",
            "X",
            self.tr("Move the parts of an assembly apart"),
        )
        self.annotations_panel = AnnotationsPanel([self.act_navigate, *self.annotation_actions.values()])
        self.annotations_dock = self._add_tool_dock(
            self.annotations_panel, self.tr("Annotations"), "annotations_dock"
        )
        self.act_annotations = self._dock_action(
            self.annotations_dock,
            self.tr("Annotations &Panel"),
            "list-details",
            "Shift+P",
            self.tr("List of notes, arrows and markings"),
        )
        self.views_panel = SavedViewsPanel()
        self.views_panel.statusMessage.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.views_dock = self._add_tool_dock(self.views_panel, self.tr("Saved Views"), "views_dock")
        self.act_views = self._dock_action(
            self.views_dock,
            self.tr("Saved &Views"),
            "bookmark",
            "W",
            self.tr("Store and restore camera, visibility, colours, sections and explode state"),
        )
        self.interference_panel = InterferencePanel()
        self.interference_panel.set_units(unit, decimals)
        self.interference_panel.statusMessage.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.interference_panel.resultShown.connect(self._on_interference_shown)
        self.interference_dock = self._add_tool_dock(
            self.interference_panel, self.tr("Interference Check"), "interference_dock"
        )
        self.act_interference = self._dock_action(
            self.interference_dock,
            self.tr("&Interference Check"),
            "layers-subtract",
            "Ctrl+I",
            self.tr("Find parts that overlap, touch or are too close"),
        )
        self.bom_dialog: Optional[BomDialog] = None
        self.measure_dock.raise_()

    def _add_tool_dock(self, widget: QWidget, title: str, name: str) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(name)
        dock.setWidget(widget)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.measure_dock, dock)
        return dock

    def _dock_action(self, dock: QDockWidget, text: str, icon: str, shortcut: str, tip: str) -> QAction:
        """Action for a tool panel: opens it (or brings its tab to the front), or closes it when in front."""
        act = QAction(text, self)
        act.setCheckable(True)
        act.setIcon(tool_icon(icon))
        act.setProperty("icon_name", icon)
        act.setShortcut(QKeySequence(shortcut))
        act.setToolTip(f"{text.replace('&', '')} ({shortcut})")
        act.setStatusTip(tip)

        def triggered() -> None:
            in_front = dock.isVisible() and not dock.visibleRegion().isEmpty()
            if in_front:
                dock.close()
            else:
                dock.show()
                dock.raise_()
            act.setChecked(dock.isVisible())

        act.triggered.connect(triggered)
        dock.visibilityChanged.connect(lambda *_: act.setChecked(dock.isVisible()))
        act.setChecked(dock.isVisible())
        self.addAction(act)
        return act

    def _create_statusbar(self) -> None:
        sb = self.statusBar()
        self.tool_label = QLabel(self.tr("Navigate"))
        self.tool_label.setToolTip(self.tr("Active tool"))
        self.coord_label = QLabel("")
        self.coord_label.setMinimumWidth(260)
        self.coord_label.setToolTip(self.tr("Model coordinates under the cursor"))
        sb.addPermanentWidget(self.coord_label)
        sb.addPermanentWidget(self.tool_label)
        self.show_hint()

    def show_hint(self) -> None:
        """Show the navigation hint for the current mouse preset."""
        from cadviewer.ui.viewer import MOUSE_PRESETS

        preset = self.settings.get("view/mouse_preset")
        text = translate("MousePresets", MOUSE_PRESETS.get(preset, MOUSE_PRESETS["left_rotate"])[0])
        self.statusBar().showMessage(text + self.tr(" · Double-click: set rotation centre"))

    # ------------------------------------------------------------------ window state
    def _restore_window_state(self) -> None:
        geometry = self.settings.get("window/geometry")
        if isinstance(geometry, (QByteArray, bytes)) and geometry:
            self.restoreGeometry(geometry)
        state = self.settings.get("window/state")
        if isinstance(state, (QByteArray, bytes)) and state:
            self.restoreState(state)
        else:  # first start: sensible panel widths once the window has its size
            QTimer.singleShot(
                0,
                lambda: self.resizeDocks(
                    [self.tree_dock, self.props_dock], [260, 380], Qt.Orientation.Horizontal
                ),
            )
            QTimer.singleShot(
                0,
                lambda: self.resizeDocks(
                    [self.props_dock, self.measure_dock], [380, 320], Qt.Orientation.Vertical
                ),
            )

    def closeEvent(self, event) -> None:
        self.loader.cancel_all()
        self.settings.set("window/geometry", self.saveGeometry())
        self.settings.set("window/state", self.saveState())
        self.settings.sync()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if isinstance(tab, DocumentTab):
                tab.shutdown()
        super().closeEvent(event)

    # ------------------------------------------------------------------ tabs
    def current_tab(self) -> Optional[DocumentTab]:
        """The visible document tab, if any."""
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, DocumentTab) else None

    def _new_tab(self) -> DocumentTab:
        tab = DocumentTab(fallback_dir=app_data_dir() / "sidecars")
        tab.viewer.set_mouse_preset(self.settings.get("view/mouse_preset"))
        tab.viewer.set_projection("perspective" if self.act_perspective.isChecked() else "orthographic")
        mode = next((m for m, a in self.display_actions.items() if a.isChecked()), "shaded_edges")
        tab.viewer.set_display_mode(mode)
        tab.viewer.set_dark_background(self.dark)
        tab.viewer.cursorPosition.connect(self._on_cursor_position)
        tab.viewer.filesDropped.connect(self._on_files_dropped)
        tab.viewer.contextMenuRequested.connect(self._show_context_menu)
        tab.documentsChanged.connect(lambda t=tab: self._refresh_tab_title(t))
        tab.scene.selectionChanged.connect(lambda refs, t=tab: self._on_view_selection(t, refs))
        tab.scene.documentsChanged.connect(lambda t=tab: self._on_scene_changed(t))
        tab.scene.visibilityChanged.connect(self._update_actions)
        tab.scene.visibilityChanged.connect(lambda *_, t=tab: t.section.update_outlines())
        tab.measure_tool.hint.connect(lambda text, t=tab: self._on_tool_hint(t, text))
        tab.annotation_tool.hint.connect(lambda text, t=tab: self._on_tool_hint(t, text))
        tab.message.connect(lambda text, t=tab: self._on_tab_message(t, text))
        tab.viewRestored.connect(lambda view, t=tab: self._on_view_restored(t, view))
        tab.measurements.changed.connect(self._update_actions)
        tab.measure_tool.min_distance_target = self.measure_panel.target.currentData()
        tab.measurements.set_units(
            self.settings.get("units/length"), int(self.settings.get("units/decimals"))
        )
        index = self.tabs.addTab(tab, tab.title())
        self.tabs.setCurrentIndex(index)
        self.stack.setCurrentWidget(self.tabs)
        self._update_actions()
        return tab

    def _refresh_tab_title(self, tab: DocumentTab) -> None:
        index = self.tabs.indexOf(tab)
        if index >= 0:
            self.tabs.setTabText(index, tab.title())
            self.tabs.setTabToolTip(index, tab.tooltip())
        if tab is self.current_tab():
            self._update_window_title()

    @Slot(int)
    def close_tab(self, index: int) -> None:
        """Close the tab at ``index`` (also cancels loads that target it)."""
        widget = self.tabs.widget(index)
        if widget is None:
            return
        for request in self.loader.active:
            if request.target is widget:
                self.loader.cancel(request)
        if isinstance(widget, DocumentTab):
            self.interference_panel.tab_closing(widget)
            if self.bom_dialog is not None and self.bom_dialog.tab is widget:
                self.bom_dialog.set_tab(None)
            widget.shutdown()
            self.tree_panel.remove_scene(widget.scene)
        self.tabs.removeTab(index)
        widget.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentWidget(self.welcome)
        self._update_actions()

    def _on_tab_changed(self, index: int) -> None:
        tab = self.current_tab()
        for other in self._all_tabs():
            if other is not tab:
                other.measure_tool.deactivate()
                other.annotation_tool.deactivate()
        self.measure_panel.set_measurements(tab.measurements if tab else None, tab.title() if tab else "")
        self.section_panel.set_manager(tab.section if tab else None, tab.face_tool if tab else None)
        self.explode_panel.set_manager(tab.explode if tab else None)
        self.annotations_panel.set_annotations(tab.annotations if tab else None)
        self.views_panel.set_views(tab.views if tab else None)
        self.interference_panel.set_tab(tab)
        if self.bom_dialog is not None:
            self.bom_dialog.set_tab(tab)
        if tab is not None:
            if self._annotation_mode:
                self.set_annotation_mode(self._annotation_mode)
            else:
                self.set_measure_mode(self._measure_mode)
        self.tree_panel.set_scene(tab.scene if tab else None)
        self.properties.show_refs(tab.scene if tab else None, tab.scene.selected if tab else [])
        self._update_window_title()
        self._update_actions()

    def _update_window_title(self) -> None:
        tab = self.current_tab()
        if tab and tab.documents:
            self.setWindowTitle(f"{tab.title()} – {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)

    def _update_actions(self) -> None:
        has_tab = self.current_tab() is not None
        for act in [
            self.act_add,
            self.act_close_tab,
            self.act_fit,
            self.act_perspective,
            *self.view_actions.values(),
            *self.display_actions.values(),
            self.act_show_all,
            self.act_invert,
            *self.measure_actions.values(),
            *self.annotation_actions.values(),
            self.act_export,
        ]:
            act.setEnabled(has_tab)
        self.act_export.setEnabled(
            has_tab and bool(self.current_tab().documents) and self._export_job is None
        )
        self.act_export_measurements.setEnabled(
            bool(self.current_tab() and self.current_tab().measurements.items)
        )
        tab = self.current_tab()
        selected = bool(tab and tab.scene.selected)
        for act in (
            self.act_hide,
            self.act_show,
            self.act_isolate,
            self.act_transparent,
            self.act_color,
            self.act_reset_color,
            self.act_zoom_selected,
        ):
            act.setEnabled(selected)
        self.act_clear_selection.setEnabled(has_tab)
        if selected and tab.scene.is_transparent(tab.scene.selected):
            self.act_transparent.setText(self.tr("Make &Opaque"))
        else:
            self.act_transparent.setText(self.tr("Make &Transparent"))
        self.act_zoom_selected.setEnabled(has_tab)

    # ------------------------------------------------------------------ opening files
    def open_dialog(self) -> None:
        """File > Open: choose files, each opens in a new tab."""
        paths = self._ask_files(self.tr("Open Model"))
        self.open_files(paths)

    def add_dialog(self) -> None:
        """File > Add to current tab."""
        paths = self._ask_files(self.tr("Add Model to Current Tab"))
        self.open_files(paths, add_to_current=True)

    def _ask_files(self, title: str) -> list[str]:
        start = self.settings.get("last_folder", "") or str(Path.home())
        paths, _ = QFileDialog.getOpenFileNames(
            self, title, start, ";;".join(tr_core(f) for f in open_file_filters())
        )
        if paths:
            self.settings.set("last_folder", str(Path(paths[0]).parent))
        return paths

    def open_files(self, paths: list[str], add_to_current: bool = False) -> None:
        """Open files: in new tabs, or all into the current tab."""
        unsupported = [p for p in paths if not is_supported(Path(p))]
        if unsupported:
            names = "\n".join(Path(p).name for p in unsupported)
            QMessageBox.information(
                self,
                self.tr("Unsupported file type"),
                self.tr("These files cannot be opened:\n%1\n\nSupported formats:\n%2")
                .replace("%1", names)
                .replace("%2", supported_formats_text()),
            )
        target: Optional[DocumentTab] = self.current_tab() if add_to_current else None
        for p in paths:
            path = Path(p)
            if not is_supported(path):
                continue
            if not path.is_file():
                QMessageBox.warning(
                    self,
                    self.tr("File not found"),
                    self.tr("The file does not exist:\n%1").replace("%1", str(path)),
                )
                continue
            tab = target if target is not None else self._new_tab()
            self.loader.load(path, self.settings.import_options(), target=tab)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.settings.recent_files()
        if not files:
            act = self.recent_menu.addAction(self.tr("(no recent files)"))
            act.setEnabled(False)
            return
        for i, f in enumerate(files, start=1):
            act = self.recent_menu.addAction(f"&{i % 10} {Path(f).name}")
            act.setToolTip(f)
            act.setStatusTip(f)
            act.triggered.connect(lambda checked=False, p=f: self.open_files([p]))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction(self.tr("Clear List"), self.settings.clear_recent_files)

    # ------------------------------------------------------------------ loading callbacks
    def _on_load_progress(self, request: LoadRequest, fraction: float, message: str) -> None:
        widget = self._progress_widgets.get(request.id)
        if widget is None:
            widget = LoadProgressWidget(request)
            widget.cancelRequested.connect(self.loader.cancel)
            self.statusBar().addWidget(widget)
            self._progress_widgets[request.id] = widget
            widget.show()
        widget.set_progress(fraction, message)

    def _remove_progress(self, request: LoadRequest) -> None:
        widget = self._progress_widgets.pop(request.id, None)
        if widget is not None:
            self.statusBar().removeWidget(widget)
            widget.deleteLater()
        if not self._progress_widgets:
            self.show_hint()

    def _target_tab(self, request: LoadRequest) -> Optional[DocumentTab]:
        tab = request.target
        if isinstance(tab, DocumentTab) and self.tabs.indexOf(tab) >= 0:
            return tab
        return None

    def _on_load_finished(self, request: LoadRequest, document: ModelDocument) -> None:
        self._remove_progress(request)
        tab = self._target_tab(request) or self._new_tab()
        tab.add_document(document)
        if tab is self.current_tab():
            self.tree_panel.set_scene(tab.scene)
            self.properties.show_refs(tab.scene, tab.scene.selected)
        self.settings.add_recent_file(request.path)
        if document.warnings:
            self.statusBar().showMessage(" ".join(tr_core(w) for w in document.warnings), 10000)
        else:
            self.statusBar().showMessage(self.tr("Opened %1").replace("%1", request.path.name), 5000)

    def _close_empty_target(self, request: LoadRequest) -> None:
        tab = self._target_tab(request)
        if tab is not None and not tab.documents and not any(r.target is tab for r in self.loader.active):
            self.close_tab(self.tabs.indexOf(tab))

    def _on_load_failed(self, request: LoadRequest, message: str, details: str) -> None:
        self._remove_progress(request)
        self._close_empty_target(request)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr("Could not open file"))
        box.setText(tr_core(message))
        box.setInformativeText(self.tr("Technical details were written to the log file."))
        if details:
            box.setDetailedText(details)
        box.open()

    def _on_load_cancelled(self, request: LoadRequest) -> None:
        self._remove_progress(request)
        self._close_empty_target(request)
        self.statusBar().showMessage(
            self.tr("Loading of %1 cancelled").replace("%1", request.path.name), 5000
        )

    # ------------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            add = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._on_files_dropped(paths, add)
            event.acceptProposedAction()

    def _on_files_dropped(self, paths: list[str], add_to_current: bool) -> None:
        self.open_files(paths, add_to_current=add_to_current and self.current_tab() is not None)

    # ------------------------------------------------------------------ view commands
    def fit_all(self) -> None:
        """Zoom to the whole model."""
        if tab := self.current_tab():
            tab.viewer.fit_all()

    def set_standard_view(self, name: str) -> None:
        """Front, back, left, right, top, bottom or isometric."""
        if tab := self.current_tab():
            tab.viewer.set_standard_view(name)

    def toggle_perspective(self) -> None:
        """Switch the projection of the current tab."""
        if tab := self.current_tab():
            tab.viewer.set_projection("perspective" if self.act_perspective.isChecked() else "orthographic")

    def set_display_mode(self, mode: str) -> None:
        """Change how models are drawn in the current tab."""
        self.settings.set("view/display_mode", mode)
        if tab := self.current_tab():
            tab.viewer.set_display_mode(mode)

    def _on_cursor_position(self, pos) -> None:
        if pos is None:
            self.coord_label.setText("")
        else:
            unit = self.settings.get("units/length")
            d = int(self.settings.get("units/decimals"))
            x, y, z = (to_unit(v, unit) for v in pos)
            self.coord_label.setText(
                f"X {format_number(x, d)}  Y {format_number(y, d)}  Z {format_number(z, d)} {unit}"
            )

    # ------------------------------------------------------------------ selection and visibility
    def _selection(self) -> list[NodeRef]:
        tab = self.current_tab()
        return tab.scene.selected if tab else []

    def _on_tree_selection(self, refs: list[NodeRef]) -> None:
        tab = self.current_tab()
        self.properties.show_refs(tab.scene if tab else None, refs)
        self._update_actions()

    def _on_view_selection(self, tab: DocumentTab, refs: list[NodeRef]) -> None:
        if tab is self.current_tab():
            self.properties.show_refs(tab.scene, refs)
            self._update_actions()
            if len(refs) == 1:
                node = tab.scene.node(refs[0])
                self.statusBar().showMessage(self.tr("Selected: %1").replace("%1", node.name), 4000)

    def _on_scene_changed(self, tab: DocumentTab) -> None:
        if tab is self.current_tab():
            self.properties.refresh()
            self.interference_panel.set_tab(tab)
            if self.bom_dialog is not None and self.bom_dialog.isVisible():
                self.bom_dialog.set_tab(tab)

    def _show_context_menu(self, global_pos) -> None:
        if self.current_tab() is None:
            return
        self._update_actions()
        menu = QMenu(self)
        self._add_selection_actions(menu)
        menu.addSeparator()
        menu.addAction(self.act_zoom_selected)
        menu.exec(global_pos)

    def hide_selected(self) -> None:
        """Hide the selected parts (H)."""
        if (tab := self.current_tab()) and (refs := tab.scene.selected):
            tab.scene.set_visible(refs, False)
            self.properties.show_refs(tab.scene, tab.scene.selected)
            self._update_actions()

    def show_selected(self) -> None:
        """Show the selected parts."""
        if (tab := self.current_tab()) and (refs := tab.scene.selected):
            tab.scene.set_visible(refs, True)

    def isolate_selected(self) -> None:
        """Show only the selected parts (I)."""
        if (tab := self.current_tab()) and (refs := tab.scene.selected):
            tab.scene.isolate(refs)
            tab.scene.select(refs)
            tab.viewer.fit_objects(tab.scene.objects(refs))

    def show_all(self) -> None:
        """Show every part (Shift+H)."""
        if tab := self.current_tab():
            tab.scene.show_all()

    def invert_visibility(self) -> None:
        """Swap shown and hidden parts."""
        if tab := self.current_tab():
            tab.scene.invert_visibility()
            self._update_actions()

    def toggle_transparent(self) -> None:
        """Make the selected parts transparent, or opaque again (T)."""
        if (tab := self.current_tab()) and (refs := tab.scene.selected):
            tab.scene.set_transparent(refs, not tab.scene.is_transparent(refs))
            self._update_actions()

    def change_color(self) -> None:
        """Ask for a colour and apply it to the selected parts."""
        tab = self.current_tab()
        refs = tab.scene.selected if tab else []
        if not refs:
            return
        objs = tab.scene.objects(refs)
        start = objs[0].color_override or objs[0].base_color if objs else (0.7, 0.7, 0.7)
        color = QColorDialog.getColor(QColor.fromRgbF(*start), self, self.tr("Part Colour"))
        if color.isValid():
            tab.scene.set_color(refs, (color.redF(), color.greenF(), color.blueF()))

    def reset_color(self) -> None:
        """Restore the colours from the file for the selected parts."""
        if (tab := self.current_tab()) and (refs := tab.scene.selected):
            tab.scene.set_color(refs, None)

    def zoom_to_selection(self) -> None:
        """Zoom to the selected parts (or everything if nothing is selected)."""
        if tab := self.current_tab():
            tab.viewer.fit_objects(tab.scene.objects(tab.scene.selected))

    def escape(self) -> None:
        """Esc: cancel the current measurement, stop measuring, or deselect everything."""
        tab = self.current_tab()
        if tab is not None and tab.face_tool in tab.viewer.tools:
            tab.face_tool.stop()
            self.section_panel.face_button.setChecked(False)
            return
        if tab is not None and tab.annotation_tool.active:
            if tab.annotation_tool.pending:
                tab.annotation_tool.reset()
                self._on_tool_hint(tab, tab.annotation_tool.step_hint())
            else:
                self.set_measure_mode(None)
            return
        if tab is not None and tab.measure_tool.active:
            if tab.measure_tool.picks:
                tab.measure_tool.reset()
                self._on_tool_hint(tab, tab.measure_tool.step_hint())
            else:
                self.set_measure_mode(None)
            return
        self.clear_selection()

    def clear_selection(self) -> None:
        """Deselect everything."""
        if tab := self.current_tab():
            tab.scene.select([])
            view = self.tree_panel.current_view()
            if view is not None:
                view.select_refs([])
            self.properties.show_refs(tab.scene, [])
            self._update_actions()

    def _on_mesh_units_changed(self, doc_index: int, unit: str) -> None:
        tab = self.current_tab()
        if tab is None or doc_index >= len(tab.documents):
            return
        tab.set_mesh_units(doc_index, unit)
        self.properties.refresh()
        self.interference_panel.set_tab(tab)
        if self.bom_dialog is not None and self.bom_dialog.tab is tab:
            self.bom_dialog.set_tab(tab)
        self.statusBar().showMessage(self.tr("File units set to %1").replace("%1", unit), 5000)

    # ------------------------------------------------------------------ measuring
    _measure_mode: Optional[str] = None

    def set_measure_mode(self, mode: Optional[str]) -> None:
        """Start a measuring tool (one of :data:`MODES`), or go back to navigating (None)."""
        self._measure_mode = mode
        self._annotation_mode = None
        (self.measure_actions[mode] if mode else self.act_navigate).setChecked(True)
        tab = self.current_tab()
        if tab is not None:
            tab.annotation_tool.deactivate()
        if mode is None:
            if tab is not None:
                tab.measure_tool.deactivate()
            self.tool_label.setText(self.tr("Navigate"))
            self.show_hint()
            return
        self.tool_label.setText(self.measure_actions[mode].text().replace("&", ""))
        if tab is None:
            return
        tab.scene.select([])
        tab.measure_tool.activate(mode)
        if self.measure_dock.isHidden():
            self.measure_dock.show()
        self.measure_dock.raise_()

    # ------------------------------------------------------------------ annotations and views
    _annotation_mode: Optional[str] = None

    def set_annotation_mode(self, mode: str) -> None:
        """Start creating annotations of a kind (one of the annotation ``MODES``)."""
        self._annotation_mode = mode
        self._measure_mode = None
        self.annotation_actions[mode].setChecked(True)
        self.tool_label.setText(self.annotation_actions[mode].text().replace("&", ""))
        tab = self.current_tab()
        if tab is None:
            return
        tab.measure_tool.deactivate()
        tab.scene.select([])
        tab.annotation_tool.activate(mode)
        if self.annotations_dock.isHidden():
            self.annotations_dock.show()
        self.annotations_dock.raise_()

    def _on_tab_message(self, tab: DocumentTab, text: str) -> None:
        if tab is self.current_tab():
            self.statusBar().showMessage(text, 10000)

    def _on_view_restored(self, tab: DocumentTab, view) -> None:
        if tab is not self.current_tab():
            return
        projection = view.camera.get("projection") if view.camera else None
        if projection:
            self.act_perspective.setChecked(projection == "perspective")
        if view.display_mode in self.display_actions:
            self.display_actions[view.display_mode].setChecked(True)
        self.properties.show_refs(tab.scene, tab.scene.selected)
        self._update_actions()

    def _on_tool_hint(self, tab: DocumentTab, text: str) -> None:
        if tab is self.current_tab():
            self.statusBar().showMessage(text)
            self._update_actions()

    def _on_min_distance_target(self, target: str) -> None:
        for tab in self._all_tabs():
            tab.measure_tool.min_distance_target = target
            tab.measure_tool.reset()
        tab = self.current_tab()
        if tab is not None and tab.measure_tool.active:
            self._on_tool_hint(tab, tab.measure_tool.step_hint())

    def set_units(self, unit: str, decimals: int) -> None:
        """Change the display unit and decimals everywhere (saved in the settings)."""
        self.settings.set("units/length", unit)
        self.settings.set("units/decimals", decimals)
        self._apply_units()

    def _apply_units(self) -> None:
        unit, decimals = self.settings.get("units/length"), int(self.settings.get("units/decimals"))
        self.properties.set_units(unit, decimals)
        self.measure_panel.set_units(unit, decimals)
        self.section_panel.set_units(unit, decimals)
        self.interference_panel.set_units(unit, decimals)
        if self.bom_dialog is not None:
            self.bom_dialog.set_units(unit, decimals)
        for tab in self._all_tabs():
            tab.measurements.set_units(unit, decimals)

    # ------------------------------------------------------------------ BOM, interference, export
    _export_job: Optional[JobRunner] = None

    def show_bom(self) -> None:
        """Tools > Bill of Materials (a window that follows the current tab)."""
        if self.bom_dialog is None:
            self.bom_dialog = BomDialog(self)
            self.bom_dialog.set_units(
                self.settings.get("units/length"), int(self.settings.get("units/decimals"))
            )
            self.bom_dialog.selectRefs.connect(self._select_from_bom)
        self.bom_dialog.set_tab(self.current_tab())
        self.bom_dialog.show()
        self.bom_dialog.raise_()
        self.bom_dialog.activateWindow()

    def _select_from_bom(self, refs: list) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        tab.scene.select(refs)
        self.properties.show_refs(tab.scene, refs)
        self._update_actions()

    def _on_interference_shown(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            self.properties.show_refs(tab.scene, tab.scene.selected)
        self._update_actions()

    def export_dialog(self) -> None:
        """File > Export: write the model or the selected parts in another format."""
        from cadviewer.core.io.base import ModelExportError
        from cadviewer.core.io.export import ExportSource
        from cadviewer.ui.dialogs.export import ExportDialog

        tab = self.current_tab()
        if tab is None or not tab.documents or self._export_job is not None:
            return
        selected = tab.scene.selected
        dialog = ExportDialog(tab.documents, bool(selected), self.settings, self)
        if selected:
            dialog.document.setCurrentIndex(selected[0].doc)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        index = dialog.document_index
        document = tab.documents[index]
        exporter = dialog.exporter
        options = dialog.options()
        uids = [r.uid for r in selected if r.doc == index] if dialog.selected_only else None
        try:
            source = ExportSource.from_document(document, uids)
        except ModelExportError as exc:
            QMessageBox.warning(self, self.tr("Export"), tr_core(exc.args[0]))
            return
        ext = exporter.extensions[0]
        folder = self.settings.get("export/folder", "") or str(document.path.parent)
        suggested = Path(folder) / (document.path.stem + ("_selection" if uids else "") + ext)
        patterns = " ".join(f"*{e}" for e in exporter.extensions)
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Export As"), str(suggested), f"{exporter.format_name} ({patterns})"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() not in exporter.extensions:
            target = target.with_name(target.name + ext)
        if target.resolve() == document.path.resolve():
            QMessageBox.warning(
                self,
                self.tr("Export"),
                self.tr("The original model file cannot be overwritten. Choose another name."),
            )
            return
        self.settings.set("export/folder", str(target.parent))
        self._start_export(source, target, options)

    def _start_export(self, source, target: Path, options) -> None:
        from cadviewer.core.io.export import export_job

        runner = JobRunner(self)
        widget = JobProgressWidget(runner, self.tr("Exporting %1…").replace("%1", target.name))
        self.statusBar().addWidget(widget)
        widget.show()
        self._export_job = runner

        def done() -> None:
            self.statusBar().removeWidget(widget)
            widget.deleteLater()
            self._export_job = None
            runner.deleteLater()
            self._update_actions()

        runner.finished.connect(
            lambda _r: self.statusBar().showMessage(
                self.tr("Exported to %1").replace("%1", str(target)), 10000
            )
        )
        runner.failed.connect(lambda message, details: self._export_failed(target, message, details))
        runner.cancelled.connect(lambda: self.statusBar().showMessage(self.tr("Export cancelled."), 5000))
        runner.ended.connect(done)
        runner.start(export_job, source, str(target), options, name="export")
        self._update_actions()

    def _export_failed(self, target: Path, message: str, details: str) -> None:
        log.error("Export to %s failed: %s\n%s", target, message, details)
        box = QMessageBox(QMessageBox.Icon.Warning, self.tr("Export failed"), message, parent=self)
        if details:
            box.setDetailedText(details)
        box.exec()

    def batch_dialog(self) -> None:
        """File > Batch Conversion."""
        from cadviewer.ui.dialogs.export import BatchDialog

        dialog = BatchDialog(self.settings, self.settings.import_options(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()

    # ------------------------------------------------------------------ settings and theme
    def show_settings(self) -> None:
        """Edit > Settings."""
        from cadviewer.ui.dialogs.settings import SettingsDialog

        language_before = self.settings.get("ui/language")
        if SettingsDialog(self.settings, self).exec():
            self.apply_settings()
            if self.settings.get("ui/language") != language_before:
                QMessageBox.information(
                    self,
                    self.tr("Language"),
                    self.tr("The new language is used after restarting %1.").replace("%1", APP_NAME),
                )

    def apply_settings(self) -> None:
        """Apply changed settings to the open tabs and panels."""
        self.apply_theme()
        preset = self.settings.get("view/mouse_preset")
        for tab in self._all_tabs():
            tab.viewer.set_mouse_preset(preset)
        self._apply_units()
        mode = self.settings.get("view/display_mode")
        if mode in self.display_actions:
            self.display_actions[mode].setChecked(True)
            self.set_display_mode(mode)
        self.show_hint()

    def apply_theme(self) -> None:
        """Apply the light/dark theme from the settings (or the system's)."""
        app = QApplication.instance()
        if app is None:
            return
        self.dark = apply_theme(app, self.settings.get("ui/theme"))
        for act in self.findChildren(QAction):
            name = act.property("icon_name")
            if name:
                act.setIcon(tool_icon(name))
        self.tree_panel.refresh_icons()
        for tab in self._all_tabs():
            tab.viewer.set_dark_background(self.dark)

    def _on_system_scheme_changed(self, *args) -> None:
        if self.settings.get("ui/theme") == "system":
            self.apply_theme()

    def _all_tabs(self) -> list[DocumentTab]:
        return [w for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), DocumentTab)]

    # ------------------------------------------------------------------ help
    def show_shortcuts(self) -> None:
        """Help > Keyboard shortcuts."""
        from cadviewer.ui.dialogs.shortcuts import ShortcutsDialog

        ShortcutsDialog(self.actions(), self).exec()

    def show_about(self) -> None:
        """Help > About."""
        from cadviewer.ui.dialogs.about import AboutDialog

        AboutDialog(self).exec()

    def open_log_folder(self) -> None:
        """Help > Open log folder."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir())))
