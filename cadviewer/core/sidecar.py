"""The sidecar file ``<model file>.oko3d.json`` next to a model.

It keeps what the user added to a model (annotations, measurements, saved views,
the unit chosen for mesh files) so that it is there again when the model is
opened the next time. The model file itself is never modified.

The sidecar is named after the full file name, e.g. ``bracket.step.oko3d.json``,
so that ``bracket.step`` and ``bracket.stl`` in the same folder do not share one.
If the model's folder is read-only, the file goes to a fallback folder in the
user's application data instead.

Sidecars written before the program was renamed (``<model file>.cadview.json``) are
still read when no new one exists. The next save writes the new name; the old file
is left untouched.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from cadviewer.app_info import APP_ID, LEGACY_SIDECAR_SUFFIX, SIDECAR_SUFFIX
from cadviewer.core.measure import Measurement

log = logging.getLogger(__name__)

SUFFIX = SIDECAR_SUFFIX
FORMAT = f"{APP_ID}-sidecar"
#: Suffix and format tag of sidecars written under the program's earlier name.
LEGACY_SUFFIX = LEGACY_SIDECAR_SUFFIX
LEGACY_FORMAT = "cadviewer-sidecar"
FORMAT_VERSION = 1

ANNOTATION_KINDS = ("note", "arrow", "circle", "highlight")


def _vec(v: Any) -> tuple[float, float, float]:
    return (float(v[0]), float(v[1]), float(v[2]))


@dataclass
class Annotation:
    """A note, arrow or markup attached to the model.

    Points are stored in the coordinates of the part they are attached to (its
    original, not exploded position), so the annotation moves with the part.

    Attributes:
        kind: "note" (text bubble with leader line), "arrow", "circle" or
            "highlight" (filled translucent disc).
        text: Note text (optional for arrows and markup).
        points: note: [anchor]; arrow: [tail, head]; circle/highlight: [centre].
        part: "doc:uid" of the part the first point lies on, or "" (fixed in space).
        label_offset: Note label position relative to the anchor (mm).
        radius: Circle and highlight radius (mm).
        normal: Circle and highlight plane normal (the viewing direction when drawn).
        color: RGB 0..1.
        visible: Shown in the 3D view.
        uid: Unique id.
    """

    kind: str
    text: str = ""
    points: list[tuple[float, float, float]] = field(default_factory=list)
    part: str = ""
    label_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    radius: float = 0.0
    normal: tuple[float, float, float] = (0.0, 0.0, 1.0)
    color: tuple[float, float, float] = (0.95, 0.75, 0.1)
    visible: bool = True
    uid: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {
            "uid": self.uid,
            "kind": self.kind,
            "text": self.text,
            "points": [list(p) for p in self.points],
            "part": self.part,
            "label_offset": list(self.label_offset),
            "radius": self.radius,
            "normal": list(self.normal),
            "color": list(self.color),
            "visible": self.visible,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Annotation":
        """Inverse of :meth:`to_dict`."""
        kind = str(data.get("kind", "note"))
        if kind not in ANNOTATION_KINDS:
            raise ValueError(f"unknown annotation kind {kind!r}")
        return cls(
            kind=kind,
            text=str(data.get("text", "")),
            points=[_vec(p) for p in data.get("points", [])],
            part=str(data.get("part", "")),
            label_offset=_vec(data.get("label_offset", (0, 0, 0))),
            radius=float(data.get("radius", 0.0)),
            normal=_vec(data.get("normal", (0, 0, 1))),
            color=_vec(data.get("color", (0.95, 0.75, 0.1))),
            visible=bool(data.get("visible", True)),
            uid=str(data.get("uid") or uuid.uuid4().hex),
        )


@dataclass
class SavedView:
    """A named view: camera, visibility, colours, section planes and exploded state.

    Attributes:
        name: Shown in the Saved Views list.
        camera: Camera values (see ``ViewerWidget.camera_state``).
        hidden: "doc:uid" of nodes whose own checkbox is off.
        colors: "doc:uid" -> RGB of parts with a user colour.
        transparent: "doc:uid" of transparent parts.
        display_mode: Display mode name.
        section: Section planes (``SectionState.to_dict``).
        explode: Exploded state (``ExplodeState.to_dict``).
        uid: Unique id.
    """

    name: str
    camera: dict[str, Any] = field(default_factory=dict)
    hidden: list[str] = field(default_factory=list)
    colors: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    transparent: list[str] = field(default_factory=list)
    display_mode: str = ""
    section: dict[str, Any] = field(default_factory=dict)
    explode: dict[str, Any] = field(default_factory=dict)
    uid: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {
            "uid": self.uid,
            "name": self.name,
            "camera": self.camera,
            "hidden": list(self.hidden),
            "colors": {k: list(v) for k, v in self.colors.items()},
            "transparent": list(self.transparent),
            "display_mode": self.display_mode,
            "section": self.section,
            "explode": self.explode,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SavedView":
        """Inverse of :meth:`to_dict`."""
        return cls(
            name=str(data.get("name", "View")),
            camera=dict(data.get("camera") or {}),
            hidden=[str(x) for x in data.get("hidden", [])],
            colors={str(k): _vec(v) for k, v in (data.get("colors") or {}).items()},
            transparent=[str(x) for x in data.get("transparent", [])],
            display_mode=str(data.get("display_mode", "")),
            section=dict(data.get("section") or {}),
            explode=dict(data.get("explode") or {}),
            uid=str(data.get("uid") or uuid.uuid4().hex),
        )


@dataclass
class SidecarData:
    """Everything stored for one model.

    Attributes:
        model: File name of the model (for information).
        annotations, measurements, views: The user's additions.
        mesh_units: Unit chosen for a mesh file ("" = millimetres, the default).
        materials: BOM material per part definition: part id (without the document
            index) -> {"key": material key, "density": g/cm³}.
        skipped: Number of entries that could not be read (damaged or newer file).
    """

    model: str = ""
    annotations: list[Annotation] = field(default_factory=list)
    measurements: list[Measurement] = field(default_factory=list)
    views: list[SavedView] = field(default_factory=list)
    mesh_units: str = ""
    materials: dict[str, dict[str, Any]] = field(default_factory=dict)
    skipped: int = 0

    @property
    def is_empty(self) -> bool:
        """True if there is nothing worth saving."""
        return not (self.annotations or self.measurements or self.views or self.mesh_units or self.materials)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "model": self.model,
            "mesh_units": self.mesh_units,
            "annotations": [a.to_dict() for a in self.annotations],
            "measurements": [m.to_dict() for m in self.measurements],
            "views": [v.to_dict() for v in self.views],
            "materials": dict(self.materials),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SidecarData":
        """Read a sidecar dictionary; damaged entries are skipped and counted."""
        if data.get("format") not in (FORMAT, LEGACY_FORMAT):
            raise ValueError("not a sidecar file of this program")
        result = cls(model=str(data.get("model", "")), mesh_units=str(data.get("mesh_units", "")))
        materials = data.get("materials") or {}
        if isinstance(materials, dict):
            for part, value in materials.items():
                if isinstance(value, dict) and "key" in value:
                    result.materials[str(part)] = {
                        "key": str(value["key"]),
                        "density": float(value.get("density", 0.0) or 0.0),
                    }
                else:
                    result.skipped += 1
        for key, target, reader in (
            ("annotations", result.annotations, Annotation.from_dict),
            ("measurements", result.measurements, Measurement.from_dict),
            ("views", result.views, SavedView.from_dict),
        ):
            for item in data.get(key) or []:
                try:
                    target.append(reader(item))
                except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                    result.skipped += 1
        return result


def sidecar_path(model_path: Path, suffix: str = SUFFIX) -> Path:
    """``<folder>/<file name>.oko3d.json``."""
    return model_path.with_name(model_path.name + suffix)


def fallback_path(model_path: Path, fallback_dir: Path, suffix: str = SUFFIX) -> Path:
    """Sidecar location in the app-data folder for models in read-only folders."""
    digest = hashlib.sha1(str(model_path.resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return fallback_dir / f"{model_path.name}.{digest}{suffix}"


def _candidates(model_path: Path, fallback_dir: Optional[Path], suffix: str) -> list[Path]:
    paths = [sidecar_path(model_path, suffix)]
    if fallback_dir is not None:
        paths.append(fallback_path(model_path, fallback_dir, suffix))
    return paths


def legacy_sidecars(model_path: Path, fallback_dir: Optional[Path] = None) -> list[Path]:
    """Existing sidecars written under the program's earlier name (``.cadview.json``)."""
    return [p for p in _candidates(model_path, fallback_dir, LEGACY_SUFFIX) if p.is_file()]


