"""Design tokens: every colour, size, radius and duration of the user interface.

Widgets never hard-code colours or sizes; they read them from here (directly or through
the generated stylesheet in :mod:`cadviewer.ui.theme.qss`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    """Colours of one theme (hex strings ``#RRGGBB``)."""

    dark: bool
    bg: str  # window, behind the 3D view
    surface: str  # panels, top bar, rail
    raised: str  # cards, inputs, menus
    hover: str  # hover background
    pressed: str  # pressed background
    border: str  # dividers (use sparingly)
    text: str
    text2: str  # secondary text
    text_disabled: str
    accent: str  # active tool, focus, links, primary buttons
    accent_indicator: str  # bright accent for small indicators (rail bar, dots)
    on_accent: str  # text on accent backgrounds
    accent_soft: str  # selected rows and active toggles (rgba)
    measure: str  # measurement labels and highlights
    danger: str  # errors, interference
    success: str  # success, within tolerance
    shadow: str  # rgba of soft shadows
    viewport_top: str  # 3D background gradient
    viewport_bottom: str
    selection: str  # selected parts in the 3D view
    icon: str  # default icon colour


DARK = Palette(
    dark=True,
    bg="#15171C",
    surface="#1C1F26",
    raised="#252933",
    hover="#2C313C",
    pressed="#333946",
    border="#2E3340",
    text="#E8EAF0",
    text2="#9AA1B2",
    text_disabled="#5C6375",
    accent="#2DB4D8",
    accent_indicator="#2DB4D8",
    on_accent="#0B1A20",
    accent_soft="rgba(45, 180, 216, 0.16)",
    measure="#FFA62B",
    danger="#F0504A",
    success="#3CCB7F",
    shadow="rgba(0, 0, 0, 0.35)",
    viewport_top="#2A2F3A",
    viewport_bottom="#15171C",
    selection="#2DB4D8",
    icon="#C9CEDA",
)

LIGHT = Palette(
    dark=False,
    bg="#F5F6F8",
    surface="#FFFFFF",
    raised="#F0F2F5",
    hover="#E9ECF1",
    pressed="#DDE1E8",
    border="#E3E6EC",
    text="#1A1D24",
    text2="#636A78",
    text_disabled="#9CA3AF",
    accent="#0E7C9E",
    accent_indicator="#2DB4D8",
    on_accent="#FFFFFF",
    accent_soft="rgba(45, 180, 216, 0.14)",
    measure="#C2410C",
    danger="#C8322C",
    success="#15803D",
    shadow="rgba(16, 24, 40, 0.12)",
    viewport_top="#FFFFFF",
    viewport_bottom="#DCE1E8",
    selection="#0E9CC4",
    icon="#3B414D",
)


@dataclass(frozen=True)
class Metrics:
    """Sizes in logical pixels (Qt scales them for 150 % and 200 % displays)."""

    # typography
    font_caption: int = 11
    font_body: int = 13
    font_title: int = 15
    font_value: int = 20
    weight_regular: int = 400
    weight_semibold: int = 600
    # 4 px spacing grid
    space_xs: int = 4
    space_s: int = 8
    space_m: int = 12
    space_l: int = 16
    space_xl: int = 24
    panel_padding: int = 16
    # shapes
    radius_control: int = 6
    radius_card: int = 10
    # controls
    control_height: int = 32
    icon_size: int = 20
    icon_size_small: int = 16
    focus_ring: int = 2
    # layout
    rail_width: int = 48
    top_bar_height: int = 44
    status_bar_height: int = 28
    panel_width: int = 300
    panel_min_width: int = 240
    panel_max_width: int = 640
    inspector_width: int = 280
    # motion (milliseconds)
    motion_panel: int = 160
    motion_hover: int = 120
    toast_duration: int = 3000


METRICS = Metrics()

#: Fixed colours for measurement labels in the 3D view (rgb 0..1), per theme.
LABEL_COLORS = {
    True: {"background": (0.145, 0.161, 0.200), "text": (1.0, 0.651, 0.169)},
    False: {"background": (1.0, 1.0, 1.0), "text": (0.761, 0.255, 0.047)},
}


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    """``#RRGGBB`` to an (r, g, b) tuple in 0..1."""
    c = color.lstrip("#")
    return tuple(int(c[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
