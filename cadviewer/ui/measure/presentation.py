"""3D display of measurement results: lines, markers, circles and text labels."""

from __future__ import annotations

from typing import Optional, Sequence

from OCC.Core.AIS import AIS_Point, AIS_Shape, AIS_TextLabel
from OCC.Core.Aspect import Aspect_TODT_SUBTITLE, Aspect_TOL_DASH, Aspect_TOL_SOLID, Aspect_TOM_BALL
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCC.Core.Geom import Geom_CartesianPoint
from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from OCC.Core.Graphic3d import Graphic3d_HTA_LEFT, Graphic3d_VTA_BOTTOM
from OCC.Core.Prs3d import Prs3d_LineAspect, Prs3d_PointAspect

from cadviewer.core.measure import MeasureKind, Measurement, format_measurement
from cadviewer.ui.theme import hex_to_rgb, palette
from cadviewer.ui.viewer import ViewerWidget, qcolor_to_occ


def measure_color() -> tuple[float, float, float]:
    """Colour of measurement lines and markers (the theme's measurement orange)."""
    return hex_to_rgb(palette().measure)


def preview_color() -> tuple[float, float, float]:
    """Colour of the live preview while picking (the theme's accent)."""
    return hex_to_rgb(palette().accent_indicator)


def label_colors() -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """(text, background) of measurement labels: orange text on a raised surface."""
    p = palette()
    return hex_to_rgb(p.measure), hex_to_rgb(p.raised if p.dark else p.surface)


MEASURE_COLOR = None  # resolved per object from the current theme
PREVIEW_COLOR = None
LABEL_BACKGROUND = None


def label_font() -> str:
    """Font family for labels in the 3D view (the interface font)."""
    from cadviewer.ui.theme.fonts import ui_families

    return ui_families()[0]


def label_height(points: float = 14.0) -> float:
    """Text height in device pixels, so labels keep their size at 150 % and 200 % scaling."""
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    return points * (screen.devicePixelRatio() if screen is not None else 1.0)


def _p(v: Sequence[float]) -> gp_Pnt:
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def make_line(a: Sequence[float], b: Sequence[float], color=MEASURE_COLOR, width: float = 2.0, dashed=False):
    """A straight line between two points (None if they coincide)."""
    if sum((x - y) ** 2 for x, y in zip(a, b)) < 1e-18:
        return None
    color = color or measure_color()
    ais = AIS_Shape(BRepBuilderAPI_MakeEdge(_p(a), _p(b)).Edge())
    ais.SetColor(qcolor_to_occ(color))
    ais.SetWidth(width)
    aspect = Prs3d_LineAspect(qcolor_to_occ(color), Aspect_TOL_DASH if dashed else Aspect_TOL_SOLID, width)
    ais.Attributes().SetWireAspect(aspect)
    return ais


def make_marker(p: Sequence[float], color=MEASURE_COLOR, scale: float = 3.0) -> AIS_Point:
    """A round point marker."""
    color = color or measure_color()
    ais = AIS_Point(Geom_CartesianPoint(_p(p)))
    ais.Attributes().SetPointAspect(Prs3d_PointAspect(Aspect_TOM_BALL, qcolor_to_occ(color), scale))
    return ais


def make_circle(centre: Sequence[float], axis: Sequence[float], radius: float, color=MEASURE_COLOR):
    """A full circle (used to show a measured diameter)."""
    color = color or measure_color()
    circ = gp_Circ(gp_Ax2(_p(centre), gp_Dir(*axis)), radius)
    ais = AIS_Shape(BRepBuilderAPI_MakeEdge(circ).Edge())
    ais.SetColor(qcolor_to_occ(color))
    ais.SetWidth(2.5)
    ais.Attributes().SetWireAspect(Prs3d_LineAspect(qcolor_to_occ(color), Aspect_TOL_SOLID, 2.5))
    return ais


