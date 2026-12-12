"""Generates the Qt stylesheet (QSS) from the design tokens.

Widgets select variants with dynamic properties, for example
``button.setProperty("primary", True)`` or ``label.setProperty("role", "caption")``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from cadviewer.ui.theme.fonts import qss_family
from cadviewer.ui.theme.icons import svg_data
from cadviewer.ui.theme.tokens import Metrics, Palette


def _image(cache: Path, role: str, color: str) -> str:
    """Write the SVG of ``role`` in ``color`` to the cache folder and return a QSS url."""
    data = svg_data(role, color)
    name = f"{role}-{hashlib.md5(color.encode()).hexdigest()[:8]}.svg"
    path = cache / name
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)
    return f"url({path.as_posix()})"


def build_stylesheet(p: Palette, m: Metrics, cache: Path) -> str:
    """The complete stylesheet for palette ``p``; helper images are written to ``cache``."""
    cache.mkdir(parents=True, exist_ok=True)
    img = {
        "down": _image(cache, "chevron-down", p.text2),
        "up": _image(cache, "chevron-up", p.text2),
        "right": _image(cache, "chevron-right", p.text2),
        "check": _image(cache, "check", p.on_accent),
        "close": _image(cache, "close", p.text2),
        "close_hover": _image(cache, "close", p.text),
    }
    r, rc = m.radius_control, m.radius_card
    h = m.control_height
    return f"""
* {{
    font-family: {qss_family()};
    font-size: {m.font_body}px;
    color: {p.text};
    outline: 0;
}}
QMainWindow, QDialog, QMessageBox {{ background: {p.surface}; }}
QMainWindow::separator {{ background: {p.border}; width: 1px; height: 1px; }}
QWidget#AppBackground {{ background: {p.bg}; }}
QWidget#TopBar, QWidget#Rail, QWidget#PanelHost, QWidget#Inspector, QWidget#StatusLine {{
    background: {p.surface};
}}
QWidget#TopBar {{ border-bottom: 1px solid {p.border}; }}
QWidget#Rail {{ border-right: 1px solid {p.border}; }}
QWidget#PanelHost {{ border-right: 1px solid {p.border}; }}
QWidget#Inspector {{ border-left: 1px solid {p.border}; }}
QWidget#StatusLine {{ border-top: 1px solid {p.border}; }}

/* ---------------------------------------------------------------- text roles */
QLabel {{ background: transparent; }}
QLabel[role="caption"] {{ font-size: {m.font_caption}px; color: {p.text2}; }}
QLabel[role="secondary"] {{ color: {p.text2}; }}
QLabel[role="emphasis"] {{ font-weight: {m.weight_semibold}; }}
#CardHolder {{ background: transparent; }}
QLabel[role="title"] {{ font-size: {m.font_title}px; font-weight: {m.weight_semibold}; }}
QLabel[role="section"] {{
    font-size: {m.font_caption}px; font-weight: {m.weight_semibold}; color: {p.text2};
}}
QLabel[role="value"] {{ font-size: {m.font_value}px; font-weight: {m.weight_semibold}; }}
QLabel[role="hint"] {{ color: {p.text2}; }}
QLabel[role="danger"] {{ color: {p.danger}; }}
QLabel[role="success"] {{ color: {p.success}; }}
QLabel[role="accent"] {{ color: {p.accent}; }}
QLabel[dim="true"] {{ color: {p.text_disabled}; }}
QLabel a {{ color: {p.accent}; }}

