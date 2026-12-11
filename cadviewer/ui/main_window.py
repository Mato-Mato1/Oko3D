"""The main window: menus, toolbar, document tabs, status bar and file opening."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QByteArray, Qt, QUrl, Slot
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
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
from cadviewer.ui.document_tab import DocumentTab
from cadviewer.ui.icons import app_icon, app_pixmap, tool_icon
from cadviewer.ui.loading import LoadController, LoadProgressWidget, LoadRequest
from cadviewer.ui.viewer import DISPLAY_MODES, STANDARD_VIEWS
from cadviewer.utils.paths import log_dir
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

        self._create_actions()
        self._create_menus()
        self._create_toolbar()
        self._create_statusbar()
        self._update_actions()
        self._restore_window_state()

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
        tr = self.tr
        self.act_open = self._action(
            tr("&Open…"),
            self.open_dialog,
            QKeySequence.StandardKey.Open,
            "folder-open",
            tr("Open one or more model files in new tabs"),
        )
        self.act_add = self._action(
            tr("&Add to Current Tab…"),
            self.add_dialog,
            "Ctrl+Shift+O",
            "file-plus",
            tr("Load another model into the current tab (for comparison and interference)"),
        )
        self.act_close_tab = self._action(
            tr("&Close Tab"),
            lambda: self.close_tab(self.tabs.currentIndex()),
            QKeySequence.StandardKey.Close,
            "",
            tr("Close the current tab"),
        )
        self.act_exit = self._action(tr("E&xit"), self.close, QKeySequence.StandardKey.Quit, "", tr("Quit"))

        self.act_fit = self._action(
            tr("&Fit All"), self.fit_all, "F", "maximize", tr("Zoom to show the whole model")
        )
        self.view_actions: dict[str, QAction] = {}
        view_names = {
            "front": (tr("&Front"), "Ctrl+1"),
            "back": (tr("&Back"), "Ctrl+2"),
            "left": (tr("&Left"), "Ctrl+3"),
            "right": (tr("&Right"), "Ctrl+4"),
            "top": (tr("&Top"), "Ctrl+5"),
            "bottom": (tr("B&ottom"), "Ctrl+6"),
            "isometric": (tr("&Isometric"), "Ctrl+0"),
        }
        for key in STANDARD_VIEWS:
            text, shortcut = view_names[key]
            self.view_actions[key] = self._action(
                text,
                lambda checked=False, k=key: self.set_standard_view(k),
                shortcut,
                "cube" if key == "isometric" else "",
                tr("Look at the model from the %1 side").replace("%1", key)
                if key != "isometric"
                else tr("Isometric view"),
            )
        self.act_perspective = self._action(
            tr("&Perspective"),
            self.toggle_perspective,
            "P",
            "perspective",
            tr("Switch between perspective and orthographic projection"),
            checkable=True,
        )
        self.act_perspective.setChecked(self.settings.get("view/default_projection") == "perspective")

        self.display_group = QActionGroup(self)
        mode_names = {
            "shaded": (tr("&Shaded"), "box", "Alt+1"),
            "shaded_edges": (tr("Shaded with &Edges"), "cube-3d-sphere", "Alt+2"),
            "wireframe": (tr("&Wireframe"), "border-outer", "Alt+3"),
            "transparent": (tr("&Transparent"), "eye", "Alt+4"),
        }
        self.display_actions: dict[str, QAction] = {}
        for mode in DISPLAY_MODES:
            text, icon, shortcut = mode_names[mode]
            act = self._action(
                text,
                lambda checked=False, m=mode: self.set_display_mode(m),
                shortcut,
                icon,
                tr("Display mode: %1").replace("%1", text.replace("&", "")),
                checkable=True,
            )
            self.display_group.addAction(act)
            self.display_actions[mode] = act
        current_mode = self.settings.get("view/display_mode")
        self.display_actions.get(current_mode, self.display_actions["shaded_edges"]).setChecked(True)

        self.act_shortcuts = self._action(
            tr("&Keyboard Shortcuts"),
            self.show_shortcuts,
            None,
            "keyboard",
            tr("List all keyboard shortcuts"),
        )
        self.act_log = self._action(
            tr("Open &Log Folder"),
            self.open_log_folder,
            None,
            "",
            tr("Show the folder with the program's log files"),
        )
        self.act_about = self._action(
            tr("&About %1").replace("%1", APP_NAME),
            self.show_about,
            None,
            "info-circle",
            tr("Version and licence information"),
        )

    def _create_menus(self) -> None:
        tr = self.tr
        bar = self.menuBar()
        file_menu = bar.addMenu(tr("&File"))
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_add)
        self.recent_menu = file_menu.addMenu(tr("&Recent Files"))
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        file_menu.addSeparator()
        file_menu.addAction(self.act_close_tab)
        file_menu.addSeparator()
        file_menu.addAction(self.act_exit)

        view_menu = bar.addMenu(tr("&View"))
        view_menu.addAction(self.act_fit)
        views = view_menu.addMenu(tr("Standard &Views"))
        for act in self.view_actions.values():
            views.addAction(act)
        view_menu.addAction(self.act_perspective)
        view_menu.addSeparator()
        for act in self.display_actions.values():
            view_menu.addAction(act)

        help_menu = bar.addMenu(tr("&Help"))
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
        self.toolbar = tb

    def _create_statusbar(self) -> None:
        sb = self.statusBar()
        self.tool_label = QLabel(self.tr("Navigate"))
        self.tool_label.setToolTip(self.tr("Active tool"))
        self.coord_label = QLabel("")
        self.coord_label.setMinimumWidth(260)
        self.coord_label.setToolTip(self.tr("Model coordinates under the cursor (mm)"))
        sb.addPermanentWidget(self.coord_label)
        sb.addPermanentWidget(self.tool_label)
        self.show_hint()

    def show_hint(self) -> None:
        """Show the navigation hint for the current mouse preset."""
        from cadviewer.ui.viewer import MOUSE_PRESETS

        preset = self.settings.get("view/mouse_preset")
        text = MOUSE_PRESETS.get(preset, MOUSE_PRESETS["left_rotate"])[0]
        self.statusBar().showMessage(text + self.tr(" · Double-click: set rotation centre"))

    # ------------------------------------------------------------------ window state
    def _restore_window_state(self) -> None:
        geometry = self.settings.get("window/geometry")
        if isinstance(geometry, (QByteArray, bytes)) and geometry:
            self.restoreGeometry(geometry)
        state = self.settings.get("window/state")
        if isinstance(state, (QByteArray, bytes)) and state:
            self.restoreState(state)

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
        tab = DocumentTab()
        tab.viewer.set_mouse_preset(self.settings.get("view/mouse_preset"))
        tab.viewer.set_projection("perspective" if self.act_perspective.isChecked() else "orthographic")
        mode = next((m for m, a in self.display_actions.items() if a.isChecked()), "shaded_edges")
        tab.viewer.set_display_mode(mode)
        tab.viewer.cursorPosition.connect(self._on_cursor_position)
        tab.viewer.filesDropped.connect(self._on_files_dropped)
        tab.documentsChanged.connect(lambda t=tab: self._refresh_tab_title(t))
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
            widget.shutdown()
        self.tabs.removeTab(index)
        widget.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentWidget(self.welcome)
        self._update_actions()

    def _on_tab_changed(self, index: int) -> None:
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
        ]:
            act.setEnabled(has_tab)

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
        paths, _ = QFileDialog.getOpenFileNames(self, title, start, ";;".join(open_file_filters()))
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
        self.settings.add_recent_file(request.path)
        if document.warnings:
            self.statusBar().showMessage(" ".join(document.warnings), 10000)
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
        box.setText(message)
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
            x, y, z = pos
            self.coord_label.setText(f"X {x:.3f}  Y {y:.3f}  Z {z:.3f} mm")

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
