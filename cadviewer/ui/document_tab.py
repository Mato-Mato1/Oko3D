"""One tab of the main window: a 3D view with one or more loaded models.

The tab owns everything that belongs to the models shown in it: measurements,
section planes, the exploded view, annotations and saved views. Measurements,
annotations and saved views are stored in the sidecar file of the tab's first
model (``<model file>.cadview.json``) and loaded again when it is reopened.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from cadviewer.core.bom import Material
from cadviewer.core.explode import ExplodeState, key_from_str, key_to_str
from cadviewer.core.io.mesh import set_mesh_units
from cadviewer.core.model import ModelDocument, ModelKind
from cadviewer.core.properties import NodeProperties
from cadviewer.core.section import SectionState
from cadviewer.core.sidecar import SavedView, SidecarData, load_sidecar, save_sidecar
from cadviewer.ui.annotations import AnnotationDragTool, AnnotationSet, AnnotationTool
from cadviewer.ui.explode import ExplodeManager
from cadviewer.ui.measure.measurement_set import MeasurementSet
from cadviewer.ui.measure.tool import MeasureTool
from cadviewer.ui.saved_views import SavedViewList
from cadviewer.ui.scene import NodeRef, Scene
from cadviewer.ui.section import FacePickTool, SectionManager
from cadviewer.ui.viewer import SceneObject, ViewerWidget

log = logging.getLogger(__name__)

#: Wait this long after the last change before writing the sidecar file (ms).
AUTOSAVE_DELAY = 800


def _ref_from_str(text: str) -> Optional[NodeRef]:
    try:
        doc, uid = key_from_str(text)
    except ValueError:
        return None
    return NodeRef(doc, uid)


class DocumentTab(QWidget):
    """A tab showing a scene of one or more models.

    Signals:
        documentsChanged: emitted after a model was added or removed.
        message: text for the status bar (sidecar loaded or saved, errors).
        viewRestored: a saved view was restored (the main window syncs its actions).
    """

    documentsChanged = Signal()
    message = Signal(str)
    viewRestored = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None, fallback_dir=None) -> None:
        super().__init__(parent)
        self.fallback_dir = fallback_dir
        self.viewer = ViewerWidget(self)
        self.scene = Scene(self.viewer, self)
        self.measurements = MeasurementSet(self.viewer, self)
        self.measure_tool = MeasureTool(self.viewer, self.measurements, self._part_properties, self)
        self.section = SectionManager(self.viewer, self)
        self.face_tool = FacePickTool(self.viewer, self)
        self.measure_tool.cap_picker = self.section.pick_cap
        self.scene.documentsChanged.connect(self.section.invalidate_bbox)
        self.explode = ExplodeManager(self.scene, self.viewer, self)
        self.annotations = AnnotationSet(self.viewer, self._part_offset, self)
        self.annotation_tool = AnnotationTool(self.viewer, self.annotations, self._part_key, self)
        self.annotation_drag = AnnotationDragTool(self.annotations)
        self.views = SavedViewList(self.capture_view, self.restore_view, self)
        self.explode.changed.connect(self._on_exploded)
        self.annotations.changed.connect(self._on_annotations_changed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewer)

        #: BOM material per part definition (``bom.part_id``)
        self.materials: dict[str, Material] = {}
        #: cached part volumes and sizes for the BOM (cleared when geometry changes)
        self.bom_cache: dict[str, Any] = {}
        #: last interference check of this tab and what is shown for a result
        self.interference_results = None
        self.interference_overlay: list = []
        self.interference_pair: list = []

        self._loading_sidecar = False
        self.sidecar_loaded = False
        self.sidecar_skipped = 0
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(AUTOSAVE_DELAY)
        self._autosave.timeout.connect(self.save_sidecar)
        for signal in (self.measurements.changed, self.annotations.changed, self.views.changed):
            signal.connect(self._schedule_save)

    @property
    def documents(self) -> list[ModelDocument]:
        """Models shown in this tab."""
        return self.scene.documents

    def add_document(self, document: ModelDocument) -> None:
        """Add a model to this tab's scene (the first model's sidecar is loaded)."""
        first = not self.documents
        self.scene.add_document(document)
        self.bom_cache.clear()
        self.interference_results = None
        self.documentsChanged.emit()
        if first:
            self.viewer.run_when_ready(self.load_sidecar)

    # ------------------------------------------------------------------ parts
    def _part_properties(self, obj: SceneObject) -> Optional[NodeProperties]:
        ref = self.scene.ref_for_object(obj)
        return self.scene.properties(ref) if ref is not None else None

    def _part_key(self, obj: Optional[SceneObject]) -> str:
        ref = self.scene.ref_for_object(obj) if obj is not None else None
        return key_to_str((ref.doc, ref.uid)) if ref is not None else ""

    def _part_offset(self, key: str) -> tuple[float, float, float]:
        ref = _ref_from_str(key)
        obj = self.scene.object_for_ref(ref) if ref is not None else None
        return obj.offset if obj is not None else (0.0, 0.0, 0.0)

    def _on_exploded(self) -> None:
        self.annotations.follow_parts()
        self.section.invalidate_bbox()

    def _on_annotations_changed(self) -> None:
        tools = self.viewer.tools
        if self.annotations.items and self.annotation_drag not in tools:
            self.viewer.add_tool(self.annotation_drag)
        elif not self.annotations.items and self.annotation_drag in tools:
            self.viewer.remove_tool(self.annotation_drag)

    def set_mesh_units(self, doc_index: int, unit: str) -> None:
        """Re-interpret a mesh file's coordinates in another unit."""
        set_mesh_units(self.documents[doc_index], unit)
        self.bom_cache.clear()
        self.interference_results = None
        self.scene.geometry_changed(doc_index)
        self.section.invalidate_bbox()
        if doc_index == 0:
            self._schedule_save()

    def set_materials(self, part_ids: list[str], material: Optional[Material]) -> None:
        """Set (or with ``None`` clear) the BOM material of parts; saved with the model."""
        for pid in part_ids:
            if material is None or not material.key:
                self.materials.pop(pid, None)
            else:
                self.materials[pid] = material
        if any(pid.startswith("0:") for pid in part_ids):
            self._schedule_save()

    # ------------------------------------------------------------------ saved views
    def capture_view(self, name: str) -> SavedView:
        """The current state of the tab as a saved view."""
        colors, transparent = {}, []
        for ref in self.scene.all_refs():
            obj = self.scene.object_for_ref(ref)
            if obj is None:
                continue
            if obj.color_override is not None:
                colors[str(ref)] = tuple(obj.color_override)
            if obj.transparent:
                transparent.append(str(ref))
        return SavedView(
            name=name,
            camera=self.viewer.camera_state(),
            hidden=[str(r) for r in self.scene.hidden_refs()],
            colors=colors,
            transparent=transparent,
            display_mode=self.viewer.display_mode(),
            section=SectionState(list(self.section.planes)).to_dict(),
            explode=self.explode.state.to_dict(),
        )

    def restore_view(self, view: SavedView) -> None:
        """Bring back a saved view (missing parts are ignored)."""
        known = set(self.scene.all_refs())
        hidden = {r for r in (_ref_from_str(t) for t in view.hidden) if r in known}
        self.scene.restore_visibility(hidden)
        objs = [o for o in (self.scene.object_for_ref(r) for r in known) if o is not None]
        self.viewer.set_color(objs, None)
        self.viewer.set_transparent(objs, False)
        for text, rgb in view.colors.items():
            ref = _ref_from_str(text)
            if ref in known:
                self.scene.set_color([ref], tuple(rgb))
        transparent = [r for r in (_ref_from_str(t) for t in view.transparent) if r in known]
        if transparent:
            self.scene.set_transparent(transparent, True)
        if view.display_mode:
            self.viewer.set_display_mode(view.display_mode)
        self.section.set_planes(SectionState.from_dict(view.section).planes)
        self.explode.set_state(ExplodeState.from_dict(view.explode))
        self.viewer.set_camera_state(view.camera)
        self.viewRestored.emit(view)

    # ------------------------------------------------------------------ sidecar file
    def _schedule_save(self) -> None:
        if not self._loading_sidecar and self.documents:
            self._autosave.start()

    def sidecar_data(self) -> SidecarData:
        """What would be written to the sidecar now."""
        doc = self.documents[0]
        mesh_units = ""
        if doc.kind == ModelKind.MESH and doc.source_units not in ("", "mm"):
            mesh_units = doc.source_units
        return SidecarData(
            annotations=[a for a in self.annotations.items if a.part.split(":")[0] in ("", "0")],
            measurements=list(self.measurements.items),
            views=list(self.views.items),
            mesh_units=mesh_units,
            materials={pid[2:]: m.to_dict() for pid, m in self.materials.items() if pid.startswith("0:")},
        )

    def save_sidecar(self) -> None:
        """Write the sidecar file of the first model now."""
        self._autosave.stop()
        if not self.documents or self._loading_sidecar:
            return
        doc = self.documents[0]
        try:
            path = save_sidecar(doc.path, self.sidecar_data(), self.fallback_dir)
        except OSError as exc:
            log.warning("Saving annotations failed: %s", exc)
            self.message.emit(self.tr("Could not save annotations and views: %1").replace("%1", str(exc)))
            return
        if path is not None:
            log.info("Saved %s", path)

    def load_sidecar(self) -> None:
        """Read the first model's sidecar and show its contents."""
        if self.sidecar_loaded or not self.documents:
            return
        self.sidecar_loaded = True
        doc = self.documents[0]
        try:
            data = load_sidecar(doc.path, self.fallback_dir)
        except ValueError as exc:
            log.warning("Cannot read sidecar of %s: %s", doc.path, exc)
            self.message.emit(
                self.tr("The saved annotations of this model could not be read: %1").replace("%1", str(exc))
            )
            return
        if data is None:
            return
        self._loading_sidecar = True
        try:
            if data.mesh_units and doc.kind == ModelKind.MESH:
                set_mesh_units(doc, data.mesh_units)
                self.scene.geometry_changed(0)
            self.measurements.restore(data.measurements)
            for a in data.annotations:
                self.annotations.add(a)
            self.views.set_items(data.views)
            for pid, value in data.materials.items():
                try:
                    self.materials["0:" + pid] = Material.from_dict(value)
                except (KeyError, TypeError, ValueError):
                    self.sidecar_skipped += 1
        finally:
            self._loading_sidecar = False
        self.sidecar_skipped += data.skipped
        parts = []
        if data.annotations:
            parts.append(self.tr("%n annotation(s)", "", len(data.annotations)))
        if data.measurements:
            parts.append(self.tr("%n measurement(s)", "", len(data.measurements)))
        if data.views:
            parts.append(self.tr("%n saved view(s)", "", len(data.views)))
        if parts:
            self.message.emit(self.tr("Loaded from the last session: %1").replace("%1", ", ".join(parts)))
        if data.skipped:
            log.warning("%d entries of the sidecar could not be read", data.skipped)
        log.info(
            "Loaded sidecar of %s: %d annotations, %d measurements, %d views",
            doc.path,
            len(data.annotations),
            len(data.measurements),
            len(data.views),
        )

    # ------------------------------------------------------------------ tab
    def title(self) -> str:
        """Tab title: the first file name, plus the number of further models."""
        if not self.documents:
            return self.tr("Loading…")
        name = self.documents[0].name
        if len(self.documents) > 1:
            name += f" (+{len(self.documents) - 1})"
        return name

    def tooltip(self) -> str:
        """Full paths of all models in the tab."""
        return "\n".join(str(d.path) for d in self.documents)

    def shutdown(self) -> None:
        """Save pending changes and release viewer resources before closing."""
        if self._autosave.isActive():
            self.save_sidecar()
        self.measure_tool.deactivate()
        self.annotation_tool.deactivate()
        self.face_tool.stop()
        # remove helper objects while the 3D context still exists
        for pres in self.measurements._presentations.values():
            pres.remove()
        self.annotations.remove_presentations()
        for ais in self.interference_overlay:
            self.viewer.remove_overlay(ais)
        self.interference_overlay = []
        self.section.shutdown()
        self.viewer.shutdown()
