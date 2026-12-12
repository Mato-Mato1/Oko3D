"""The Annotate panel: annotation tools and the annotations as cards."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import QColorDialog, QInputDialog, QLabel, QMenu, QMessageBox, QWidget

from cadviewer.ui.annotations import Annotation, AnnotationSet
from cadviewer.ui.shell.widgets import (
    CardData,
    CardList,
    EmptyState,
    SegmentedTools,
    panel_layout,
    section_label,
)


class AnnotationsPanel(QWidget):
    """Panel contents: annotation tools and the list of annotations.

    Signals:
        menuAvailable: whether the "…" menu has anything to offer.
    """

    menuAvailable = Signal(bool)

    def __init__(self, tool_actions: dict[str, QAction], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.aset: Optional[AnnotationSet] = None
        self.tool_actions = tool_actions
        layout = panel_layout(self)
        self.tools = SegmentedTools(list(tool_actions.values()))
        layout.addWidget(self.tools)
        self.tool_hint = QLabel()
        self.tool_hint.setProperty("role", "secondary")
        self.tool_hint.setWordWrap(True)
        layout.addWidget(self.tool_hint)
        self.list_label = section_label(self.tr("Annotations"))
        layout.addWidget(self.list_label)
        empty = EmptyState(
            "annotate",
            self.tr("No annotations yet"),
            self.tr("Pick Note, Arrow, Circle or Highlight above, then click the model."),
        )
        self.cards = CardList(empty, rename_inline=False, edit_tooltip=self.tr("Edit text"))
        self.cards.editRequested.connect(self.edit_text)
        self.cards.visibilityToggled.connect(lambda uid, v: self.aset and self.aset.set_visible(uid, v))
        self.cards.deleteRequested.connect(self._delete)
        self.cards.contextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.cards, 1)

        self.menu = QMenu(self)
        self.act_show_all = self.menu.addAction(self.tr("Show All"))
        self.act_show_all.triggered.connect(lambda: self._set_all_visible(True))
        self.act_hide_all = self.menu.addAction(self.tr("Hide All"))
        self.act_hide_all.triggered.connect(lambda: self._set_all_visible(False))
        self.menu.addSeparator()
        self.menu.addAction(self.tr("Delete All…"), self.clear_all)
        for act in tool_actions.values():
            act.toggled.connect(lambda checked=False: self._update_tool_state())
        self.set_annotations(None)
        self._update_tool_state()

    def kind_names(self) -> dict[str, str]:
        """Translated names of the annotation kinds."""
        return {
            "note": self.tr("Note"),
            "arrow": self.tr("Arrow"),
            "circle": self.tr("Circle"),
            "highlight": self.tr("Highlight"),
        }

    def tool_hints(self) -> dict[str, str]:
        """What to do with each tool."""
        return {
            "note": self.tr("Click the point the note refers to, then type the text."),
            "arrow": self.tr("Click where the arrow points to, then where it starts."),
            "circle": self.tr("Click the centre, then a point on the circle."),
            "highlight": self.tr("Click the centre of the area, then its edge."),
        }

    def set_annotations(self, aset: Optional[AnnotationSet]) -> None:
        """Show the annotations of the current tab."""
        if self.aset is not None:
            try:
                self.aset.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
        self.aset = aset
        if aset is not None:
            aset.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Show the current list (cards are updated in place)."""
        items = self.aset.items if self.aset is not None else []
        names = self.kind_names()
        cards = []
        for a in items:
            color = QColor.fromRgbF(*a.color).name()
            text = a.text.replace("\n", " ").strip()
            cards.append(CardData(a.uid, names.get(a.kind, a.kind), "", text, a.visible, color, a.text))
        self.cards.set_items(cards)
        self.list_label.setVisible(bool(items))
        self.menuAvailable.emit(bool(items))

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.cards.refresh_icons()

    def _update_tool_state(self) -> None:
        active = next((k for k, a in self.tool_actions.items() if a.isChecked()), None)
        self.tool_hint.setText(self.tool_hints().get(active, self.tr("Choose an annotation tool.")))

    def _items(self, uids: list) -> list[Annotation]:
        if self.aset is None:
            return []
        return [a for a in (self.aset.get(u) for u in uids) if a is not None]

    def _set_all_visible(self, visible: bool) -> None:
        if self.aset is not None:
            for a in list(self.aset.items):
                self.aset.set_visible(a.uid, visible)

    def _delete(self, uids: list) -> None:
        for a in self._items(uids):
            self.aset.remove(a.uid)

    def edit_text(self, uid: str) -> None:
        """Edit the text of an annotation (several lines possible)."""
        items = self._items([uid])
        if not items:
            return
        a = items[0]
        value, ok = QInputDialog.getMultiLineText(self, self.tr("Edit Text"), self.tr("Text:"), a.text)
        if ok:
            a.text = value.strip()
            self.aset.update(a)

    def change_color(self, uids: list) -> None:
        """Choose a colour for annotations."""
        items = self._items(uids)
        if not items:
            return
        color = QColorDialog.getColor(QColor.fromRgbF(*items[0].color), self, self.tr("Annotation Colour"))
        if color.isValid():
            for a in items:
                a.color = (color.redF(), color.greenF(), color.blueF())
                self.aset.update(a)

    def clear_all(self) -> None:
        """Delete all annotations of the tab (asks first)."""
        if self.aset is None or not self.aset.items:
            return
        answer = QMessageBox.question(
            self, self.tr("Delete All"), self.tr("Delete all annotations of this tab?")
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.aset.clear()

    def _context_menu(self, uids: list, pos) -> None:
        if self.aset is None:
            return
        menu = QMenu(self)
        if len(uids) == 1:
            menu.addAction(self.tr("Edit Text…"), lambda: self.edit_text(uids[0]))
        menu.addAction(self.tr("Colour…"), lambda: self.change_color(uids))
        menu.addAction(self.tr("Show"), lambda: [self.aset.set_visible(u, True) for u in uids])
        menu.addAction(self.tr("Hide"), lambda: [self.aset.set_visible(u, False) for u in uids])
        menu.addSeparator()
        menu.addAction(self.tr("Delete"), lambda: self._delete(uids))
        menu.exec(pos)
