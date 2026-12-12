"""Small building blocks shared by every tool panel.

Every panel follows the same pattern: a segmented row of tool icons, the options of the
active tool, then results as cards or a friendly empty state. These widgets implement
that pattern once so all panels look and behave the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from PySide6.QtCore import QCoreApplication, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cadviewer.ui.theme import METRICS, icon, qcolor


def shortcut_tooltip(text: str, shortcut: str = "") -> str:
    """Tooltip text "Name  (Shortcut)" with the mnemonic ampersand removed."""
    name = text.replace("&&", "\0").replace("&", "").replace("\0", "&").rstrip("…").strip()
    return f"{name}  ({shortcut})" if shortcut else name


def action_tooltip(action: QAction) -> str:
    """Tooltip for a toolbar or rail button: name, shortcut, then the longer explanation."""
    seq = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
    head = shortcut_tooltip(action.text(), seq)
    tip = action.statusTip()
    return f"<b>{head}</b><br>{tip}" if tip and tip != head else head


def icon_button(role: str, tooltip: str, parent: Optional[QWidget] = None, small: bool = True) -> QToolButton:
    """A flat icon-only button."""
    button = QToolButton(parent)
    button.setProperty("icon_role", role)
    button.setIcon(icon(role))
    size = METRICS.icon_size_small if small else METRICS.icon_size
    button.setIconSize(QSize(size, size))
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    if small:
        button.setProperty("kind", "icon-small")
    return button


def refresh_icon_buttons(root: QWidget) -> None:
    """Re-create the icons of every button made by :func:`icon_button` (after a theme change)."""
    for button in root.findChildren(QToolButton):
        role = button.property("icon_role")
        if role:
            button.setIcon(icon(role))


class SegmentedTools(QFrame):
    """A row of icon toggle buttons, one per tool (actions are shared with menus and shortcuts)."""

    def __init__(self, actions: Sequence[QAction], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SegmentBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        self.buttons: list[QToolButton] = []
        for action in actions:
            button = QToolButton()
            button.setDefaultAction(action)
            button.setProperty("kind", "segment")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(METRICS.icon_size, METRICS.icon_size))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setToolTip(action_tooltip(action))
            action.changed.connect(lambda b=button, a=action: b.setToolTip(action_tooltip(a)))
            layout.addWidget(button)
            self.buttons.append(button)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


class EmptyState(QWidget):
    """A friendly placeholder: icon, short title and a hint what to do."""

    def __init__(self, role: str, title: str, hint: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.role = role
        layout = QVBoxLayout(self)
        layout.setContentsMargins(METRICS.space_l, METRICS.space_xl, METRICS.space_l, METRICS.space_l)
        layout.setSpacing(METRICS.space_s)
        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.icon_label)
        self.title = QLabel(title)
        self.title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.title.setWordWrap(True)
        self.title.setProperty("role", "emphasis")
        layout.addWidget(self.title)
        self.hint = QLabel(hint)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.hint.setWordWrap(True)
        self.hint.setProperty("role", "secondary")
        self.hint.setVisible(bool(hint))
        layout.addWidget(self.hint)
        layout.addStretch(1)
        self.refresh_icons()

    def set_text(self, title: str, hint: str = "") -> None:
        """Change the texts."""
        self.title.setText(title)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))

    def refresh_icons(self) -> None:
        """Re-create the icon (after a theme change)."""
        self.icon_label.setPixmap(icon(self.role, qcolor("text_disabled").name()).pixmap(40, 40))


@dataclass
class CardData:
    """What one result card shows.

    Attributes:
        uid: Identifier of the item.
        title: Small name above the value (editable when the list allows renaming).
        value: The main value in large text (may be empty).
        details: Small grey text below the value.
        visible: Shown in the 3D view (an eye button toggles it).
        color: Optional colour dot (#rrggbb).
        tooltip: Longer text shown on hover.
    """

    uid: str
    title: str
    value: str = ""
    details: str = ""
    visible: bool = True
    color: str = ""
    tooltip: str = ""


class _Dot(QWidget):
    """A small filled circle in the item's colour."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.color = ""
        self.setFixedSize(10, 10)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setVisible(bool(color))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        if not self.color:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.color))
        p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))