def find_sidecar(model_path: Path, fallback_dir: Optional[Path] = None) -> Optional[Path]:
    """The existing sidecar of a model: next to it, else in the fallback folder.

    A sidecar with the current name wins; an old ``.cadview.json`` is used only
    when there is none.
    """
    for suffix in (SUFFIX, LEGACY_SUFFIX):
        found = next((p for p in _candidates(model_path, fallback_dir, suffix) if p.is_file()), None)
        if found is not None:
            return found
    return None


def load_sidecar(model_path: Path, fallback_dir: Optional[Path] = None) -> Optional[SidecarData]:
    """Read the sidecar of a model (None if there is none).

    Raises:
        ValueError: The file exists but cannot be read.
    """
    path = find_sidecar(model_path, fallback_dir)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: unexpected content")
    return SidecarData.from_dict(data)


def save_sidecar(model_path: Path, data: SidecarData, fallback_dir: Optional[Path] = None) -> Optional[Path]:
    """Write (or, when empty, delete) the sidecar. Returns the path written.

    The file is written to a temporary file first and then renamed, so a crash
    never leaves a half-written sidecar. If the model's folder is not writable,
    the fallback folder is used.
    """
    data.model = model_path.name
    targets = _candidates(model_path, fallback_dir, SUFFIX)
    # An old-name sidecar is never changed or deleted. If one exists, even an empty
    # result is written under the new name, so that the old content does not come
    # back the next time the model is opened.
    if data.is_empty and not legacy_sidecars(model_path, fallback_dir):
        for target in targets:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                log.debug("Could not delete %s", target, exc_info=True)
        return None
    text = json.dumps(data.to_dict(), indent=2, ensure_ascii=False)
    last_error: Optional[Exception] = None
    for target in targets:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, target)
        except OSError as exc:
            last_error = exc
            log.info("Cannot write sidecar %s (%s)", target, exc)
            continue
        if target != targets[0]:
            try:  # an outdated copy next to the model would win when loading
                targets[0].unlink(missing_ok=True)
            except OSError:
                pass
        return target
    raise OSError(f"cannot save {targets[0].name}: {last_error}")