/* ---------------------------------------------------------------- tooltips, menus */
QToolTip {{
    background: {p.raised}; color: {p.text}; border: 1px solid {p.border};
    border-radius: {r}px; padding: 6px 8px;
}}
QMenu {{
    background: {p.raised}; border: 1px solid {p.border}; border-radius: {rc}px; padding: 6px;
}}
QMenu::item {{ padding: 7px 28px 7px 10px; border-radius: {r}px; background: transparent; }}
QMenu::item:selected {{ background: {p.hover}; }}
QMenu::item:disabled {{ color: {p.text_disabled}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 6px 4px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}
QMenu::right-arrow {{ image: {img["right"]}; width: 14px; height: 14px; right: 6px; }}
QMenuBar {{ background: {p.surface}; }}
QMenuBar::item {{ padding: 6px 10px; border-radius: {r}px; background: transparent; }}
QMenuBar::item:selected {{ background: {p.hover}; }}

/* ---------------------------------------------------------------- buttons */
QPushButton {{
    background: {p.raised}; border: 2px solid transparent; border-radius: {r}px;
    min-height: {h - 4}px; padding: 0 12px;
}}
QPushButton:hover {{ background: {p.hover}; }}
QPushButton:pressed {{ background: {p.pressed}; }}
QPushButton:focus {{ border-color: {p.accent}; }}
QPushButton:disabled {{ color: {p.text_disabled}; }}
QPushButton[primary="true"] {{
    background: {p.accent}; color: {p.on_accent}; font-weight: {m.weight_semibold};
}}
QPushButton[primary="true"]:hover {{ background: {p.accent_indicator}; }}
QPushButton[primary="true"]:focus {{ border-color: {p.text}; }}
QPushButton[flat="true"] {{ background: transparent; color: {p.accent}; padding: 0 6px; }}
QPushButton[flat="true"]:hover {{ background: {p.hover}; }}
QPushButton[danger="true"] {{ color: {p.danger}; }}
QPushButton::menu-indicator {{
    image: {img["down"]}; width: 12px; subcontrol-position: right center; right: 6px;
}}

QToolButton {{
    background: transparent; border: 2px solid transparent; border-radius: {r}px;
    min-width: {h - 4}px; min-height: {h - 4}px; padding: 0;
}}
QToolButton:hover {{ background: {p.hover}; }}
QToolButton:pressed {{ background: {p.pressed}; }}
QToolButton:checked {{ background: {p.accent_soft}; color: {p.accent}; }}
QToolButton:focus {{ border-color: {p.accent}; }}
QToolButton[kind="text"] {{ padding: 0 8px; }}
QToolButton[kind="group"] {{
    font-size: {m.font_caption}px; font-weight: {m.weight_semibold}; color: {p.text2};
    text-align: left; padding: 0 2px; min-height: 26px;
}}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolButton[kind="rail"] {{ min-width: 36px; min-height: 36px; border-radius: 8px; }}
QToolButton[kind="rail"]:checked {{ background: {p.accent_soft}; }}
QToolButton[kind="segment"] {{ min-width: 36px; min-height: 32px; }}
QToolButton[kind="chip"] {{
    background: {p.raised}; border-radius: 11px; min-height: 18px; min-width: 0;
    padding: 1px 8px; font-size: {m.font_caption}px; color: {p.text2};
}}
QToolButton[kind="chip"]:hover {{ background: {p.hover}; color: {p.text}; }}
QListWidget#SettingsCategories {{
    background: {p.bg}; border: none; padding: 12px 8px; outline: none;
}}
QListWidget#SettingsCategories::item {{ min-height: 32px; padding: 0 8px; border-radius: {r}px; }}
QListWidget#SettingsCategories::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QFrame#DropZone {{
    background: {p.surface}; border: 2px dashed {p.border}; border-radius: 14px;
}}
QFrame#DropZone:hover, QFrame#DropZone:focus, QFrame#DropZone[active="true"] {{
    border-color: {p.accent}; background: {p.accent_soft};
}}
#Welcome, #WelcomeBody {{ background: {p.bg}; }}
QLabel#Thumbnail {{ background: {p.bg}; border-radius: {r}px; }}
QFrame#Toast {{ background: {p.raised}; border: 1px solid {p.border}; border-radius: {rc}px; }}
QFrame#SegmentBar {{ background: {p.raised}; border-radius: 8px; }}
QFrame#SegmentBar QToolButton[kind="segment"] {{ border-radius: {r}px; }}
QToolButton[kind="icon-small"] {{ min-width: 24px; min-height: 24px; border-radius: 4px; border-width: 1px; }}
QToolButton[kind="tab-add"] {{ min-width: 28px; min-height: 28px; }}
QToolButton[kind="palette"] {{
    background: {p.raised}; color: {p.text2}; padding: 0 10px; min-width: 200px;
    text-align: left;
}}
QToolButton[kind="palette"]:hover {{ background: {p.hover}; color: {p.text}; }}

