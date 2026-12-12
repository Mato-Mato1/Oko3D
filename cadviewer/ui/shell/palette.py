"""Command palette (Ctrl+K): search every command, panel, setting and recent file."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadviewer.ui.icons import tool_icon
from cadviewer.ui.theme import METRICS, icon


@dataclass
class PaletteEntry:
    """One result of the palette."""

    text: str
    category: str
    run: Callable[[], None]
    shortcut: str = ""
    role: str = ""
    keywords: str = ""


def score(query: str, entry: PaletteEntry) -> int:
    """Match quality (0 = no match). Word starts and the beginning of the text rank higher."""
    if not query:
        return 1
    text = entry.text.lower()
    haystack = f"{text} {entry.category.lower()} {entry.keywords.lower()}"
    words = query.lower().split()
    total = 0
    for word in words:
        if text.startswith(word):
            total += 100
        elif f" {word}" in f" {text}":
            total += 60
        elif word in text:
            total += 30
        elif word in haystack:
            total += 10
        else:
            # all letters in order within the name (e.g. "expstl" finds "Export … STL")
            pos = 0
            for ch in word:
                pos = text.find(ch, pos) + 1
                if pos == 0:
                    return 0
            total += 2
    return total


class EntryRow(QWidget):
    """List row: icon, text, category and the keyboard shortcut on the right."""

    def __init__(self, entry: PaletteEntry, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)
        pic = QLabel()
        if entry.role:
            size = QSize(METRICS.icon_size_small, METRICS.icon_size_small)
            pic.setPixmap(tool_icon(entry.role).pixmap(size))
        pic.setFixedWidth(METRICS.icon_size_small)
        layout.addWidget(pic)
        text = QLabel(entry.text)
        layout.addWidget(text, 1)
        category = QLabel(entry.category)
        category.setProperty("role", "caption")
        layout.addWidget(category)
        if entry.shortcut:
            key = QLabel(entry.shortcut)
            key.setProperty("role", "caption")
            key.setMinimumWidth(56)
            key.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(key)


class CommandPalette(QDialog):
    """Floating search box with a result list. Enter runs, Esc closes."""

    MAX_RESULTS = 60

    def __init__(self, window) -> None:
        super().__init__(window, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.window_ = window
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("CommandPalette")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setProperty("floating", True)
        outer.addWidget(frame)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.tr("Type a command, panel, setting or file name…"))
        self.search.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.itemActivated.connect(self._run_item)
        self.list.itemClicked.connect(self._run_item)
        layout.addWidget(self.list, 1)
        self.empty = QLabel(self.tr("No matching command."))
        self.empty.setProperty("role", "hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        layout.addWidget(self.empty)
        self.entries = self._collect()
        self._filter("")

    # ------------------------------------------------------------------ entries
    def _collect(self) -> list[PaletteEntry]:
        w = self.window_
        entries: list[PaletteEntry] = []
        seen: set[str] = set()
        category_of: dict[int, str] = {}
        for menu in getattr(w, "menus", []):
            title = menu.title().replace("&", "")
            for act in menu.actions():
                category_of.setdefault(id(act), title)
                if act.menu() is not None:
                    for sub in act.menu().actions():
                        category_of.setdefault(id(sub), title)
        host = getattr(w, "panel_host", None)
        for page in host.pages.values() if host is not None else []:
            if page.menu is not None:
                for act in page.menu.actions():
                    category_of.setdefault(id(act), page.title)
                    if act.menu() is not None:
                        for sub in act.menu().actions():
                            category_of.setdefault(id(sub), page.title)
        # menu actions plus the window's own shortcuts (not temporary context-menu actions)
        candidates = [a for a in w.findChildren(QAction) if id(a) in category_of] + list(w.actions())
        for act in candidates:
            text = act.text().replace("&", "").rstrip("…").strip()
            if not text or act.isSeparator() or act.menu() is not None or act is w.act_palette:
                continue
            category = category_of.get(id(act), self.tr("Command"))
            key = f"{text.lower()}|{category}"
            if key in seen or not act.isVisible():
                continue
            seen.add(key)
            shortcut = act.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            entries.append(
                PaletteEntry(
                    text=text,
                    category=category,
                    run=lambda a=act: a.trigger() if a.isEnabled() else None,
                    shortcut=shortcut,
                    role=act.property("icon_name") or "",
                    keywords=act.statusTip(),
                )
            )
        settings_cat = self.tr("Setting")
        themes = {
            "dark": (self.tr("Theme: Dark"), "theme-dark"),
            "light": (self.tr("Theme: Light"), "theme-light"),
            "system": (self.tr("Theme: Follow the system"), "theme-system"),
        }
        for key, (text, role) in themes.items():
            entries.append(PaletteEntry(text, settings_cat, lambda k=key: w.set_theme(k), role=role))
        for unit in ("mm", "cm", "m", "in"):
            entries.append(
                PaletteEntry(
                    self.tr("Units: %1").replace("%1", unit),
                    settings_cat,
                    lambda u=unit: w.set_units(u, int(w.settings.get("units/decimals"))),
                    role="measure",
                    keywords="unit length",
                )
            )
        recent_cat = self.tr("Recent file")
        for path in w.settings.recent_files():
            entries.append(
                PaletteEntry(
                    Path(path).name,
                    recent_cat,
                    lambda p=path: w.open_files([p]),
                    role="recent",
                    keywords=path,
                )
            )
        return entries

    # ------------------------------------------------------------------ behaviour
    def _filter(self, text: str) -> None:
        query = text.strip()
        ranked = [(score(query, e), i, e) for i, e in enumerate(self.entries)]
        ranked = [r for r in ranked if r[0] > 0]
        if query:
            ranked.sort(key=lambda r: (-r[0], r[1]))
        self.list.clear()
        for _, _, entry in ranked[: self.MAX_RESULTS]:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 34))
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.list.addItem(item)
            self.list.setItemWidget(item, EntryRow(entry))
        self.list.setVisible(bool(ranked))
        self.empty.setVisible(not ranked)
        if ranked:
            self.list.setCurrentRow(0)

    def _run_item(self, item: QListWidgetItem) -> None:
        entry: PaletteEntry = item.data(Qt.ItemDataRole.UserRole)
        self.close()
        entry.run()

    def run_current(self) -> None:
        """Run the highlighted entry (Enter)."""
        item = self.list.currentItem()
        if item is not None:
            self._run_item(item)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.search and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                row = self.list.currentRow()
                step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}[
                    key
                ]
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, row + step)))
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run_current()
                return True
            if key == Qt.Key.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, event)

    def open_at(self, window: QWidget) -> None:
        """Show centred near the top of ``window``."""
        width = min(640, max(420, window.width() // 2))
        height = min(440, max(260, window.height() // 2))
        self.resize(width, height)
        top_left = window.mapToGlobal(QPoint((window.width() - width) // 2, 56))
        self.move(top_left)
        self.show()
        self.search.setFocus()