class ResultCard(QFrame):
    """One result: title, large value, details; hover shows the edit and delete icons."""

    def __init__(self, owner: "CardList", data: CardData) -> None:
        super().__init__()
        self.owner = owner
        self.uid = data.uid
        self.data = data
        self.selected = False
        self.setProperty("card", "true")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(METRICS.space_m, METRICS.space_s, METRICS.space_s, METRICS.space_s)
        outer.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(METRICS.space_s)
        self.dot = _Dot()
        top.addWidget(self.dot)
        self.title = QLabel()
        self.title.setProperty("role", "secondary")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.title, 1)
        self.editor: Optional[QLineEdit] = None
        self.eye = icon_button("show", QCoreApplication.translate("CardList", "Hide in the 3D view"))
        self.eye.clicked.connect(lambda: owner.visibilityToggled.emit(self.uid, not self.data.visible))
        self.edit = icon_button("edit", owner.edit_tooltip)
        self.edit.clicked.connect(lambda: owner.request_edit(self.uid))
        self.delete = icon_button("delete", QCoreApplication.translate("CardList", "Delete  (Del)"))
        self.delete.clicked.connect(lambda: owner.deleteRequested.emit([self.uid]))
        for b in (self.eye, self.edit, self.delete):
            top.addWidget(b)
        self.edit.setVisible(owner.editable)
        self.eye.setVisible(owner.has_visibility)
        outer.addLayout(top)
        self.value = QLabel()
        self.value.setProperty("role", "value")
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        outer.addWidget(self.value)
        self.details = QLabel()
        self.details.setProperty("role", "caption")
        self.details.setWordWrap(True)
        self.details.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer.addWidget(self.details)
        self.set_data(data)
        self._set_hover(False)

    def set_data(self, data: CardData) -> None:
        """Show new values (only what changed)."""
        self.data = data
        if self.title.text() != data.title:
            self.title.setText(data.title)
        self.value.setText(data.value)
        self.value.setVisible(bool(data.value))
        self.details.setText(data.details)
        self.details.setVisible(bool(data.details))
        self.dot.set_color(data.color)
        self.setToolTip(data.tooltip)
        self.eye.setProperty("icon_role", "show" if data.visible else "hide")
        self.eye.setIcon(icon("show" if data.visible else "hide"))
        self.eye.setToolTip(
            QCoreApplication.translate("CardList", "Hide in the 3D view")
            if data.visible
            else QCoreApplication.translate("CardList", "Show")
        )
        dim = "true" if not data.visible else "false"
        for label in (self.title, self.value, self.details):
            if label.property("dim") != dim:
                label.setProperty("dim", dim)
                label.style().unpolish(label)
                label.style().polish(label)
        self._set_hover(self.underMouse())

    def set_selected(self, selected: bool) -> None:
        """Mark the card as selected."""
        if self.selected == selected:
            return
        self.selected = selected
        self.setProperty("card", "selected" if selected else "true")
        self.style().unpolish(self)
        self.style().polish(self)

    def _set_hover(self, hover: bool) -> None:
        # the eye stays visible on hidden items so they can be shown again at a glance
        self.eye.setVisible(self.owner.has_visibility and (hover or not self.data.visible))
        self.edit.setVisible(self.owner.editable and hover)
        self.delete.setVisible(self.owner.deletable and hover)

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt name
        self._set_hover(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt name
        self._set_hover(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton:
            additive = bool(
                event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            )
            self.owner.click_card(self.uid, additive)
        elif event.button() == Qt.MouseButton.RightButton and not self.selected:
            self.owner.click_card(self.uid, False)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton:
            self.owner.request_edit(self.uid)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt name
        self.owner.contextMenuRequested.emit(self.owner.selected_uids() or [self.uid], event.globalPos())

    # ------------------------------------------------------------------ renaming
    def start_rename(self) -> None:
        """Edit the title in place (Enter saves, Esc cancels)."""
        if self.editor is not None:
            return
        self.editor = QLineEdit(self.data.title)
        self.editor.selectAll()
        layout = self.layout().itemAt(0).layout()
        layout.replaceWidget(self.title, self.editor)
        self.title.hide()
        self.editor.setFocus()
        self.editor.installEventFilter(self)
        self.editor.editingFinished.connect(self._finish_rename)

    def _finish_rename(self, save: bool = True) -> None:
        editor = self.editor
        if editor is None:
            return
        self.editor = None
        text = editor.text().strip()
        layout = self.layout().itemAt(0).layout()
        layout.replaceWidget(editor, self.title)
        self.title.show()
        editor.hide()
        editor.deleteLater()  # never delete the widget that is still sending the signal
        if save and text and text != self.data.title:
            # report after Qt has finished with the editor
            QTimer.singleShot(0, lambda: self.owner.renamed.emit(self.uid, text))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.editor and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._finish_rename(save=False)
            return True
        return super().eventFilter(obj, event)


class CardList(QStackedWidget):
    """A list of result cards with selection, or an empty state when there are none.

    Rows are updated in place; cards are only created or removed when items were added
    or deleted, and removed cards are deleted later, so a click on a card's own button
    can never delete the widget that is handling it.

    Signals:
        renamed(uid, text): a title was edited in place.
        visibilityToggled(uid, visible): the eye button was clicked.
        deleteRequested(uids): delete icon, Del key or menu.
        editRequested(uid): double-click or edit icon when the owner edits in a dialog.
        contextMenuRequested(uids, global_pos): right-click on a card.
        selectionChanged(): the selected cards changed.
        clicked(uid): a card was clicked without Ctrl/Shift.
    """

    renamed = Signal(str, str)
    visibilityToggled = Signal(str, bool)
    deleteRequested = Signal(list)
    editRequested = Signal(str)
    contextMenuRequested = Signal(list, object)
    selectionChanged = Signal()
    clicked = Signal(str)

    def __init__(
        self,
        empty: EmptyState,
        editable: bool = True,
        rename_inline: bool = True,
        has_visibility: bool = True,
        edit_tooltip: str = "",
        deletable: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.editable = editable
        self.rename_inline = rename_inline
        self.has_visibility = has_visibility
        self.deletable = deletable
        self.edit_tooltip = edit_tooltip or self.tr("Rename")
        self.empty = empty
        self.addWidget(empty)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("CardHolder")
        self._layout = QVBoxLayout(holder)
        self._layout.setContentsMargins(0, 0, 0, METRICS.space_m)
        self._layout.setSpacing(METRICS.space_s)
        self._layout.addStretch(1)
        self.scroll.setWidget(holder)
        self.addWidget(self.scroll)
        self.cards: list[ResultCard] = []
        self._anchor: Optional[str] = None
        self.delete_action = QAction(self.tr("Delete"), self)
        self.delete_action.setShortcut(QKeySequence.StandardKey.Delete)
        self.delete_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.delete_action.triggered.connect(self._delete_selected)
        self.addAction(self.delete_action)
        self.setCurrentWidget(empty)

    # ------------------------------------------------------------------ content
    def set_items(self, items: Iterable[CardData]) -> None:
        """Show these items (updates existing cards in place)."""
        items = list(items)
        current = {c.uid: c for c in self.cards}
        if [c.uid for c in self.cards] != [d.uid for d in items]:
            keep: list[ResultCard] = []
            for d in items:
                card = current.pop(d.uid, None)
                if card is None:
                    card = ResultCard(self, d)
                keep.append(card)
            for card in current.values():
                self._layout.removeWidget(card)
                card.hide()
                card.deleteLater()
            for card in keep:
                self._layout.removeWidget(card)
            for i, card in enumerate(keep):
                self._layout.insertWidget(i, card)
                card.show()
            self.cards = keep
        for card, d in zip(self.cards, items):
            card.set_data(d)
        self.setCurrentWidget(self.scroll if self.cards else self.empty)

    def card(self, uid: str) -> Optional[ResultCard]:
        """The card of an item."""
        return next((c for c in self.cards if c.uid == uid), None)

    def card_count(self) -> int:
        """Number of cards."""
        return len(self.cards)

    # ------------------------------------------------------------------ selection
    def selected_uids(self) -> list[str]:
        """Ids of the selected cards, in list order."""
        return [c.uid for c in self.cards if c.selected]

    def select(self, uids: Iterable[str]) -> None:
        """Select exactly these cards."""
        wanted = set(uids)
        changed = False
        for c in self.cards:
            if c.selected != (c.uid in wanted):
                c.set_selected(c.uid in wanted)
                changed = True
        if changed:
            self.selectionChanged.emit()

    def click_card(self, uid: str, additive: bool) -> None:
        """Handle a click: plain click selects one card, Ctrl/Shift+click toggles it."""
        if additive:
            card = self.card(uid)
            if card is not None:
                card.set_selected(not card.selected)
                self.selectionChanged.emit()
        else:
            self.select([uid])
            self.clicked.emit(uid)
        self._anchor = uid
        self.setFocus()

    def request_edit(self, uid: str) -> None:
        """Rename in place, or ask the owner to edit (e.g. a multi-line text dialog)."""
        if not self.editable:
            return
        card = self.card(uid)
        if card is None:
            return
        if self.rename_inline:
            card.start_rename()
        else:
            self.editRequested.emit(uid)

    def _delete_selected(self) -> None:
        uids = self.selected_uids()
        if uids and self.deletable:
            self.deleteRequested.emit(uids)

    def refresh_icons(self) -> None:
        """Re-create icons (after a theme change)."""
        self.empty.refresh_icons()
        refresh_icon_buttons(self)


class UnitChip(QToolButton):
    """Small "mm ▾" chip in a panel header; opens a menu with units and decimal places.

    Signals:
        changed(unit, decimals)
    """

    changed = Signal(str, int)

    def __init__(self, units: Sequence[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setProperty("kind", "chip")
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setToolTip(self.tr("Unit and decimal places for this tab's results"))
        self.unit = units[0]
        self.decimals = 3
        menu = QMenu(self)
        self._unit_actions: dict[str, QAction] = {}
        for u in units:
            act = menu.addAction(u)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, x=u: self._choose(x, self.decimals))
            self._unit_actions[u] = act
        menu.addSeparator()
        self.decimals_menu = menu.addMenu(self.tr("Decimal places"))
        self._dec_actions: dict[int, QAction] = {}
        for d in range(7):
            act = self.decimals_menu.addAction(str(d))
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, x=d: self._choose(self.unit, x))
            self._dec_actions[d] = act
        self.setMenu(menu)
        self.set_value(self.unit, self.decimals)

    def set_value(self, unit: str, decimals: int) -> None:
        """Show a unit and number of decimals (without emitting ``changed``)."""
        self.unit, self.decimals = unit, int(decimals)
        self.setText(f"{unit}  ▾")
        for u, a in self._unit_actions.items():
            a.setChecked(u == unit)
        for d, a in self._dec_actions.items():
            a.setChecked(d == self.decimals)

    def _choose(self, unit: str, decimals: int) -> None:
        self.set_value(unit, decimals)
        self.changed.emit(unit, decimals)


class OptionRow(QWidget):
    """A label on the left and a control on the right, used for tool options."""

    def __init__(self, label: str, control: QWidget, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(METRICS.space_s)
        self.label = QLabel(label)
        self.label.setProperty("role", "secondary")
        layout.addWidget(self.label)
        layout.addWidget(control, 1)
        self.control = control


def section_label(text: str) -> QLabel:
    """Small upper-case caption above a group of controls or results."""
    label = QLabel(text.upper())
    label.setProperty("role", "section")
    return label


def panel_layout(widget: QWidget) -> QVBoxLayout:
    """The standard layout of a panel body (16 px padding at the sides)."""
    layout = QVBoxLayout(widget)
    m = METRICS.panel_padding
    layout.setContentsMargins(m, 0, m, m)
    layout.setSpacing(METRICS.space_m)
    return layout