def make_label(text: str, at: Sequence[float], background=LABEL_BACKGROUND) -> AIS_TextLabel:
    """A text label with a coloured box that always faces the viewer."""
    text_color, box = label_colors()
    background = background or box
    label = AIS_TextLabel()
    label.SetText(f" {text} ")
    label.SetPosition(_p(at))
    label.SetColor(qcolor_to_occ(text_color))
    label.SetHeight(label_height())
    label.SetFont(label_font())
    label.SetHJustification(Graphic3d_HTA_LEFT)
    label.SetVJustification(Graphic3d_VTA_BOTTOM)
    label.SetDisplayType(Aspect_TODT_SUBTITLE)
    label.SetColorSubTitle(qcolor_to_occ(background))
    return label


class MeasurementPresentation:
    """All 3D objects that show one measurement."""

    def __init__(self, viewer: ViewerWidget, measurement: Measurement) -> None:
        self.viewer = viewer
        self.measurement = measurement
        self.objects: list = []
        self.label: Optional[AIS_TextLabel] = None
        self.visible = False

    def build(self, unit: str, decimals: int) -> None:
        """(Re)create the objects for the current values and display settings."""
        self.remove()
        m = self.measurement
        objs: list = []
        pts = m.points
        if m.kind in (MeasureKind.DISTANCE, MeasureKind.MIN_DISTANCE, MeasureKind.EDGE) and len(pts) >= 2:
            objs.append(make_line(pts[0], pts[1]))
        if m.kind == MeasureKind.DIAMETER:
            circle = m.extra.get("circle")
            if circle:
                objs.append(make_circle(circle["centre"], circle["axis"], circle["radius"]))
            if len(pts) >= 2:
                objs.append(make_line(pts[0], pts[1], dashed=True))
        if m.kind == MeasureKind.ANGLE and len(pts) >= 2:
            objs.append(make_line(pts[0], pts[1], dashed=True, width=1.5))
        for p in pts:
            objs.append(make_marker(p))
        value, details = format_measurement(m, unit, decimals)
        text = value if m.kind != MeasureKind.DISTANCE else f"{value}\n{details}"
        if m.name:
            # "L1: 40 mm" rather than "L1: L 40 mm" when the name already starts with the symbol
            body = text.removeprefix("≈ ")
            symbol, _, rest = body.partition(" ")
            if rest and len(symbol) <= 2 and m.name.startswith(symbol) and not symbol[0].isdigit():
                text = ("≈ " if text.startswith("≈ ") else "") + rest
            text = f"{m.name}: {text}"
        self.label = make_label(text, m.anchor)
        objs.append(self.label)
        self.objects = [o for o in objs if o is not None]
        for obj in self.objects:
            self.viewer.add_overlay(obj)
        self.visible = True
        if not m.visible:
            self.set_visible(False)

    def set_visible(self, visible: bool) -> None:
        """Hide or show the objects. They are kept, not deleted and recreated:
        repeatedly freeing text labels was the suspected cause of a crash on Windows."""
        self.visible = visible
        for obj in self.objects:
            self.viewer.set_overlay_visible(obj, visible)

    def remove(self) -> None:
        """Take the objects out of the view."""
        for obj in self.objects:
            self.viewer.remove_overlay(obj)
        self.objects = []
        self.label = None


class PreviewMarkers:
    """Temporary feedback while measuring: snap marker, picked points and a rubber band."""

    def __init__(self, viewer: ViewerWidget) -> None:
        self.viewer = viewer
        self._hover: list = []
        self._picked: list = []

    def show_hover(
        self, point: Optional[Sequence[float]], rubber_from: Optional[Sequence[float]] = None
    ) -> None:
        """Marker at the snap point and a dashed line from the first picked point."""
        for obj in self._hover:
            self.viewer.remove_overlay(obj)
        self._hover = []
        if point is not None:
            self._hover.append(make_marker(point, preview_color(), 4.0))
            if rubber_from is not None:
                line = make_line(rubber_from, point, preview_color(), 1.5, dashed=True)
                if line is not None:
                    self._hover.append(line)
        for obj in self._hover:
            self.viewer.add_overlay(obj)

    def add_picked(self, point: Sequence[float]) -> None:
        """Keep a marker at a picked point until the measurement is complete."""
        marker = make_marker(point, preview_color(), 4.0)
        self._picked.append(marker)
        self.viewer.add_overlay(marker)

    def clear(self) -> None:
        """Remove all temporary objects."""
        for obj in self._hover + self._picked:
            self.viewer.remove_overlay(obj)
        self._hover, self._picked = [], []
