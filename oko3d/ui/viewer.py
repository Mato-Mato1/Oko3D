"""The 3D viewport: an OpenCASCADE view embedded in a Qt widget.

Mouse handling is delegated to OpenCASCADE's ``AIS_ViewController``, which provides
smooth rotation, panning, zoom to the cursor and view cube animations. The mapping of
mouse buttons to actions comes from a preset that the user can change in Settings.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional

from OCC.Core.AIS import (
    AIS_ColoredShape,
    AIS_MouseGesture_Pan,
    AIS_MouseGesture_RotateOrbit,
    AIS_MouseGesture_Zoom,
    AIS_RotationMode_CameraAt,
    AIS_Shaded,
    AIS_Shape,
    AIS_ViewController,
    AIS_ViewCube,
    AIS_WireFrame,
)
from OCC.Core.Aspect import (
    Aspect_GFM_NONE,
    Aspect_GFM_VER,
    Aspect_ScrollDelta,
    Aspect_TOL_SOLID,
    Aspect_TOTP_RIGHT_UPPER,
    Aspect_VKeyFlags_ALT,
    Aspect_VKeyFlags_CTRL,
    Aspect_VKeyFlags_NONE,
    Aspect_VKeyFlags_SHIFT,
    Aspect_VKeyMouse_LeftButton,
    Aspect_VKeyMouse_MiddleButton,
    Aspect_VKeyMouse_NONE,
    Aspect_VKeyMouse_RightButton,
)
from OCC.Core.Bnd import Bnd_Box
from OCC.Core.BRepBndLib import brepbndlib
from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec
from OCC.Core.Graphic3d import (
    Graphic3d_Camera,
    Graphic3d_MaterialAspect,
    Graphic3d_NameOfMaterial_Satin,
    Graphic3d_SequenceOfHClipPlane,
    Graphic3d_TMF_TriedronPers,
    Graphic3d_TransformPers,
    Graphic3d_Vec2i,
    Graphic3d_ZLayerId_Topmost,
)
from OCC.Core.Prs3d import (
    Prs3d_DatumParts_XAxis,
    Prs3d_DatumParts_YAxis,
    Prs3d_DatumParts_ZAxis,
    Prs3d_LineAspect,
    Prs3d_TypeOfHighlight_Dynamic,
    Prs3d_TypeOfHighlight_Selected,
)
from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCC.Core.TopExp import topexp
from OCC.Core.TopLoc import TopLoc_Location
from OCC.Core.TopTools import TopTools_IndexedMapOfShape
from OCC.Core.V3d import (
    V3d_TypeOfOrientation,
    V3d_TypeOfOrientation_Zup_Back,
    V3d_TypeOfOrientation_Zup_Bottom,
    V3d_TypeOfOrientation_Zup_Front,
    V3d_TypeOfOrientation_Zup_Left,
    V3d_TypeOfOrientation_Zup_Right,
    V3d_TypeOfOrientation_Zup_Top,
    V3d_Xneg,
    V3d_XnegYnegZpos,
    V3d_Xpos,
    V3d_Yneg,
    V3d_Ypos,
    V3d_Zneg,
    V3d_Zpos,
)
from PySide6.QtCore import QCoreApplication, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QWidget

from oko3d.core.i18n import QT_TRANSLATE_NOOP
from oko3d.core.model import RGB, ModelDocument, ModelKind, ModelNode

log = logging.getLogger(__name__)

# Standard view name -> OpenCASCADE orientation
STANDARD_VIEWS: dict[str, V3d_TypeOfOrientation] = {
    "front": V3d_Yneg,
    "back": V3d_Ypos,
    "left": V3d_Xneg,
    "right": V3d_Xpos,
    "top": V3d_Zpos,
    "bottom": V3d_Zneg,
    "isometric": V3d_XnegYnegZpos,
}

DISPLAY_MODES = ("shaded", "shaded_edges", "wireframe", "transparent")

_RETIRED: list = []  # see ViewerWidget.shutdown

DEFAULT_COLORS: dict[ModelKind, RGB] = {
    ModelKind.BREP: (0.72, 0.75, 0.80),
    ModelKind.MESH: (0.78, 0.78, 0.74),
    ModelKind.DRAWING: (0.20, 0.20, 0.20),
}

# Labels of the view cube faces (plain ASCII capitals keep them readable in its font).
CUBE_LABELS = {
    V3d_TypeOfOrientation_Zup_Front: QT_TRANSLATE_NOOP("ViewCube", "FRONT"),
    V3d_TypeOfOrientation_Zup_Back: QT_TRANSLATE_NOOP("ViewCube", "BACK"),
    V3d_TypeOfOrientation_Zup_Left: QT_TRANSLATE_NOOP("ViewCube", "LEFT"),
    V3d_TypeOfOrientation_Zup_Right: QT_TRANSLATE_NOOP("ViewCube", "RIGHT"),
    V3d_TypeOfOrientation_Zup_Top: QT_TRANSLATE_NOOP("ViewCube", "TOP"),
    V3d_TypeOfOrientation_Zup_Bottom: QT_TRANSLATE_NOOP("ViewCube", "BOTTOM"),
}

# Mouse presets: (description, {(button, modifiers): gesture})
_L, _M, _R = Aspect_VKeyMouse_LeftButton, Aspect_VKeyMouse_MiddleButton, Aspect_VKeyMouse_RightButton
_CTRL, _SHIFT = Aspect_VKeyFlags_CTRL, Aspect_VKeyFlags_SHIFT
MOUSE_PRESETS: dict[str, tuple[str, dict[int, int]]] = {
    "left_rotate": (
        QT_TRANSLATE_NOOP("MousePresets", "Left: rotate · Middle: pan · Wheel: zoom"),
        {
            _L: AIS_MouseGesture_RotateOrbit,
            _M: AIS_MouseGesture_Pan,
            _L | _CTRL: AIS_MouseGesture_Pan,
            _L | _SHIFT: AIS_MouseGesture_Zoom,
        },
    ),
    "middle_rotate": (
        QT_TRANSLATE_NOOP(
            "MousePresets", "Middle: rotate · Ctrl+Middle: pan · Shift+Middle: zoom · Wheel: zoom"
        ),
        {
            _M: AIS_MouseGesture_RotateOrbit,
            _M | _CTRL: AIS_MouseGesture_Pan,
            _M | _SHIFT: AIS_MouseGesture_Zoom,
        },
    ),
    "right_rotate": (
        QT_TRANSLATE_NOOP("MousePresets", "Right: rotate · Middle: pan · Wheel: zoom"),
        {
            _R: AIS_MouseGesture_RotateOrbit,
            _M: AIS_MouseGesture_Pan,
            _R | _CTRL: AIS_MouseGesture_Pan,
        },
    ),
}


def _matte(on_black: QImage, on_white: QImage) -> QImage:
    """Image with alpha from two renders of the same view on black and on white."""
    import numpy as np

    def pixels(image: QImage) -> np.ndarray:
        image = image.convertToFormat(QImage.Format.Format_RGB32)
        h, w = image.height(), image.width()
        data = np.frombuffer(image.constBits(), np.uint8, count=image.bytesPerLine() * h)
        return data.reshape(h, image.bytesPerLine())[:, : w * 4].reshape(h, w, 4)[..., :3].astype(np.float32)

    black, white = pixels(on_black), pixels(on_white)
    # On black a pixel shows alpha*colour, on white alpha*colour + (1 - alpha)*255.
    alpha = np.clip(1.0 - (white - black).mean(axis=2) / 255.0, 0.0, 1.0)
    colour = np.where(alpha[..., None] > 1e-3, black / np.maximum(alpha[..., None], 1e-3), 0.0)
    h, w = alpha.shape
    out = np.empty((h, w, 4), np.uint8)  # B, G, R, A in memory (QImage ARGB32)
    out[..., :3] = np.clip(colour, 0, 255).round().astype(np.uint8)
    out[..., 3] = (alpha * 255).round().astype(np.uint8)
    image = QImage(out.tobytes(), w, h, w * 4, QImage.Format.Format_ARGB32)
    return image.copy()  # own the pixel data


def qcolor_to_occ(rgb: RGB) -> Quantity_Color:
    """Convert an sRGB tuple (0..1) to an OpenCASCADE colour."""
    return Quantity_Color(float(rgb[0]), float(rgb[1]), float(rgb[2]), Quantity_TOC_sRGB)


@dataclass(eq=False)
class SceneObject:
    """A node displayed in the viewer.

    Attributes:
        node, document: The model node and its document.
        ais: The OpenCASCADE presentation.
        base_color: Colour from the file (or the default colour).
        visible: Whether the object is currently shown.
        color_override: Colour chosen by the user, or None.
        transparent: Drawn transparent regardless of the display mode.
        offset: Displacement (mm) of the exploded view; the model data is not moved.
    """

    node: ModelNode
    document: ModelDocument
    ais: AIS_ColoredShape
    base_color: RGB
    visible: bool = True
    color_override: Optional[RGB] = None
    transparent: bool = False
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)


def _location(offset) -> TopLoc_Location:
    """Placement that moves by ``offset`` (mm)."""
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(*map(float, offset)))
    return TopLoc_Location(trsf)


class ViewerTool:
    """Base class for interactive tools (measuring, section dragging).

    Tools get mouse input before the navigation. A tool that returns True from
    :meth:`mouse_press` receives the whole drag (move and release) and the view does not
    rotate. Tools with ``wants_clicks`` receive left clicks in :meth:`click`; clicking
    then does not select parts.
    """

    wants_clicks = False

    def mouse_press(self, viewer: "ViewerWidget", pos: QPoint, event: QMouseEvent) -> bool:
        """Return True to take over this drag."""
        return False

    def mouse_move(self, viewer: "ViewerWidget", pos: QPoint, event: QMouseEvent) -> None:
        """Mouse moved during a drag taken over by this tool."""

    def mouse_release(self, viewer: "ViewerWidget", pos: QPoint, event: QMouseEvent) -> None:
        """Drag taken over by this tool ended."""

    def click(self, viewer: "ViewerWidget", pos: QPoint, modifiers: Qt.KeyboardModifier) -> None:
        """Left click without dragging (only for tools with ``wants_clicks``)."""

    def hover(self, viewer: "ViewerWidget", pos: QPoint) -> None:
        """Mouse rests over the view (no button pressed)."""

    def leave(self, viewer: "ViewerWidget") -> None:
        """Mouse left the view."""

    def key_press(self, viewer: "ViewerWidget", event) -> bool:
        """Return True if the key was handled (e.g. Esc cancels)."""
        return False


@dataclass
class Detection:
    """What lies under the mouse cursor.

    Attributes:
        obj: Model object (None for overlays).
        overlay: Pickable overlay (e.g. section cut edges), or None.
        sub: Detected sub-shape (vertex, edge or face) in global coordinates.
        point: 3D point under the cursor (mm).
    """

    obj: Optional["SceneObject"]
    overlay: Optional[object]
    sub: Optional[object]
    point: Optional[tuple[float, float, float]]


_DEFAULT_SCHEME_KEYS = [
    Aspect_VKeyMouse_LeftButton,
    Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_ALT,
    Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_SHIFT,
    Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_CTRL,
    Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_ALT | Aspect_VKeyFlags_SHIFT,
    Aspect_VKeyMouse_LeftButton | Aspect_VKeyFlags_CTRL | Aspect_VKeyFlags_SHIFT,
]


class ViewerWidget(QWidget):
    """Qt widget showing an OpenCASCADE 3D view.

    Signals:
        cursorPosition: (x, y, z) in mm of the model point under the cursor, or None.
        filesDropped: (list of paths, add_to_current) when files are dropped on the view.
        selectionChanged: list of :class:`SceneObject` selected by clicking in the view.
        contextMenuRequested: global position of a right click (without dragging).
    """

    cursorPosition = Signal(object)
    filesDropped = Signal(list, bool)
    viewerReady = Signal()
    selectionChanged = Signal(list)  # list[SceneObject], after the user clicked in the view
    contextMenuRequested = Signal(QPoint)  # global position, after a right click

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setMinimumSize(200, 150)

        self._display = None  # OCC.Display.OCCViewer.Viewer3d
        self._closed = False  # set by shutdown(); the view is never re-created afterwards
        self._vc = AIS_ViewController()
        self._view_cube: Optional[AIS_ViewCube] = None
        self._objects: list[SceneObject] = []
        self._by_hash: dict[int, SceneObject] = {}
        self._selection_keys: list[int] = []
        self._display_mode = "shaded_edges"
        self._dark = False
        self._mouse_preset = "left_rotate"
        self._pending: list[Callable[[], None]] = []
        self._press_pos: Optional[QPoint] = None
        self._right_press: Optional[QPoint] = None
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setSingleShot(True)
        self._cursor_timer.setInterval(40)
        self._cursor_timer.timeout.connect(self._update_cursor_position)
        self._last_mouse = QPoint()
        self._tools: list[ViewerTool] = []
        self._drag_tool: Optional[ViewerTool] = None
        self._saved_schemes: Optional[dict[int, int]] = None
        self._subshape_picking = False
        self._pick_vertices = True
        self._overlays: dict[int, object] = {}  # hash -> AIS object
        self._pickable_overlays: dict[int, object] = {}
        self._clip_planes: list = []
        self._suspended = False  # model objects hidden while another presentation is shown
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(25)
        self._hover_timer.timeout.connect(self._hover)

    # ------------------------------------------------------------------ setup
    @property
    def initialized(self) -> bool:
        """True once the OpenGL view exists."""
        return self._display is not None

    def _init_view(self) -> None:
        if self._closed:
            return
        from OCC.Display.OCCViewer import Viewer3d

        display = Viewer3d()
        display.Create(
            window_handle=int(self.winId()),
            parent=self,
            draw_face_boundaries=False,
            display_glinfo=False,
        )
        self._display = display
        ctx = display.Context
        drawer = ctx.DefaultDrawer()
        drawer.SetAutoTriangulation(False)  # meshes are computed while importing
        drawer.SetFaceBoundaryDraw(True)
        drawer.FaceBoundaryAspect().SetColor(Quantity_Color(0.1, 0.1, 0.1, Quantity_TOC_sRGB))
        drawer.FaceBoundaryAspect().SetWidth(1.0)
        ctx.SetDisplayMode(AIS_Shaded, False)
        ctx.SetPixelTolerance(4)
        selected = ctx.HighlightStyle(Prs3d_TypeOfHighlight_Selected)
        selected.SetDisplayMode(AIS_Shaded)
        hover = ctx.HighlightStyle(Prs3d_TypeOfHighlight_Dynamic)
        hover.SetDisplayMode(AIS_Shaded)
        self._apply_highlight_colors()
        try:
            display.EnableAntiAliasing()
        except Exception:  # pragma: no cover - some drivers do not support MSAA
            log.info("Anti-aliasing not available")

        view = display.View
        view.SetImmediateUpdate(False)
        self._vc.SetRotationMode(AIS_RotationMode_CameraAt)
        self._vc.SetShowRotateCenter(False)
        self._vc.SetStickToRayOnZoom(True)
        self._vc.SetAllowHighlight(True)
        self._create_view_cube()
        self._apply_mouse_preset()
        self._apply_background()
        for fn in self._pending:
            fn()
        self._pending.clear()
        self.viewerReady.emit()

    def _create_view_cube(self) -> None:
        cube = AIS_ViewCube()
        cube.SetSize(55)
        cube.SetFontHeight(11)
        cube.SetAxesLabels("X", "Y", "Z")
        for side, label in CUBE_LABELS.items():
            cube.SetBoxSideLabel(side, QCoreApplication.translate("ViewCube", label))
        cube.SetTransformPersistence(
            Graphic3d_TransformPers(
                Graphic3d_TMF_TriedronPers, Aspect_TOTP_RIGHT_UPPER, Graphic3d_Vec2i(85, 85)
            )
        )
        cube.SetFixedAnimationLoop(True)
        cube.SetAutoStartAnimation(True)
        cube.SetDuration(0.4)
        for part, col in (
            (Prs3d_DatumParts_XAxis, (0.85, 0.2, 0.2)),
            (Prs3d_DatumParts_YAxis, (0.2, 0.7, 0.2)),
            (Prs3d_DatumParts_ZAxis, (0.2, 0.35, 0.9)),
        ):
            try:
                cube.Attributes().DatumAspect().ShadingAspect(part).SetColor(qcolor_to_occ(col))
                cube.Attributes().DatumAspect().TextAspect(part).SetColor(qcolor_to_occ(col))
            except Exception:  # pragma: no cover
                pass
        self._view_cube = cube
        self._display.Context.Display(cube, 0, 0, False)

    def run_when_ready(self, fn: Callable[[], None]) -> None:
        """Run ``fn`` now, or as soon as the 3D view exists."""
        self._run_when_ready(fn)

    def _run_when_ready(self, fn: Callable[[], None]) -> None:
        if self.initialized:
            fn()
        else:
            self._pending.append(fn)

    def shutdown(self) -> None:
        """Release OpenGL resources before the widget is destroyed."""
        self._closed = True
        self._pending.clear()
        self._cursor_timer.stop()
        if self._display is None:
            return
        try:
            self._display.Context.RemoveAll(False)
            self._display.View.Remove()  # frees the OpenGL resources of this view
        except Exception:  # pragma: no cover
            log.debug("Error while releasing the 3D view", exc_info=True)
        self._objects.clear()
        self._by_hash.clear()
        # pythonocc's Display3d and AIS_ViewCube wrappers must not be destroyed
        # explicitly: their destructors free memory twice (heap corruption).
        # Keep these small wrappers alive until the process exits.
        _RETIRED.extend((self._display, self._view_cube))
        self._view_cube = None
        self._display = None

    def closeEvent(self, event) -> None:
        self.shutdown()
        super().closeEvent(event)

    # ------------------------------------------------------------------ Qt painting
    def paintEngine(self):  # noqa: D401 - Qt override
        """No Qt paint engine: OpenGL draws directly into the native window."""
        return None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.initialized:
            self._init_view()

    def paintEvent(self, event) -> None:
        if not self.initialized:
            self._init_view()
            if not self.initialized:
                return
        view = self._display.View
        view.InvalidateImmediate()
        self._vc.FlushViewEvents(self._display.Context, view, True)
        if self._vc.toAskNextFrame():
            self.update()
        self._check_selection()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.initialized:
            self._display.View.MustBeResized()
            self._display.View.Invalidate()
            self.update()

    def redraw(self, full: bool = True) -> None:
        """Schedule a redraw (``full`` recomputes the whole scene, not only overlays)."""
        if self.initialized and full:
            self._display.View.Invalidate()
        self.update()

    # ------------------------------------------------------------------ mouse input
    def _pos(self, event) -> Graphic3d_Vec2i:
        ratio = self.devicePixelRatioF()
        p = event.position()
        return Graphic3d_Vec2i(int(p.x() * ratio), int(p.y() * ratio))

    @staticmethod
    def _qt_buttons(buttons) -> int:
        flags = Aspect_VKeyMouse_NONE
        if buttons & Qt.MouseButton.LeftButton:
            flags |= Aspect_VKeyMouse_LeftButton
        if buttons & Qt.MouseButton.MiddleButton:
            flags |= Aspect_VKeyMouse_MiddleButton
        if buttons & Qt.MouseButton.RightButton:
            flags |= Aspect_VKeyMouse_RightButton
        return flags

    @staticmethod
    def _qt_modifiers(mods) -> int:
        flags = Aspect_VKeyFlags_NONE
        if mods & Qt.KeyboardModifier.ShiftModifier:
            flags |= Aspect_VKeyFlags_SHIFT
        if mods & Qt.KeyboardModifier.ControlModifier:
            flags |= Aspect_VKeyFlags_CTRL
        if mods & Qt.KeyboardModifier.AltModifier:
            flags |= Aspect_VKeyFlags_ALT
        return flags

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        if not self.initialized:
            return
        self._press_pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            for tool in reversed(self._tools):
                if tool.mouse_press(self, event.position().toPoint(), event):
                    self._drag_tool = tool
                    return
        if event.button() == Qt.MouseButton.RightButton:
            self._right_press = event.position().toPoint()
        self._vc.PressMouseButton(
            self._pos(event),
            self._qt_buttons(event.button()),
            self._qt_modifiers(event.modifiers()),
            False,
        )
        self.update()  # clicks are processed (selection, view cube) on the next paint

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self.initialized:
            return
        if self._drag_tool is not None:
            tool, self._drag_tool = self._drag_tool, None
            tool.mouse_release(self, event.position().toPoint(), event)
            self.update()
            return
        click_tool = None
        if event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None:
            moved = (event.position().toPoint() - self._press_pos).manhattanLength()
            if moved <= 4:
                click_tool = next((t for t in reversed(self._tools) if t.wants_clicks), None)
        if event.button() == Qt.MouseButton.RightButton and self._right_press is not None:
            moved = (event.position().toPoint() - self._right_press).manhattanLength()
            self._right_press = None
            if moved <= 4:
                self._right_click(event.position().toPoint(), event.globalPosition().toPoint())
        self._vc.ReleaseMouseButton(
            self._pos(event),
            self._qt_buttons(event.button()),
            self._qt_modifiers(event.modifiers()),
            False,
        )
        if click_tool is not None:
            click_tool.click(self, event.position().toPoint(), event.modifiers())
        self.update()  # clicks are processed (selection, view cube) on the next paint

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if not self.initialized:
            return
        # Qt replaces the second press with this event: forward it as a press.
        self._vc.PressMouseButton(
            self._pos(event), self._qt_buttons(event.button()), self._qt_modifiers(event.modifiers()), False
        )
        if event.button() == Qt.MouseButton.LeftButton:
            pnt = self.pick_point(event.position().toPoint())
            if pnt is not None:
                self.set_rotation_center(pnt)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self.initialized:
            return
        self._last_mouse = event.position().toPoint()
        if self._drag_tool is not None:
            self._drag_tool.mouse_move(self, self._last_mouse, event)
            self.update()
            return
        if self._vc.UpdateMousePosition(
            self._pos(event),
            self._qt_buttons(event.buttons()),
            self._qt_modifiers(event.modifiers()),
            False,
        ):
            self.update()
        if event.buttons() == Qt.MouseButton.NoButton and not self._cursor_timer.isActive():
            self._cursor_timer.start()
        if event.buttons() == Qt.MouseButton.NoButton and self._tools:
            self._hover_timer.start()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.initialized:
            return
        delta = event.angleDelta().y() / 120.0
        if delta == 0:
            return
        if self._vc.UpdateMouseScroll(Aspect_ScrollDelta(self._pos(event), delta)):
            self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.cursorPosition.emit(None)
        self._hover_timer.stop()
        for tool in list(self._tools):
            tool.leave(self)

    def keyPressEvent(self, event) -> None:
        for tool in reversed(self._tools):
            if tool.key_press(self, event):
                event.accept()
                return
        super().keyPressEvent(event)

    def _hover(self) -> None:
        if not self.initialized or self._drag_tool is not None:
            return
        for tool in list(self._tools):
            tool.hover(self, self._last_mouse)

    # ------------------------------------------------------------------ tools
    @property
    def tools(self) -> list[ViewerTool]:
        """Active tools (the last one gets input first)."""
        return list(self._tools)

    def add_tool(self, tool: ViewerTool) -> None:
        """Activate a tool."""
        if tool not in self._tools:
            self._tools.append(tool)
        self._update_selection_schemes()

    def remove_tool(self, tool: ViewerTool) -> None:
        """Deactivate a tool."""
        if tool in self._tools:
            self._tools.remove(tool)
        if self._drag_tool is tool:
            self._drag_tool = None
        self._update_selection_schemes()

    def _update_selection_schemes(self) -> None:
        """Clicks select parts unless a tool takes the clicks."""
        schemes = self._vc.ChangeMouseSelectionSchemes()
        if any(t.wants_clicks for t in self._tools):
            if self._saved_schemes is None:
                self._saved_schemes = {k: schemes.Find(k) for k in _DEFAULT_SCHEME_KEYS if schemes.IsBound(k)}
                schemes.Clear()
        elif self._saved_schemes is not None:
            for key, scheme in self._saved_schemes.items():
                schemes.Bind(key, scheme)
            self._saved_schemes = None

    def set_subshape_picking(self, enabled: bool, vertices: bool = True) -> None:
        """Pick vertices, edges and faces (measuring) instead of whole parts.

        Args:
            enabled: Pick sub-shapes (True) or whole parts (False).
            vertices: Also pick vertices (point measurements); off, clicks on a
                corner pick the edge or face there instead.
        """
        self._subshape_picking = enabled
        self._pick_vertices = vertices
        if self.initialized:
            for obj in self._objects:
                self._apply_picking(obj.ais)
            vertex_mode = AIS_Shape.SelectionMode(TopAbs_VERTEX)
            for ais in self._pickable_overlays.values():
                if vertices:
                    self._display.Context.Activate(ais, vertex_mode, False)
                else:
                    self._display.Context.Deactivate(ais, vertex_mode)
            self._display.Context.ClearDetected(False)
            self.redraw(full=False)

    def _apply_picking(self, ais) -> None:
        ctx = self._display.Context
        if self._subshape_picking:
            ctx.Deactivate(ais, 0)
            for kind in (TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE):
                if kind == TopAbs_VERTEX and not self._pick_vertices:
                    ctx.Deactivate(ais, AIS_Shape.SelectionMode(kind))
                else:
                    ctx.Activate(ais, AIS_Shape.SelectionMode(kind), False)
        else:
            for kind in (TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE):
                ctx.Deactivate(ais, AIS_Shape.SelectionMode(kind))
            ctx.Activate(ais, 0, False)

    def detect(self, pos: QPoint) -> Optional[Detection]:
        """What is under a widget position: object, sub-shape and 3D point."""
        if not self.initialized:
            return None
        ratio = self.devicePixelRatioF()
        x, y = int(pos.x() * ratio), int(pos.y() * ratio)
        ctx, view = self._display.Context, self._display.View
        ctx.MoveTo(x, y, view, False)
        if not ctx.HasDetected():
            return None
        io = ctx.DetectedInteractive()
        if self._is_view_cube(io):
            return None
        key = hash(io)
        obj = self._by_hash.get(key)
        overlay = self._pickable_overlays.get(key)
        if obj is None and overlay is None:
            return None
        sub = ctx.DetectedShape() if ctx.HasDetectedShape() else None
        if sub is not None and obj is not None and any(obj.offset):
            sub = sub.Moved(_location(obj.offset))  # detected shapes ignore the object's placement
        pnt = gp_Pnt()
        point = None
        if self._vc.PickPoint(pnt, ctx, view, Graphic3d_Vec2i(x, y), False):
            point = (pnt.X(), pnt.Y(), pnt.Z())
        return Detection(obj=obj, overlay=overlay, sub=sub, point=point)

    def project(self, point) -> Optional[QPointF]:
        """Widget position of a 3D point (mm)."""
        if not self.initialized:
            return None
        xp, yp = self._display.View.Convert(float(point[0]), float(point[1]), float(point[2]))
        ratio = self.devicePixelRatioF()
        return QPointF(xp / ratio, yp / ratio)

    def ray(self, pos: QPoint) -> Optional[tuple[tuple[float, float, float], tuple[float, float, float]]]:
        """Viewing ray (origin, unit direction) through a widget position."""
        if not self.initialized:
            return None
        ratio = self.devicePixelRatioF()
        x, y, z, dx, dy, dz = self._display.View.ConvertWithProj(int(pos.x() * ratio), int(pos.y() * ratio))
        return (x, y, z), (dx, dy, dz)

    def view_direction(self) -> tuple[float, float, float]:
        """Unit vector from the eye towards the scene."""
        cam = self._display.View.Camera()
        d = cam.Direction()
        return (d.X(), d.Y(), d.Z())

    def pixel_size(self, point) -> float:
        """Approximate size in mm of one screen pixel at a 3D point."""
        p0 = self.project(point)
        if p0 is None:
            return 1.0
        ray0 = self.ray(QPoint(int(p0.x()), int(p0.y())))
        ray1 = self.ray(QPoint(int(p0.x()) + 20, int(p0.y())))
        if ray0 is None or ray1 is None:
            return 1.0
        import numpy as np

        return float(np.linalg.norm(np.subtract(ray1[0], ray0[0]))) / 20.0 or 1.0

    # ------------------------------------------------------------------ overlays
    def add_overlay(
        self, ais, pickable: bool = False, topmost: bool = True, clip: bool = False, redraw: bool = True
    ) -> None:
        """Show a helper object (labels, markers, section outlines).

        Overlays are drawn on top of the model unless ``topmost`` is False, are not
        selectable unless ``pickable`` (then their vertices and edges can be picked
        by tools), and ignore section planes unless ``clip``.
        """

        def do() -> None:
            ctx = self._display.Context
            key = hash(ais)
            self._overlays[key] = ais
            ctx.Display(ais, False)
            if topmost:
                ctx.SetZLayer(ais, Graphic3d_ZLayerId_Topmost)
            ctx.Deactivate(ais)
            if pickable:
                self._pickable_overlays[key] = ais
                if self._pick_vertices:
                    ctx.Activate(ais, AIS_Shape.SelectionMode(TopAbs_VERTEX), False)
                ctx.Activate(ais, AIS_Shape.SelectionMode(TopAbs_EDGE), False)
            if clip:
                self._set_object_clip_planes(ais)
            if redraw:
                self.redraw()

        self._run_when_ready(do)

    def remove_overlay(self, ais) -> None:
        """Remove a helper object."""
        key = hash(ais)
        self._overlays.pop(key, None)
        self._pickable_overlays.pop(key, None)
        if self.initialized:
            self._display.Context.Remove(ais, False)
            self.redraw()

    def set_overlay_visible(self, ais, visible: bool) -> None:
        """Hide or show a helper object without deleting it."""
        key = hash(ais)
        if not self.initialized or key not in self._overlays:
            return
        ctx = self._display.Context
        if visible:
            ctx.Display(ais, False)
            ctx.Deactivate(ais)
            if key in self._pickable_overlays:
                if self._pick_vertices:
                    ctx.Activate(ais, AIS_Shape.SelectionMode(TopAbs_VERTEX), False)
                ctx.Activate(ais, AIS_Shape.SelectionMode(TopAbs_EDGE), False)
        else:
            ctx.Erase(ais, False)
        self.redraw()

    def update_overlay(self, ais) -> None:
        """Redraw a helper object after changing it."""
        if self.initialized and hash(ais) in self._overlays:
            self._display.Context.Redisplay(ais, False, True)
            self.redraw()

    # ------------------------------------------------------------------ section planes
    def set_clip_planes(self, planes: list) -> None:
        """Clip all model objects with these Graphic3d_ClipPlane objects."""
        self._clip_planes = list(planes)
        if self.initialized:
            for obj in self._objects:
                self._set_object_clip_planes(obj.ais)
            self.redraw()

    def _set_object_clip_planes(self, ais, planes: Optional[list] = None) -> None:
        seq = Graphic3d_SequenceOfHClipPlane()
        for plane in self._clip_planes if planes is None else planes:
            seq.Append(plane)
        ais.SetClipPlanes(seq)

    def clip_overlay(self, ais, planes: list) -> None:
        """Clip a helper object with some of the section planes (no redraw)."""
        self._run_when_ready(lambda: self._set_object_clip_planes(ais, planes))

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            add = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self.filesDropped.emit(paths, add)
            event.acceptProposedAction()

    # ------------------------------------------------------------------ picking
    def pick_point(self, pos: QPoint) -> Optional[gp_Pnt]:
        """3D point of the model surface under a widget position, or None."""
        if not self.initialized:
            return None
        ratio = self.devicePixelRatioF()
        x, y = int(pos.x() * ratio), int(pos.y() * ratio)
        ctx, view = self._display.Context, self._display.View
        ctx.MoveTo(x, y, view, False)
        if ctx.HasDetected() and self._is_view_cube(ctx.DetectedInteractive()):
            return None
        pnt = gp_Pnt()
        if self._vc.PickPoint(pnt, ctx, view, Graphic3d_Vec2i(x, y), False):
            return pnt
        return None

    @staticmethod
    def _is_view_cube(obj) -> bool:
        """True if an interactive object is the view cube."""
        try:
            return obj is not None and obj.DynamicType().Name() == "AIS_ViewCube"
        except Exception:  # pragma: no cover
            return False

    def _update_cursor_position(self) -> None:
        pnt = self.pick_point(self._last_mouse)
        self.cursorPosition.emit(None if pnt is None else (pnt.X(), pnt.Y(), pnt.Z()))

    def set_rotation_center(self, pnt: gp_Pnt) -> None:
        """Move the camera target to ``pnt`` (keeps the viewing direction)."""
        camera = self._display.View.Camera()
        center = camera.Center()
        shift = gp_Vec(center, pnt)
        camera.SetEyeAndCenter(camera.Eye().Translated(shift), pnt)
        self._display.View.Invalidate()
        self.update()

    # ------------------------------------------------------------------ settings
    def set_mouse_preset(self, preset: str) -> None:
        """Change the mouse button mapping (key of :data:`MOUSE_PRESETS`)."""
        if preset not in MOUSE_PRESETS:
            preset = "left_rotate"
        self._mouse_preset = preset
        if self.initialized:
            self._apply_mouse_preset()

    def _apply_mouse_preset(self) -> None:
        gestures = self._vc.ChangeMouseGestureMap()
        gestures.Clear()
        for key, gesture in MOUSE_PRESETS[self._mouse_preset][1].items():
            gestures.Bind(key, gesture)

    def set_dark_background(self, dark: bool) -> None:
        """Use the dark or light background gradient (and matching edge lines)."""
        changed = dark != self._dark
        self._dark = dark
        if self.initialized:
            self._apply_background()
            if changed:
                self._restyle_objects()
            self.redraw()

    def _restyle_objects(self) -> None:
        """Re-apply the display mode, which also sets the edge colour for the theme."""
        for obj in self._objects:
            self._apply_display_mode(obj)
            if not self._suspended:
                self._display.Context.Redisplay(obj.ais, False)

    def _apply_background(self) -> None:
        from oko3d.ui.theme import hex_to_rgb
        from oko3d.ui.theme.tokens import DARK, LIGHT

        tokens = DARK if self._dark else LIGHT
        top, bottom = hex_to_rgb(tokens.viewport_top), hex_to_rgb(tokens.viewport_bottom)
        self._display.View.SetBgGradientColors(
            qcolor_to_occ(top), qcolor_to_occ(bottom), Aspect_GFM_VER, False
        )
        self._apply_highlight_colors()
        if self._view_cube is not None:
            box = (0.30, 0.34, 0.41) if self._dark else (0.97, 0.98, 0.99)
            text = hex_to_rgb(tokens.text)
            self._view_cube.SetBoxColor(qcolor_to_occ(box))
            self._view_cube.SetTextColor(qcolor_to_occ(text))
            self._apply_axis_label_color(hex_to_rgb(tokens.text2))
            self._display.Context.Redisplay(self._view_cube, False)

    def _apply_axis_label_color(self, rgb) -> None:
        """X/Y/Z letters next to the view cube in a colour readable on the background."""
        from OCC.Core.Prs3d import (
            Prs3d_DatumAspect,
            Prs3d_DatumParts_XAxis,
            Prs3d_DatumParts_YAxis,
            Prs3d_DatumParts_ZAxis,
        )

        drawer = self._view_cube.Attributes()
        aspect = drawer.DatumAspect()
        if aspect is None:
            aspect = Prs3d_DatumAspect()
            drawer.SetDatumAspect(aspect)
        for part in (Prs3d_DatumParts_XAxis, Prs3d_DatumParts_YAxis, Prs3d_DatumParts_ZAxis):
            text = aspect.TextAspect(part)
            if text is not None:
                text.SetColor(qcolor_to_occ(rgb))

    def _apply_highlight_colors(self) -> None:
        """Selected parts in the accent colour, hovered parts in a lighter tint."""
        from oko3d.ui.theme import hex_to_rgb
        from oko3d.ui.theme.tokens import DARK, LIGHT

        tokens = DARK if self._dark else LIGHT
        ctx = self._display.Context
        ctx.HighlightStyle(Prs3d_TypeOfHighlight_Selected).SetColor(
            qcolor_to_occ(hex_to_rgb(tokens.selection))
        )
        hover = (0.55, 0.85, 0.95) if self._dark else (0.45, 0.78, 0.9)
        ctx.HighlightStyle(Prs3d_TypeOfHighlight_Dynamic).SetColor(qcolor_to_occ(hover))

    # ------------------------------------------------------------------ scene content
    @property
    def objects(self) -> list[SceneObject]:
        """All displayed scene objects."""
        return list(self._objects)

    def add_document(self, document: ModelDocument, fit: bool = True) -> None:
        """Display all geometry of a document."""
        self._run_when_ready(lambda: self._add_document(document, fit))

    def _add_document(self, document: ModelDocument, fit: bool) -> None:
        ctx = self._display.Context
        default = DEFAULT_COLORS[document.kind]
        if document.kind == ModelKind.DRAWING and self._dark:
            default = (0.9, 0.9, 0.9)
        for node in document.leaf_nodes():
            ais = AIS_ColoredShape(node.shape)
            color = node.color or default
            if document.kind == ModelKind.DRAWING:
                ais.SetWidth(1.5)
            else:
                ais.SetMaterial(Graphic3d_MaterialAspect(Graphic3d_NameOfMaterial_Satin))
            ais.SetColor(qcolor_to_occ(color))
            if node.face_colors:
                self._apply_face_colors(ais, node)
            obj = SceneObject(node=node, document=document, ais=ais, base_color=color)
            self._objects.append(obj)
            self._by_hash[hash(ais)] = obj
            self._apply_display_mode(obj)
            if not self._suspended:
                ctx.Display(ais, False)
            if self._clip_planes:
                self._set_object_clip_planes(ais)
            if self._subshape_picking:
                self._apply_picking(ais)
        if fit:
            self.fit_all()
        self.redraw()

    @staticmethod
    def _apply_face_colors(ais: AIS_ColoredShape, node: ModelNode) -> None:
        fmap = TopTools_IndexedMapOfShape()
        topexp.MapShapes(node.shape, TopAbs_FACE, fmap)
        for index, rgb in node.face_colors.items():
            if 1 <= index <= fmap.Size():
                ais.SetCustomColor(fmap.FindKey(index), qcolor_to_occ(rgb))

    def remove_all(self) -> None:
        """Remove all model objects (the view cube stays)."""
        if not self.initialized:
            self._pending.clear()
            return
        ctx = self._display.Context
        for obj in self._objects:
            ctx.Remove(obj.ais, False)
        self._objects.clear()
        self._by_hash.clear()
        self.redraw()

    # ------------------------------------------------------------------ selection
    def _check_selection(self) -> None:
        """Emit selectionChanged if clicking in the view changed the selection."""
        keys = self._current_selection_keys()
        if keys != self._selection_keys:
            self._selection_keys = keys
            self.selectionChanged.emit([self._by_hash[k] for k in keys])

    def _current_selection_keys(self) -> list[int]:
        ctx = self._display.Context
        keys: list[int] = []
        ctx.InitSelected()
        while ctx.MoreSelected():
            key = hash(ctx.SelectedInteractive())
            if key in self._by_hash and key not in keys:
                keys.append(key)
            ctx.NextSelected()
        return keys

    def object_at(self, pos: QPoint) -> Optional[SceneObject]:
        """The scene object under a widget position, or None."""
        if not self.initialized:
            return None
        ratio = self.devicePixelRatioF()
        ctx = self._display.Context
        ctx.MoveTo(int(pos.x() * ratio), int(pos.y() * ratio), self._display.View, False)
        if not ctx.HasDetected():
            return None
        return self._by_hash.get(hash(ctx.DetectedInteractive()))

    def _right_click(self, pos: QPoint, global_pos: QPoint) -> None:
        obj = self.object_at(pos)
        if obj is not None and obj not in self.selected_objects():
            self.select_objects([obj])
            self.selectionChanged.emit([obj])
        self.contextMenuRequested.emit(global_pos)

    def selected_objects(self) -> list[SceneObject]:
        """Objects currently selected (highlighted)."""
        if not self.initialized:
            return []
        return [self._by_hash[k] for k in self._current_selection_keys()]

    def select_objects(self, objects: list[SceneObject]) -> None:
        """Select (highlight) exactly these objects. Does not emit selectionChanged."""
        if not self.initialized:
            return
        ctx = self._display.Context
        ctx.ClearSelected(False)
        for obj in objects:
            if obj.visible:
                ctx.AddOrRemoveSelected(obj.ais, False)
        self._selection_keys = self._current_selection_keys()
        self.redraw()

    # ------------------------------------------------------------------ object appearance
    def set_visible(self, objects: list[SceneObject], visible: bool) -> None:
        """Show or hide objects."""
        if not self.initialized:
            return
        ctx = self._display.Context
        for obj in objects:
            if obj.visible == visible:
                continue
            obj.visible = visible
            if self._suspended:
                continue
            if visible:
                ctx.Display(obj.ais, False)
            else:
                ctx.Erase(obj.ais, False)
        self._selection_keys = self._current_selection_keys()
        self.redraw()

    @property
    def suspended(self) -> bool:
        """True while the model objects are hidden by :meth:`suspend_objects`."""
        return self._suspended

    def suspend_objects(self) -> None:
        """Hide all model objects (their visibility state is kept), e.g. for a colour map."""
        if self._suspended:
            return
        self._suspended = True
        if not self.initialized:
            return
        ctx = self._display.Context
        ctx.ClearDetected(False)
        for obj in self._objects:
            if obj.visible:
                ctx.Erase(obj.ais, False)
        self.redraw()

    def resume_objects(self) -> None:
        """Show the model objects again after :meth:`suspend_objects`."""
        if not self._suspended:
            return
        self._suspended = False
        if not self.initialized:
            return
        ctx = self._display.Context
        for obj in self._objects:
            if obj.visible:
                ctx.Display(obj.ais, False)
                self._apply_display_mode(obj)
                if self._subshape_picking:
                    self._apply_picking(obj.ais)
        self.redraw()

    def set_color(self, objects: list[SceneObject], rgb: Optional[RGB]) -> None:
        """Give objects a user colour (``None`` restores the colour from the file)."""
        for obj in objects:
            obj.color_override = rgb
            self._refresh_object(obj)
        self.redraw()

    def set_transparent(self, objects: list[SceneObject], transparent: bool) -> None:
        """Draw objects transparent (independent of the display mode)."""
        for obj in objects:
            obj.transparent = transparent
            self._refresh_object(obj)
        self.redraw()

    def replace_shape(self, obj: SceneObject, shape) -> None:
        """Show a new shape for an object (e.g. after changing mesh units)."""
        obj.ais.SetShape(shape)
        self._refresh_object(obj)

    def _refresh_object(self, obj: SceneObject) -> None:
        """Re-apply colour, face colours, display mode and transparency."""
        ais = obj.ais
        ais.ClearCustomAspects()
        ais.SetColor(qcolor_to_occ(obj.color_override or obj.base_color))
        if obj.color_override is None and obj.node.face_colors:
            self._apply_face_colors(ais, obj.node)
        if self.initialized:
            self._apply_display_mode(obj)
            if obj.visible and not self._suspended:
                self._display.Context.Redisplay(ais, False, True)

    # ------------------------------------------------------------------ exploded view
    def set_object_offsets(self, offsets: dict[int, tuple[float, float, float]]) -> None:
        """Move objects for the exploded view: ``id(SceneObject)`` -> displacement (mm).

        Objects not in the dictionary go back to their original place.
        """
        changed = False
        if self.initialized:
            # the hover highlight would stay behind at the old place
            self._display.Context.ClearDetected(False)
        for obj in self._objects:
            new = tuple(float(v) for v in offsets.get(id(obj), (0.0, 0.0, 0.0)))
            if new == obj.offset:
                continue
            obj.offset = new
            changed = True
            if self.initialized:
                ctx = self._display.Context
                if any(new):
                    ctx.SetLocation(obj.ais, _location(new))
                else:
                    ctx.ResetLocation(obj.ais)
        if changed:
            self.redraw()

    def placed_shape(self, obj: SceneObject):
        """The object's shape where it is shown (moved by the exploded view)."""
        shape = obj.node.shape
        if shape is None or not any(obj.offset):
            return shape
        return shape.Moved(_location(obj.offset))

    # ------------------------------------------------------------------ camera
    def camera_state(self) -> dict:
        """Camera position as plain values (for saved views)."""
        if not self.initialized:
            return {}
        cam = self._display.View.Camera()
        eye, centre, up = cam.Eye(), cam.Center(), cam.Up()
        return {
            "eye": [eye.X(), eye.Y(), eye.Z()],
            "center": [centre.X(), centre.Y(), centre.Z()],
            "up": [up.X(), up.Y(), up.Z()],
            "scale": cam.Scale(),
            "projection": self.projection(),
        }

    def set_camera_state(self, state: dict) -> None:
        """Restore a camera saved with :meth:`camera_state`."""
        if not state:
            return

        def do() -> None:
            from OCC.Core.gp import gp_Dir

            cam = self._display.View.Camera()
            cam.SetProjectionType(
                Graphic3d_Camera.Projection_Perspective
                if state.get("projection") == "perspective"
                else Graphic3d_Camera.Projection_Orthographic
            )
            cam.SetEyeAndCenter(gp_Pnt(*state["eye"]), gp_Pnt(*state["center"]))
            cam.SetUp(gp_Dir(*state["up"]))
            cam.SetScale(float(state["scale"]))
            self._display.View.Invalidate()
            self.update()

        self._run_when_ready(do)

    # ------------------------------------------------------------------ view commands
    def fit_all(self) -> None:
        """Zoom so that the whole model is visible."""

        def do() -> None:
            view = self._display.View
            # Hide the view cube from the fit computation.
            view.FitAll(0.08, False)
            view.ZFitAll()
            self.redraw()

        self._run_when_ready(do)

    def fit_objects(self, objects: list[SceneObject]) -> None:
        """Zoom to the given objects (falls back to fit all when the list is empty)."""
        visible = [o for o in objects if o.visible]
        if not visible:
            self.fit_all()
            return

        def do() -> None:
            box = Bnd_Box()
            for obj in visible:
                brepbndlib.Add(obj.node.shape, box, True)
            if box.IsVoid():
                return
            view = self._display.View
            view.FitAll(box, 0.1, False)
            view.ZFitAll()
            self.redraw()

        self._run_when_ready(do)

    def fit_box(self, lo, hi, margin: float = 0.3) -> None:
        """Zoom to an axis-aligned box (mm)."""

        def do() -> None:
            box = Bnd_Box()
            box.Update(*map(float, lo), *map(float, hi))
            view = self._display.View
            view.FitAll(box, margin, False)
            view.ZFitAll()
            self.redraw()

        self._run_when_ready(do)

    def set_standard_view(self, name: str) -> None:
        """Look from one of :data:`STANDARD_VIEWS` and fit the model."""

        def do() -> None:
            self._display.View.SetProj(STANDARD_VIEWS[name])
            self.fit_all()

        self._run_when_ready(do)

    def set_projection(self, projection: str) -> None:
        """ "orthographic" or "perspective"."""

        def do() -> None:
            cam = self._display.View.Camera()
            cam.SetProjectionType(
                Graphic3d_Camera.Projection_Perspective
                if projection == "perspective"
                else Graphic3d_Camera.Projection_Orthographic
            )
            self._display.View.Invalidate()
            self.update()

        self._run_when_ready(do)

    def projection(self) -> str:
        """Current projection name."""
        if not self.initialized:
            return "orthographic"
        cam = self._display.View.Camera()
        return "perspective" if cam.IsOrthographic() is False else "orthographic"

    def set_display_mode(self, mode: str) -> None:
        """One of :data:`DISPLAY_MODES`."""
        self._display_mode = mode

        def do() -> None:
            for obj in self._objects:
                self._apply_display_mode(obj)
                self._display.Context.Redisplay(obj.ais, False)
            self.redraw()

        self._run_when_ready(do)

    def display_mode(self) -> str:
        """Current display mode."""
        return self._display_mode

    def _apply_display_mode(self, obj: SceneObject) -> None:
        ais = obj.ais
        ctx = self._display.Context
        if obj.document.kind == ModelKind.DRAWING:
            ctx.SetDisplayMode(ais, AIS_WireFrame, False)
            return
        mode = self._display_mode
        drawer = ais.Attributes()
        drawer.SetFaceBoundaryDraw(mode in ("shaded_edges", "transparent"))
        edge = (0.85, 0.85, 0.85) if self._dark else (0.12, 0.12, 0.12)
        drawer.SetFaceBoundaryAspect(Prs3d_LineAspect(qcolor_to_occ(edge), Aspect_TOL_SOLID, 1.0))
        if mode == "wireframe":
            ctx.SetDisplayMode(ais, AIS_WireFrame, False)
            ctx.SetTransparency(ais, 0.6 if obj.transparent else 0.0, False)
        else:
            ctx.SetDisplayMode(ais, AIS_Shaded, False)
            transparent = mode == "transparent" or obj.transparent
            ctx.SetTransparency(ais, 0.6 if transparent else 0.0, False)

    def capture(self, background: str = "view", hide_view_cube: bool = True) -> Optional[QImage]:
        """The current view as an image in device pixels (None before the view exists).

        Args:
            background: ``"view"`` (as on screen), ``"white"`` (for printing) or
                ``"transparent"`` (alpha channel; the view is rendered once on black
                and once on white, and the difference gives each pixel's opacity).
            hide_view_cube: Leave the view cube out of the picture.
        """
        if not self.initialized:
            return None
        ctx, view = self._display.Context, self._display.View
        cube = self._view_cube if hide_view_cube else None
        if cube is not None:
            ctx.Erase(cube, False)
        dark_edges = background == "white" and self._dark  # light edges vanish on paper
        if dark_edges:
            self._dark = False
            self._restyle_objects()
        try:
            if background == "transparent":
                on_black = self._dump((0.0, 0.0, 0.0))
                on_white = self._dump((1.0, 1.0, 1.0))
                image = _matte(on_black, on_white) if not on_black.isNull() else None
            elif background == "white":
                image = self._dump((1.0, 1.0, 1.0))
            else:
                image = self._dump(None)
        finally:
            if dark_edges:
                self._dark = True
                self._restyle_objects()
            self._apply_background()
            if cube is not None:
                ctx.Display(cube, False)
            view.Redraw()
        return None if image is None or image.isNull() else image

    def _dump(self, solid: Optional[RGB]) -> QImage:
        """Render the view (on a solid background colour if given) into a QImage."""
        import os
        import tempfile

        view = self._display.View
        if solid is not None:
            color = qcolor_to_occ(solid)
            view.SetBgGradientColors(color, color, Aspect_GFM_NONE, False)
            view.SetBackgroundColor(color)
        view.Redraw()
        fd, path = tempfile.mkstemp(prefix="oko3d_view_", suffix=".png")
        os.close(fd)
        try:
            image = QImage(path) if view.Dump(path) else QImage()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return image.convertToFormat(QImage.Format.Format_RGB32) if not image.isNull() else image

    def view_width_mm(self) -> Optional[float]:
        """Width of the visible area in model millimetres; None for a perspective view.

        Used for the scale note of printouts: in a perspective view, sizes on paper
        depend on the distance, so there is no single scale.
        """
        if not self.initialized or not self._display.View.Camera().IsOrthographic():
            return None
        size = self._display.View.Size()
        width = size[0] if isinstance(size, (tuple, list)) else float(size)
        return float(width) if width > 0 else None

    def screenshot(self, path: str) -> bool:
        """Save the current view as an image file."""
        if not self.initialized:
            return False
        self._display.View.Redraw()
        return bool(self._display.View.Dump(path))