/* ---------------------------------------------------------------- inputs */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p.raised}; border: 2px solid transparent; border-radius: {r}px;
    selection-background-color: {p.accent}; selection-color: {p.on_accent};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ min-height: {h - 4}px; padding: 0 8px; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ background: {p.hover}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p.accent}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {p.text_disabled};
}}
QLineEdit[search="true"] {{ padding-left: 4px; }}
QComboBox {{ padding-right: 24px; }}
QComboBox::drop-down {{ border: none; width: 24px; subcontrol-position: right center; }}
QComboBox::down-arrow {{ image: {img["down"]}; width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{
    background: {p.raised}; border: 1px solid {p.border}; border-radius: {r}px; padding: 4px;
    selection-background-color: {p.hover}; selection-color: {p.text}; outline: 0;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    border: none; width: 18px; background: transparent;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {img["up"]}; width: 12px; height: 12px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {img["down"]}; width: 12px; height: 12px; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; min-height: 24px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{
    border: 2px solid {p.text2}; border-radius: 4px; background: transparent;
    width: 12px; height: 12px;
}}
QCheckBox::indicator:hover {{ border-color: {p.text}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: {img["check"]}; }}
QCheckBox::indicator:focus {{ border-color: {p.accent}; }}
QRadioButton::indicator {{
    border: 2px solid {p.text2}; border-radius: 8px; width: 12px; height: 12px;
}}
QRadioButton::indicator:checked {{ border: 5px solid {p.accent}; width: 6px; height: 6px; }}

QSlider {{ min-height: 24px; background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {p.pressed}; }}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {p.accent}; }}
QSlider::handle:horizontal {{
    width: 12px; height: 12px; margin: -6px 0; border-radius: 8px;
    background: {p.text}; border: 2px solid {p.accent};
}}
QSlider::handle:horizontal:hover {{ background: {p.accent}; }}

QProgressBar {{
    background: {p.raised}; border: none; border-radius: 2px; max-height: 4px; min-height: 4px;
    text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 2px; }}

/* ---------------------------------------------------------------- lists, trees, tables */
QAbstractItemView {{
    background: transparent; border: none; alternate-background-color: transparent;
    selection-background-color: {p.accent_soft}; selection-color: {p.text};
}}
QTreeView::item, QListView::item {{ min-height: 28px; padding: 0 4px; border-radius: {r}px; }}
QTreeView::item:hover, QListView::item:hover {{ background: {p.hover}; }}
QTreeView::item:selected, QListView::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: {img["right"]}; }}
QTreeView::branch:has-children:open {{ image: {img["down"]}; }}
QTableView {{ gridline-color: {p.border}; }}
QTableView::item {{ padding: 0 6px; }}
QTableView::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: {p.surface}; color: {p.text2}; border: none; border-bottom: 1px solid {p.border};
    padding: 6px 8px; font-size: {m.font_caption}px; font-weight: {m.weight_semibold};
}}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.pressed}; border-radius: 3px; min-height: 28px; }}
QScrollBar::handle:horizontal {{ background: {p.pressed}; border-radius: 3px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: {p.text_disabled}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

/* ---------------------------------------------------------------- tabs */
QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {p.text2}; border: none; border-radius: {r}px;
    padding: 6px 8px 6px 12px; margin: 6px 2px; min-height: 18px;
}}
QTabBar::tab:hover {{ background: {p.hover}; color: {p.text}; }}
QTabBar::tab:selected {{ background: {p.raised}; color: {p.text}; }}
QTabBar::close-button {{ image: {img["close"]}; subcontrol-position: right; margin-left: 4px; }}
QTabBar::close-button:hover {{ image: {img["close_hover"]}; background: {p.hover}; border-radius: 4px; }}
QTabBar QToolButton {{ background: {p.surface}; }}

/* ---------------------------------------------------------------- containers */
QFrame[card="true"] {{ background: {p.raised}; border-radius: {rc}px; }}
QFrame[card="true"]:hover {{ background: {p.hover}; }}
QFrame[card="selected"] {{ background: {p.accent_soft}; border-radius: {rc}px; }}
QFrame[divider="vertical"], QWidget#TopBarDivider {{ background: {p.border}; border: none; }}
QFrame[divider="true"] {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}
QFrame[floating="true"] {{ background: {p.raised}; border: 1px solid {p.border}; border-radius: {rc}px; }}
QGroupBox {{
    border: none; margin-top: 22px; padding-top: 4px; font-weight: {m.weight_semibold};
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 0; top: 2px; color: {p.text2};
    font-size: {m.font_caption}px;
}}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {p.accent}; }}
QStatusBar {{ background: {p.surface}; color: {p.text2}; border-top: 1px solid {p.border}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {p.text2}; font-size: {m.font_caption}px; padding: 0 6px; }}
QToolBar {{ background: {p.surface}; border: none; spacing: 2px; padding: 4px; }}
QToolBar::separator {{ background: {p.border}; width: 1px; margin: 6px 4px; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{
    background: {p.surface}; padding: 8px 12px; font-weight: {m.weight_semibold};
}}
QDialogButtonBox QPushButton {{ min-width: 84px; }}
"""
