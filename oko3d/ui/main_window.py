"""The main window: top bar with tabs, tool rail and panels, 3D view, inspector, status line."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

import shiboken6
from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QGuiApplication,
    QImage,
    QKeySequence,
    QPageLayout,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from oko3d.app_info import APP_NAME
from oko3d.core.io.base import (
    is_supported,
    open_file_filters,
    supported_formats_text,
)
from oko3d.core.model import ModelDocument
from oko3d.core.units import format_number, to_unit
from oko3d.ui.annotation_panel import AnnotationsPanel
from oko3d.ui.annotations import MODES as ANNOTATION_MODES
from oko3d.ui.bom import BomDialog, BomPanel
from oko3d.ui.compare import ComparePanel
from oko3d.ui.document_tab import DocumentTab
from oko3d.ui.explode import ExplodePanel
from oko3d.ui.i18n import tr_core, translate
from oko3d.ui.icons import app_icon, tool_icon
from oko3d.ui.interference import InterferencePanel
from oko3d.ui.jobs import JobProgressWidget, JobRunner
from oko3d.ui.loading import LoadController, LoadProgressWidget, LoadRequest
from oko3d.ui.measure.panel import MeasurementsPanel
from oko3d.ui.measure.tool import MODES
from oko3d.ui.model_tree import ModelTreePanel
from oko3d.ui.properties_panel import PropertiesPanel
from oko3d.ui.saved_views import SavedViewsPanel
from oko3d.ui.scene import NodeRef
from oko3d.ui.section import SectionPanel
from oko3d.ui.shell.panels import PanelHost
from oko3d.ui.shell.rail import ToolRail
from oko3d.ui.shell.tabs import DocumentTabs
from oko3d.ui.shell.toast import Toast
from oko3d.ui.shell.top_bar import TopBar
from oko3d.ui.shell.viewport_toolbar import ViewportArea
from oko3d.ui.shell.welcome import WelcomePage, thumbnail_path
from oko3d.ui.shell.workspace import Workspace
from oko3d.ui.theme import apply_theme, resolve_dark, set_native_title_bar
from oko3d.ui.viewer import DISPLAY_MODES, STANDARD_VIEWS
from oko3d.utils.paths import app_data_dir, log_dir
from oko3d.utils.settings import Settings

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """The main window."""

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

        self.tabs = DocumentTabs(self)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.welcome = WelcomePage()
        self.welcome.openDialogRequested.connect(lambda: self.open_dialog())
        self.welcome.openRequested.connect(lambda path: self.open_files([path]))
        self.welcome.removeRequested.connect(self._remove_recent)
        self.welcome.clearRequested.connect(self._clear_recent)
        self.welcome.set_recent(self.settings.recent_files())
        self.stack = QStackedWidget()
        self.stack.setObjectName("AppBackground")
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.tabs.stack)
        self.dark = resolve_dark(self.settings.get("ui/theme"))

        self._create_actions()
        self._create_panels()
        self._create_menus()
        self._create_shell()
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
        self.act_screenshot = self._action(
            self.tr("Save &Screenshot…"),
            self.screenshot_dialog,
            "Ctrl+Shift+S",
            "camera",
            self.tr("Save the current view as a PNG image"),
        )
        self.act_print = self._action(
            self.tr("&Print View…"),
            self.print_view,
            QKeySequence.StandardKey.Print,
            "printer",
            self.tr("Print the current view with a title block"),
        )
        self.act_view_pdf = self._action(
            self.tr("Export View as P&DF…"),
            self.export_view_pdf,
            None,
            "file-down",
            self.tr("Save the current view with a title block as a PDF file"),
        )
        self.act_batch = self._action(
            self.tr("&Batch Conversion…"),
            self.batch_dialog,
            "Ctrl+Shift+B",
            "files",
            self.tr("Convert all model files in a folder to another format"),
        )
        self.act_bom_table = self._action(
            self.tr("Full &BOM Table…"),
            self.show_bom,
            None,
            "table",
            self.tr("The bill of materials as a large table with all columns"),
        )
        self.act_exit = self._action(
            self.tr("E&xit"), self.close, QKeySequence.StandardKey.Quit, "", self.tr("Quit")
        )

        self.act_fit = self._action(
            self.tr("&Fit All"), self.fit_all, "F", "fit", self.tr("Zoom to show the whole model")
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
        self.act_fullscreen = self._action(
            self.tr("&Full Screen"),
            self.toggle_fullscreen,
            "F11",
            "fullscreen",
            self.tr("Hide the panels and use the whole screen for the model"),
            checkable=True,
        )
        self.act_palette = self._action(
            self.tr("Command &Palette…"),
            self.show_command_palette,
            "Ctrl+K",
            "search",
            self.tr("Find any command, panel, setting or recent file"),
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
            self.tr("&Select"),
            lambda: self.set_measure_mode(None),
            "N",
            "select",
            self.tr("Rotate, pan and select parts (stops measuring; also Esc)"),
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
        """The ☰ menu (on macOS the system menu bar)."""
        native = sys.platform == "darwin"
        self.app_menu: Optional[QMenu] = None if native else QMenu(self)
        bar = self.menuBar() if native else self.app_menu
        if not native:
            self.menuBar().hide()
        file_menu = bar.addMenu(self.tr("&File"))
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_add)
        self.recent_menu = file_menu.addMenu(self.tr("&Recent Files"))
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        file_menu.addSeparator()
        file_menu.addAction(self.act_export)
        file_menu.addAction(self.act_batch)
        file_menu.addSeparator()
        file_menu.addAction(self.act_screenshot)
        file_menu.addAction(self.act_print)
        file_menu.addAction(self.act_view_pdf)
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
        view_menu.addAction(self.act_fullscreen)
        view_menu.addSeparator()
        for act in self.panel_actions.values():
            view_menu.addAction(act)

        tools_menu = bar.addMenu(self.tr("&Tools"))
        for act in self.measure_actions.values():
            tools_menu.addAction(act)
        tools_menu.addAction(self.act_export_measurements)
        tools_menu.addSeparator()
        for act in self.annotation_actions.values():
            tools_menu.addAction(act)
        tools_menu.addSeparator()
        tools_menu.addAction(self.act_bom)
        tools_menu.addAction(self.act_bom_table)
        tools_menu.addAction(self.act_interference)
        tools_menu.addAction(self.act_compare)

        help_menu = bar.addMenu(self.tr("&Help"))
        help_menu.addAction(self.act_shortcuts)
        help_menu.addAction(self.act_log)
        help_menu.addSeparator()
        help_menu.addAction(self.act_about)
        self.menus = [file_menu, edit_menu, view_menu, tools_menu, help_menu]

    def _create_shell(self) -> None:
        """Top bar, tool rail, panel host, 3D view and inspector."""
        self.top_bar = TopBar(self.tabs.bar, self.app_menu)
        self.top_bar.set_new_tab_tooltip(self.act_open.toolTip())
        self.top_bar.newTabRequested.connect(self.open_dialog)
        self.top_bar.settingsRequested.connect(self.show_settings)
        self.top_bar.paletteRequested.connect(self.show_command_palette)

        self.rail = ToolRail()
        rail_items = [
            ("model", "model", self.act_model_panel),
            ("measure", "measure", self.act_measure_panel),
            ("section", "section", self.act_section),
            ("explode", "explode", self.act_explode),
            ("annotate", "annotate", self.act_annotations),
            ("views", "views", self.act_views),
            ("bom", "bom", self.act_bom),
            ("interference", "interference", self.act_interference),
            ("compare", "compare", self.act_compare),
        ]
        for key, role, act in rail_items:
            self.rail.add(key, role, act.toolTip())
        self.rail.add("help", "keyboard", self.act_shortcuts.text().replace("&", ""), bottom=True)
        self.rail.activated.connect(self._on_rail)

        self.viewport_area = ViewportArea(self.stack)
        self.toast = Toast(self.viewport_area)
        tb = self.viewport_area.toolbar
        tb.add_action(self.act_navigate)
        tb.add_action(self.act_fit)
        tb.add_separator()
        tb.add_action(self.act_measure_panel)
        tb.add_action(self.act_section)
        tb.add_separator()
        display_menu = QMenu(self)
        for act in self.display_actions.values():
            display_menu.addAction(act)
        self.display_button = tb.add_menu_button(
            "display-shaded_edges", self.tr("Display mode"), display_menu
        )
        views_menu = QMenu(self)
        for act in self.view_actions.values():
            views_menu.addAction(act)
        views_menu.addSeparator()
        views_menu.addAction(self.act_perspective)
        tb.add_menu_button("standard-views", self.tr("Standard views and projection"), views_menu)
        tb.add_separator()
        tb.add_action(self.act_fullscreen)
        self.workspace = Workspace(self.rail, self.panel_host, self.viewport_area, self.properties)
        self.workspace.widthsChanged.connect(self._save_layout)
        central = QWidget()
        central.setObjectName("AppBackground")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        layout.addWidget(self.workspace, 1)
        self.setCentralWidget(central)

    # ------------------------------------------------------------------ panels
    def _on_rail(self, key: str) -> None:
        if key == "help":
            self.show_shortcuts()
            self.rail.buttons["help"].setChecked(False)
        else:
            self.toggle_panel(key)

    def current_panel(self) -> Optional[str]:
        """Key of the open tool panel (None if the panel is collapsed)."""
        return self.panel_host.current if self.workspace.panel_open() else None

    def toggle_panel(self, key: str) -> None:
        """Open the panel ``key``, or close it if it is the open one."""
        if self.current_panel() == key:
            self.close_panel()
        else:
            self.open_panel(key)

    def open_panel(self, key: str, start_tool: bool = True) -> None:
        """Show the tool panel ``key`` (only one panel is open at a time)."""
        previous = self.current_panel()
        if previous and previous != key:
            self._leave_panel(previous)
        self.panel_host.show_page(key)
        self.workspace.set_panel_visible(True)
        self._sync_panel_state()
        self.settings.set("layout/panel", key)
        if key == "measure" and start_tool and self._measure_mode is None:
            self.set_measure_mode(self._last_measure_mode or MODES[0])
        elif key == "compare":
            self.compare_panel.enter()

    def close_panel(self) -> None:
        """Collapse the tool panel."""
        previous = self.current_panel()
        if previous:
            self._leave_panel(previous)
        self.workspace.set_panel_visible(False)
        self._sync_panel_state()
        self.settings.set("layout/panel", "")

    def _leave_panel(self, key: str) -> None:
        """Stop the tool of a panel that is being closed or replaced."""
        tab = self.current_tab()
        if key == "measure" and self._measure_mode is not None:
            self.set_measure_mode(None)
        elif key == "annotate" and self._annotation_mode is not None:
            self.set_measure_mode(None)
        elif key == "compare":
            self.compare_panel.leave()
        elif key == "section" and tab is not None and tab.face_tool in tab.viewer.tools:
            tab.face_tool.stop()
            self.section_panel.face_button.setChecked(False)

    def _sync_panel_state(self) -> None:
        current = self.current_panel()
        self.rail.set_active(current)
        for key, act in self.panel_actions.items():
            act.setChecked(key == current)

    def _update_badges(self) -> None:
        """Dots on rail icons of tools that are still in effect (sections, explode)."""
        tab = self.current_tab()
        self.rail.set_badge("section", bool(tab and any(p.enabled for p in tab.section.planes)))
        self.rail.set_badge("explode", bool(tab and tab.explode.state.is_exploded))
        self.rail.set_badge("interference", bool(tab and tab.interference_overlay))

    def _update_inspector(self) -> None:
        tab = self.current_tab()
        self.workspace.set_inspector_visible(bool(tab and tab.scene.selected) and not self._fullscreen)

    def _save_layout(self) -> None:
        self.settings.set("layout/panel_width", self.workspace.panel_width)
        self.settings.set("layout/inspector_width", self.workspace.inspector_width)

    def notify(self, text: str, kind: str = "info") -> None:
        """Short feedback for a completed action, shown as a toast over the 3D view.

        ``kind`` is "info", "success", "warning" or "error".
        """
        self.last_message = text
        if hasattr(self, "toast"):
            self.toast.show_message(text, kind)
        log.info("%s", text)

    def _remove_recent(self, path: str) -> None:
        self.settings.q.setValue("recent_files", [f for f in self.settings.recent_files() if f != path])
        self.welcome.set_recent(self.settings.recent_files())

    def _clear_recent(self) -> None:
        self.settings.clear_recent_files()
        self.welcome.set_recent([])

    def _save_thumbnail(self, tab: "DocumentTab", path: Path) -> None:
        """Store a small picture of a freshly opened model for the welcome screen."""
        if not shiboken6.isValid(tab) or not tab.documents or not tab.viewer.isVisible():
            return
        try:
            target = thumbnail_path(path)
            tmp = target.with_suffix(".tmp.png")
            tab.viewer.screenshot(str(tmp))
            image = QImage(str(tmp))
            tmp.unlink(missing_ok=True)
            if image.isNull():
                return
            # the model fills the middle after "fit all"; leave out the view cube in the corner
            w, h = image.width(), image.height()
            image = image.copy(int(w * 0.15), int(h * 0.12), int(w * 0.7), int(h * 0.76))
            image = image.scaled(
                480,
                290,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x, y = (image.width() - 480) // 2, (image.height() - 290) // 2
            image.copy(x, y, 480, 290).save(str(target))
        except Exception:  # a thumbnail is a nicety: never disturb the user
            log.debug("thumbnail failed for %s", path, exc_info=True)

    def _add_selection_actions(self, menu: QMenu) -> None:
        for act in (self.act_hide, self.act_show, self.act_isolate, self.act_show_all, self.act_invert):
            menu.addAction(act)
        menu.addSeparator()
        for act in (self.act_transparent, self.act_color, self.act_reset_color):
            menu.addAction(act)

    def _create_panels(self) -> None:
        """Create the tool panels and the inspector."""
        unit, decimals = self.settings.get("units/length"), int(self.settings.get("units/decimals"))
        self.panel_actions: dict[str, QAction] = {}
        self.tree_panel = ModelTreePanel()
        self.tree_panel.nodesSelected.connect(self._on_tree_selection)
        self.tree_panel.contextMenuRequested.connect(self._show_context_menu)
        self.tree_panel.zoomRequested.connect(self.zoom_to_selection)

        self.properties = PropertiesPanel()
        self.properties.setObjectName("Inspector")
        self.properties.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.properties.set_units(unit, decimals)
        self.properties.meshUnitsChanged.connect(self._on_mesh_units_changed)
        self.properties.valueCopied.connect(
            lambda text: self.notify(self.tr("Copied “%1”").replace("%1", text))
        )
        self.properties.setMinimumWidth(220)
        self.properties.setMaximumWidth(520)

        self.measure_panel = MeasurementsPanel(self.measure_actions)
        self.measure_panel.set_units(unit, decimals)
        self.measure_panel.unitsChanged.connect(self.set_units)
        self.measure_panel.minDistanceTargetChanged.connect(self._on_min_distance_target)

        self.section_panel = SectionPanel()
        self.section_panel.set_units(unit, decimals)
        self.section_panel.statusMessage.connect(self.notify)

        self.explode_panel = ExplodePanel()
        self.explode_panel.statusMessage.connect(self.notify)
        self.annotations_panel = AnnotationsPanel(self.annotation_actions)
        self.views_panel = SavedViewsPanel()
        self.views_panel.statusMessage.connect(self.notify)

        self.interference_panel = InterferencePanel()
        self.interference_panel.set_units(unit, decimals)
        self.interference_panel.statusMessage.connect(self.notify)
        self.interference_panel.resultShown.connect(self._on_interference_shown)
        self.compare_panel = ComparePanel()
        self.compare_panel.set_units(unit, decimals)
        self.compare_panel.statusMessage.connect(self.notify)
        self.compare_panel.addModelRequested.connect(self.add_dialog)
        self.bom_dialog: Optional[BomDialog] = None
        self.bom_panel = BomPanel()
        self.bom_panel.set_units(unit, decimals)
        self.bom_panel.selectRefs.connect(self._select_from_bom)
        self.bom_panel.openTableRequested.connect(self.show_bom)

        self.panel_host = PanelHost()
        self.panel_host.closeRequested.connect(self.close_panel)
        host = self.panel_host
        host.add_page("model", self.tr("Model"), self.tree_panel)
        host.add_page(
            "measure",
            self.tr("Measure"),
            self.measure_panel,
            self.measure_panel.menu,
            self.measure_panel.header_widgets(),
        )
        self.measure_panel.menuAvailable.connect(lambda ok: host.set_menu_available("measure", ok))
        host.add_page("section", self.tr("Section"), self.section_panel, self.section_panel.menu)
        host.add_page("explode", self.tr("Explode"), self.explode_panel)
        host.add_page("annotate", self.tr("Annotate"), self.annotations_panel, self.annotations_panel.menu)
        self.annotations_panel.menuAvailable.connect(lambda ok: host.set_menu_available("annotate", ok))
        host.add_page("views", self.tr("Saved Views"), self.views_panel)
        host.add_page("bom", self.tr("Bill of Materials"), self.bom_panel, self.bom_panel.menu)
        self.bom_panel.menuAvailable.connect(lambda ok: host.set_menu_available("bom", ok))
        host.add_page(
            "interference", self.tr("Interference"), self.interference_panel, self.interference_panel.menu
        )
        self.interference_panel.menuAvailable.connect(lambda ok: host.set_menu_available("interference", ok))
        host.add_page("compare", self.tr("Compare"), self.compare_panel, self.compare_panel.menu)
        self.compare_panel.menuAvailable.connect(lambda ok: host.set_menu_available("compare", ok))

        self.act_model_panel = self._panel_action(
            "model",
            self.tr("&Model Tree"),
            "model",
            "Ctrl+Shift+M",
            self.tr("Assembly structure, search, show and hide"),
        )
        self.act_measure_panel = self._panel_action(
            "measure",
            self.tr("&Measure"),
            "measure",
            "",
            self.tr("Measure distances, angles, radii and areas"),
        )
        self.act_section = self._panel_action(
            "section",
            self.tr("&Section View"),
            "section",
            "S",
            self.tr("Cut the model with up to three planes"),
        )
        self.act_explode = self._panel_action(
            "explode",
            self.tr("E&xploded View"),
            "explode",
            "X",
            self.tr("Move the parts of an assembly apart"),
        )
        self.act_annotations = self._panel_action(
            "annotate", self.tr("&Annotate"), "annotate", "Shift+P", self.tr("Notes, arrows and markings")
        )
        self.act_views = self._panel_action(
            "views",
            self.tr("Saved &Views"),
            "views",
            "W",
            self.tr("Store and restore camera, visibility, colours, sections and explode state"),
        )
        self.act_bom = self._panel_action(
            "bom",
            self.tr("&Bill of Materials"),
            "bom",
            "Ctrl+B",
            self.tr("List of all parts with quantity, material and weight"),
        )
        self.act_interference = self._panel_action(
            "interference",
            self.tr("&Interference Check"),
            "interference",
            "Ctrl+I",
            self.tr("Find parts that overlap, touch or are too close"),
        )
        self.act_compare = self._panel_action(
            "compare",
            self.tr("&Compare Models"),
            "compare",
            "Ctrl+Shift+C",
            self.tr("Similarity check of two models: alignment, colour map and report"),
        )

    def _panel_action(self, key: str, text: str, role: str, shortcut: str, tip: str) -> QAction:
        """Checkable action that opens (or closes) the tool panel ``key``."""
        act = QAction(text, self)
        act.setCheckable(True)
        act.setIcon(tool_icon(role))
        act.setProperty("icon_name", role)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
            native = act.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            act.setToolTip(f"{text.replace('&', '')}  {native}")
        else:
            act.setToolTip(text.replace("&", ""))
        act.setStatusTip(tip)
        act.triggered.connect(lambda checked=False, k=key: self.toggle_panel(k))
        self.addAction(act)
        self.panel_actions[key] = act
        return act

    def _create_statusbar(self) -> None:
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.summary_label = QLabel("")
        self.summary_label.setToolTip(self.tr("Display unit, parts and selection"))
        self.last_message = ""
        self.coord_label = QLabel("")
        self.coord_label.setMinimumWidth(220)
        self.coord_label.setToolTip(self.tr("Model coordinates under the cursor"))
        self.hint_label = QLabel("")
        self.tool_label = QLabel(self.tr("Select"))
        self.tool_label.hide()  # kept for tests and the window title; the hint says it all
        sb.addWidget(self.summary_label, 1)
        sb.addPermanentWidget(self.coord_label)
        sb.addPermanentWidget(self.hint_label)
        self.show_hint()
        self._update_summary()

    def _update_summary(self) -> None:
        tab = self.current_tab()
        unit = self.settings.get("units/length")
        parts = [unit]
        if tab is not None and tab.documents:
            count = len(tab.scene.leaves(tab.scene.root_refs()))
            parts.append(self.tr("%n part(s)", "", count))
            if tab.scene.selected:
                parts.append(self.tr("%n selected", "", len(tab.scene.selected)))
        self.summary_label.setText("  ·  ".join(parts))

    def show_hint(self) -> None:
        """Show the navigation hint for the current mouse preset."""
        from oko3d.ui.viewer import MOUSE_PRESETS

        preset = self.settings.get("view/mouse_preset")
        text = translate("MousePresets", MOUSE_PRESETS.get(preset, MOUSE_PRESETS["left_rotate"])[0])
        self.hint_label.setText(text + self.tr(" · Double-click: set rotation centre"))

    # ------------------------------------------------------------------ window state
    def _restore_window_state(self) -> None:
        geometry = self.settings.get("window/geometry")
        if isinstance(geometry, (QByteArray, bytes)) and geometry:
            self.restoreGeometry(geometry)
        for name, attr in (
            ("layout/panel_width", "panel_width"),
            ("layout/inspector_width", "inspector_width"),
        ):
            try:
                value = int(self.settings.get(name) or 0)
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                setattr(self.workspace, attr, value)
        last = self.settings.get("layout/panel")
        if last is None:
            last = "model"  # first start: show the model tree
        if last in self.panel_host.pages:
            self.workspace.animate = False
            self.open_panel(last, start_tool=False)
            self.workspace.animate = True

    def closeEvent(self, event) -> None:
        self.loader.cancel_all()
        self.settings.set("window/geometry", self.saveGeometry())
        self.workspace.finish_animations()
        self._save_layout()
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
        self.stack.setCurrentWidget(self.tabs.stack)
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
            self.compare_panel.tab_closing(widget)
            if self.bom_panel.tab is widget:
                self.bom_panel.set_tab(None)
            if self.bom_dialog is not None and self.bom_dialog.tab is widget:
                self.bom_dialog.set_tab(None)
            widget.shutdown()
            self.tree_panel.remove_scene(widget.scene)
        self.tabs.removeTab(index)
        widget.deleteLater()
        if self.tabs.count() == 0:
            self.welcome.set_recent(self.settings.recent_files())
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
        self.compare_panel.set_tab(tab)
        self.bom_panel.set_tab(tab)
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
        has_model = has_tab and bool(self.current_tab().documents)
        for act in (self.act_screenshot, self.act_print, self.act_view_pdf):
            act.setEnabled(has_model)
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
        if hasattr(self, "viewport_area"):
            self.viewport_area.set_toolbar_visible(self.tabs.count() > 0)
            mode = next((m for m, a in self.display_actions.items() if a.isChecked()), "shaded_edges")
            self.display_button.setProperty("icon_name", f"display-{mode}")
            self.display_button.setIcon(tool_icon(f"display-{mode}"))
        if hasattr(self, "summary_label"):
            self._update_summary()
            self._update_badges()
            self._update_inspector()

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
        if len(tab.documents) == 1:
            QTimer.singleShot(800, lambda t=tab, p=request.path: self._save_thumbnail(t, p))
        if document.warnings:
            self.notify(" ".join(tr_core(w) for w in document.warnings), "warning")
        else:
            self.notify(self.tr("Opened %1").replace("%1", request.path.name), "success")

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
        self.notify(self.tr("Loading of %1 cancelled").replace("%1", request.path.name))

    # ------------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.welcome.drop.set_active(True)

    def dragLeaveEvent(self, event) -> None:
        self.welcome.drop.set_active(False)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.welcome.drop.set_active(False)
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
        self._update_actions()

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

    def _on_scene_changed(self, tab: DocumentTab) -> None:
        if tab is self.current_tab():
            self.properties.refresh()
            self._update_actions()
            self.interference_panel.set_tab(tab)
            self.compare_panel.documents_changed(tab)
            self.bom_panel.set_tab(tab)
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
        self.bom_panel.set_tab(tab)
        if self.bom_dialog is not None and self.bom_dialog.tab is tab:
            self.bom_dialog.set_tab(tab)
        self.notify(self.tr("File units set to %1").replace("%1", unit))

    # ------------------------------------------------------------------ measuring
    _measure_mode: Optional[str] = None
    _last_measure_mode: Optional[str] = None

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
        self._last_measure_mode = mode
        tab.scene.select([])
        tab.measure_tool.activate(mode)
        if self.current_panel() != "measure":
            self.open_panel("measure", start_tool=False)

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
        if self.current_panel() != "annotate":
            self.open_panel("annotate")

    def _on_tab_message(self, tab: DocumentTab, text: str) -> None:
        if tab is self.current_tab():
            self.notify(text)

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
            self.hint_label.setText(text)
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
        self.compare_panel.set_units(unit, decimals)
        self.bom_panel.set_units(unit, decimals)
        if self.bom_dialog is not None:
            self.bom_dialog.set_units(unit, decimals)
        for tab in self._all_tabs():
            tab.measurements.set_units(unit, decimals)

    # ------------------------------------------------------------------ screenshot, print, PDF
    def _title_block(self, tab: DocumentTab):
        from oko3d.ui.print_view import TitleBlock

        document = tab.documents[0]
        return TitleBlock(
            title=tab.title(),
            file=str(document.path),
            units=self.settings.get("units/length"),
            model_width_mm=tab.viewer.view_width_mm(),
        )

    def _ask_save_path(self, title: str, key: str, suggested_name: str, file_filter: str) -> Optional[Path]:
        tab = self.current_tab()
        folder = self.settings.get(key, "") or (
            str(tab.documents[0].path.parent) if tab else str(Path.home())
        )
        path, _ = QFileDialog.getSaveFileName(self, title, str(Path(folder) / suggested_name), file_filter)
        if not path:
            return None
        self.settings.set(key, str(Path(path).parent))
        return Path(path)

    def screenshot_dialog(self) -> None:
        """File > Save Screenshot: the current view as PNG, optionally transparent."""
        from oko3d.ui.dialogs.screenshot import ScreenshotDialog

        tab = self.current_tab()
        if tab is None or not tab.documents:
            return
        dialog = ScreenshotDialog(bool(self.settings.get("screenshot/transparent", False)), self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        transparent = dialog.transparent
        self.settings.set("screenshot/transparent", transparent)
        path = self._ask_save_path(
            self.tr("Save Screenshot"),
            "screenshot/folder",
            tab.documents[0].path.stem + ".png",
            self.tr("PNG images (*.png)"),
        )
        if path is None:
            return
        if path.suffix.lower() != ".png":
            path = path.with_suffix(".png")
        image = tab.viewer.capture("transparent" if transparent else "view")
        if image is None or not image.save(str(path), "PNG"):
            QMessageBox.warning(self, self.tr("Save Screenshot"), self.tr("The image could not be saved."))
            return
        log.info("Saved screenshot %s", path)
        self.notify(self.tr("Screenshot saved: %1").replace("%1", path.name), "success")

    def print_view(self) -> None:
        """File > Print View: the current view with a title block on a printer."""
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        from oko3d.ui.print_view import print_page

        tab = self.current_tab()
        if tab is None or not tab.documents:
            return
        block = self._title_block(tab)
        image = tab.viewer.capture("white")
        if image is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        printer.setDocName(block.title)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle(self.tr("Print View"))
        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return
        print_page(printer, image, block)
        log.info("Printed %s", block.title)
        self.notify(self.tr("Sent to the printer."), "success")

    def export_view_pdf(self, path: Optional[Path] = None) -> Optional[Path]:
        """File > Export View as PDF: the page that Print View would print, as a PDF file."""
        from oko3d.ui.print_view import write_pdf

        tab = self.current_tab()
        if tab is None or not tab.documents:
            return None
        if path is None:
            path = self._ask_save_path(
                self.tr("Export View as PDF"),
                "print/folder",
                tab.documents[0].path.stem + ".pdf",
                self.tr("PDF files (*.pdf)"),
            )
            if path is None:
                return None
        if path.suffix.lower() != ".pdf":
            path = path.with_suffix(".pdf")
        block = self._title_block(tab)
        image = tab.viewer.capture("white")
        if image is None:
            return None
        try:
            write_pdf(path, image, block)
        except OSError as exc:
            QMessageBox.warning(self, self.tr("Export View as PDF"), str(exc))
            return None
        if not path.exists():
            QMessageBox.warning(
                self, self.tr("Export View as PDF"), self.tr("The PDF file could not be written.")
            )
            return None
        log.info("Exported view as PDF %s", path)
        self.notify(self.tr("PDF saved: %1").replace("%1", path.name), "success")
        return path

    # ------------------------------------------------------------------ BOM, interference, export
    _export_job: Optional[JobRunner] = None

    def show_bom(self) -> None:
        """The full bill of materials table (a window that follows the current tab)."""
        if self.bom_dialog is None:
            self.bom_dialog = BomDialog(self)
            self.bom_dialog.set_units(
                self.settings.get("units/length"), int(self.settings.get("units/decimals"))
            )
            self.bom_dialog.selectRefs.connect(self._select_from_bom)
            self.bom_dialog.finished.connect(lambda *_: self.bom_panel.invalidate())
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
        from oko3d.core.io.base import ModelExportError
        from oko3d.core.io.export import ExportSource
        from oko3d.ui.dialogs.export import ExportDialog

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
        from oko3d.core.io.export import export_job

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
            lambda _r: self.notify(self.tr("Exported to %1").replace("%1", target.name), "success")
        )
        runner.failed.connect(lambda message, details: self._export_failed(target, message, details))
        runner.cancelled.connect(lambda: self.notify(self.tr("Export cancelled.")))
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
        from oko3d.ui.dialogs.export import BatchDialog

        dialog = BatchDialog(self.settings, self.settings.import_options(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()

    # ------------------------------------------------------------------ full screen and palette
    def toggle_fullscreen(self) -> None:
        """F11: hide top bar, rail, panels and inspector, and fill the screen with the model."""
        full = not self._fullscreen
        self._fullscreen = full
        self.act_fullscreen.setChecked(full)
        for widget in (self.top_bar, self.rail, self.statusBar()):
            widget.setVisible(not full)
        if full:
            self._was_maximized = self.isMaximized()
            self._panel_before_fullscreen = self.current_panel()
            self.workspace.animate = False
            self.close_panel()
            self.workspace.set_inspector_visible(False)
            self.workspace.animate = True
            self.showFullScreen()
        else:
            self.showNormal() if not self._was_maximized else self.showMaximized()
            if self._panel_before_fullscreen:
                self.open_panel(self._panel_before_fullscreen, start_tool=False)
            self._update_inspector()

    _fullscreen = False
    _panel_before_fullscreen: Optional[str] = None
    _was_maximized = False

    def show_command_palette(self) -> None:
        """Ctrl+K: search all commands, panels, settings and recent files."""
        from oko3d.ui.shell.palette import CommandPalette

        palette = CommandPalette(self)
        palette.open_at(self)

    # ------------------------------------------------------------------ settings and theme
    def show_settings(self) -> None:
        """Edit > Settings."""
        from oko3d.ui.dialogs.settings import SettingsDialog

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
        if hasattr(self, "rail"):
            self.rail.refresh_icons()
            self.top_bar.refresh_icons()
            self.panel_host.refresh_icons()
            self.viewport_area.toolbar.refresh_icons()
            self.properties.refresh()
            self.welcome.refresh_icons()
            for page in self.panel_host.pages.values():
                refresh = getattr(page.widget, "refresh_icons", None)
                if refresh is not None and page.widget is not self.tree_panel:
                    refresh()
        set_native_title_bar(self, self.dark)
        for tab in self._all_tabs():
            tab.viewer.set_dark_background(self.dark)

    def set_theme(self, theme: str) -> None:
        """Switch to "dark", "light" or "system" (saved in the settings)."""
        self.settings.set("ui/theme", theme)
        self.apply_theme()

    def _on_system_scheme_changed(self, *args) -> None:
        if self.settings.get("ui/theme") == "system":
            self.apply_theme()

    def _all_tabs(self) -> list[DocumentTab]:
        return [w for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), DocumentTab)]

    # ------------------------------------------------------------------ help
    def show_shortcuts(self) -> None:
        """Help > Keyboard shortcuts."""
        from oko3d.ui.dialogs.shortcuts import ShortcutsDialog

        ShortcutsDialog(self.actions(), self).exec()

    def show_about(self) -> None:
        """Help > About."""
        from oko3d.ui.dialogs.about import AboutDialog

        AboutDialog(self).exec()

    def open_log_folder(self) -> None:
        """Help > Open log folder."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir())))
