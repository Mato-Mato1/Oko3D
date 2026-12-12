"""M4 core tests: explode offsets and the sidecar file."""

from __future__ import annotations

import json

import numpy as np
import pytest

from cadviewer.core.explode import SPREAD, ExplodePlan, ExplodeState, key_from_str, key_to_str
from cadviewer.core.io.base import load_model
from cadviewer.core.measure import MeasureKind, Measurement
from cadviewer.core.section import SectionPlane, SectionState
from cadviewer.core.sidecar import (
    SUFFIX,
    Annotation,
    SavedView,
    SidecarData,
    fallback_path,
    find_sidecar,
    load_sidecar,
    save_sidecar,
    sidecar_path,
)


def _by_name(doc):
    return {n.name: n for n in doc.root.walk()}


@pytest.fixture(scope="module")
def assembly(source_data_dir):
    return load_model(source_data_dir / "assembly.step")


def test_explode_moves_parts_away_from_the_centre(assembly):
    plan = ExplodePlan.build([assembly])
    nodes = _by_name(assembly)
    offsets = plan.offsets(1.0)
    a = [offsets[k] for k in offsets if k[1] in {n.uid for n in nodes["Block_A"].leaves()}]
    b = [offsets[k] for k in offsets if k[1] in {n.uid for n in nodes["Block_B"].leaves()}]
    assert a and b
    # Block_A lies at x 0..40, Block_B at x 30..70: they move apart along x
    assert a[0][0] < 0 < b[0][0]
    # nothing moves at 0 %
    assert all(np.allclose(v, 0) for v in plan.offsets(0.0).values())
    # offsets scale linearly with the slider
    half = plan.offsets(0.5)
    for key, full in offsets.items():
        assert np.allclose(np.asarray(half[key]) * 2, full)


def test_explode_moves_the_pins_with_their_subassembly(assembly):
    plan = ExplodePlan.build([assembly])
    pins = [n for n in assembly.root.walk() if n.shape is not None and "Pin" in n.name]
    assert len(pins) == 2
    offsets = plan.offsets(1.0)
    p1, p2 = (np.asarray(offsets[(0, p.uid)]) for p in pins)
    # the sub-assembly sits above the blocks, so both pins move up; and apart from each other
    assert p1[2] > 0 and p2[2] > 0
    assert not np.allclose(p1, p2)


def test_manual_offset_is_added(assembly):
    plan = ExplodePlan.build([assembly])
    key = next(iter(plan.directions))
    offsets = plan.offsets(0.0, {key: (5.0, 0.0, 0.0)})
    assert offsets[key] == pytest.approx((5.0, 0.0, 0.0))
    assert SPREAD > 0


def test_explode_state_round_trip():
    state = ExplodeState(0.4, {(0, "abc:1"): (1.0, 2.0, 3.0)})
    data = json.loads(json.dumps(state.to_dict()))
    back = ExplodeState.from_dict(data)
    assert back.factor == pytest.approx(0.4)
    assert back.manual == {(0, "abc:1"): (1.0, 2.0, 3.0)}
    assert key_from_str(key_to_str((1, "x:y"))) == (1, "x:y")
    assert not ExplodeState().is_exploded and state.is_exploded


def _sample_data() -> SidecarData:
    note = Annotation(
        "note", text="Check this hole", points=[(1.0, 2.0, 3.0)], part="0:7", label_offset=(5, 0, 5)
    )
    arrow = Annotation("arrow", points=[(0, 0, 0), (10, 0, 0)])
    circle = Annotation("circle", points=[(0, 0, 20)], radius=4.0, normal=(0, 0, 1), visible=False)
    m = Measurement(
        MeasureKind.DISTANCE,
        "D1",
        {"distance": 5.0, "dx": 3, "dy": 4, "dz": 0},
        [(0, 0, 0), (3, 4, 0)],
        (1.5, 2, 0),
    )
    plane = SectionPlane.for_axis("z", 10.0)
    view = SavedView(
        name="Top cut",
        camera={
            "eye": [0, 0, 100],
            "center": [0, 0, 0],
            "up": [0, 1, 0],
            "scale": 50.0,
            "projection": "orthographic",
        },
        hidden=["0:3"],
        colors={"0:4": (1.0, 0.0, 0.0)},
        transparent=["0:5"],
        display_mode="wireframe",
        section=SectionState([plane]).to_dict(),
        explode=ExplodeState(0.5).to_dict(),
    )
    return SidecarData(annotations=[note, arrow, circle], measurements=[m], views=[view], mesh_units="cm")


def test_sidecar_round_trip(tmp_path):
    model = tmp_path / "part.step"
    model.write_bytes(b"model data")
    data = _sample_data()
    path = save_sidecar(model, data)
    assert path == sidecar_path(model) == tmp_path / ("part.step" + SUFFIX)
    assert model.read_bytes() == b"model data"  # the model is never touched
    back = load_sidecar(model)
    assert back is not None
    assert [a.kind for a in back.annotations] == ["note", "arrow", "circle"]
    assert back.annotations[0].text == "Check this hole"
    assert back.annotations[0].part == "0:7"
    assert back.annotations[2].visible is False
    assert back.annotations[2].radius == pytest.approx(4.0)
    assert back.measurements[0].values["distance"] == pytest.approx(5.0)
    assert back.measurements[0].uid == data.measurements[0].uid
    view = back.views[0]
    assert view.name == "Top cut" and view.hidden == ["0:3"] and view.display_mode == "wireframe"
    assert tuple(view.colors["0:4"]) == (1.0, 0.0, 0.0)
    assert SectionState.from_dict(view.section).planes[0].offset == pytest.approx(10.0)
    assert ExplodeState.from_dict(view.explode).factor == pytest.approx(0.5)
    assert back.mesh_units == "cm"


def test_empty_sidecar_is_removed(tmp_path):
    model = tmp_path / "part.stl"
    model.write_bytes(b"x")
    save_sidecar(model, _sample_data())
    assert sidecar_path(model).exists()
    assert save_sidecar(model, SidecarData()) is None
    assert not sidecar_path(model).exists()
    assert load_sidecar(model) is None


def test_step_and_stl_have_separate_sidecars(tmp_path):
    step, stl = tmp_path / "a.step", tmp_path / "a.stl"
    assert sidecar_path(step) != sidecar_path(stl)


def test_unreadable_sidecar_raises_value_error(tmp_path):
    model = tmp_path / "part.step"
    model.write_bytes(b"x")
    sidecar_path(model).write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sidecar(model)


def test_bad_entries_are_skipped(tmp_path):
    model = tmp_path / "part.step"
    model.write_bytes(b"x")
    d = _sample_data().to_dict()
    d["annotations"].append({"kind": "unknown thing"})
    d["views"].append("not a view")
    sidecar_path(model).write_text(json.dumps(d), encoding="utf-8")
    back = load_sidecar(model)
    assert len(back.annotations) == 3 and len(back.views) == 1
    assert back.skipped == 2


def test_read_only_folder_uses_fallback(tmp_path, monkeypatch):
    model = tmp_path / "part.step"
    model.write_bytes(b"x")
    fallback = tmp_path / "fallback"
    real_replace = __import__("os").replace

    def refuse(src, dst):
        if str(dst).startswith(str(tmp_path / "part.step")):
            raise PermissionError("read-only")
        return real_replace(src, dst)

    monkeypatch.setattr("cadviewer.core.sidecar.os.replace", refuse)
    path = save_sidecar(model, _sample_data(), fallback)
    assert path == fallback_path(model, fallback)
    monkeypatch.undo()
    assert find_sidecar(model, fallback) == path
    assert load_sidecar(model, fallback).annotations[0].text == "Check this hole"


def _legacy_copy(model, data):
    """Writes ``data`` as a sidecar of the program's earlier name (CAD Viewer)."""
    from cadviewer.core.sidecar import LEGACY_FORMAT, LEGACY_SUFFIX

    content = data.to_dict()
    content["format"] = LEGACY_FORMAT
    old = sidecar_path(model, LEGACY_SUFFIX)
    old.write_text(json.dumps(content), encoding="utf-8")
    return old


def test_new_sidecar_name():
    from pathlib import Path

    assert sidecar_path(Path("/x/part.step")).name == "part.step.oko3d.json"


def test_old_sidecar_is_read_and_saved_under_the_new_name(tmp_path):
    model = tmp_path / "part.step"
    model.write_bytes(b"x")
    old = _legacy_copy(model, _sample_data())
    old_text = old.read_text(encoding="utf-8")
    assert old.name == "part.step.cadview.json"
    back = load_sidecar(model)
    assert back is not None and back.annotations[0].text == "Check this hole"
    back.annotations[0].text = "Changed"
    path = save_sidecar(model, back)
    assert path == tmp_path / "part.step.oko3d.json"
    assert old.read_text(encoding="utf-8") == old_text  # the old file is kept unchanged
    assert find_sidecar(model) == path  # the new file wins from now on
    assert load_sidecar(model).annotations[0].text == "Changed"


def test_emptied_old_sidecar_does_not_come_back(tmp_path):
    model = tmp_path / "part.step"
    model.write_bytes(b"x")
    old = _legacy_copy(model, _sample_data())
    save_sidecar(model, SidecarData())  # the user deleted everything
    assert old.exists()
    back = load_sidecar(model)
    assert back is not None and back.is_empty
