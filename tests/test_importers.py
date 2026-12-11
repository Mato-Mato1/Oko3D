"""Tests for the file importers and the background import worker."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cadviewer.core import geometry
from cadviewer.core.io import (
    ModelImportError,
    UnsupportedFormatError,
    is_supported,
    load_model,
    supported_extensions,
)
from cadviewer.core.io.worker import ImportJob, JobState
from cadviewer.core.model import ModelKind, NodeKind


def _bbox(doc):
    return geometry.bounding_box((n.shape for n in doc.leaf_nodes()), use_triangulation=False)


def _close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_supported_extensions_cover_required_formats():
    exts = set(supported_extensions())
    for ext in [
        ".step",
        ".stp",
        ".iges",
        ".igs",
        ".brep",
        ".stl",
        ".obj",
        ".ply",
        ".3mf",
        ".gltf",
        ".glb",
        ".off",
        ".dxf",
    ]:
        assert ext in exts, ext
    assert is_supported(Path("A.STEP"))  # case insensitive
    assert not is_supported(Path("model.sldprt"))


def test_step_single_part(data_dir):
    doc = load_model(data_dir / "cube.step")
    assert doc.format_name == "STEP"
    assert doc.kind == ModelKind.BREP
    assert doc.source_units == "mm"
    assert doc.root.name == "Cube"
    assert doc.root.kind == NodeKind.PART
    assert doc.root.color == pytest.approx((0.6, 0.7, 0.8), abs=0.01)
    # top face coloured red in the file
    assert list(doc.root.face_colors.values()) == [pytest.approx((0.9, 0.1, 0.1), abs=0.01)]
    lo, hi = _bbox(doc)
    assert _close(lo, (0, 0, 0), 1e-5) and _close(hi, (20, 20, 20), 1e-5)


def test_step_assembly_structure(data_dir):
    doc = load_model(data_dir / "assembly.step")
    root = doc.root
    assert root.name == "TestAssembly" and root.kind == NodeKind.ASSEMBLY
    names = [c.name for c in root.children]
    assert names == ["Block_A", "Block_B", "PinGroup"]
    pins = root.children[2].children
    assert [p.name for p in pins] == ["Pin:1", "Pin:2"]
    # Both pins are instances of the same part definition
    assert pins[0].prototype == pins[1].prototype != ""
    # Block_B is placed at x = 30
    lo, hi = geometry.bounding_box([root.children[1].shape], use_triangulation=False)
    assert _close(lo, (30, 0, 0), 1e-5) and _close(hi, (70, 20, 20), 1e-5)
    # Pin 2 stands on Block_B at (60, 10, 20)
    lo, hi = geometry.bounding_box([pins[1].shape], use_triangulation=False)
    assert _close(lo, (57, 7, 20), 1e-5) and _close(hi, (63, 13, 40), 1e-5)
    assert root.children[0].color == pytest.approx((0.85, 0.35, 0.25), abs=0.01)
    # uids are stable paths
    assert [n.uid for n in doc.nodes()] == ["0", "0/0", "0/1", "0/2", "0/2/0", "0/2/1"]
    # display triangulation exists
    v, f = geometry.triangulation_arrays(root.children[0].shape)
    assert len(f) >= 12


def test_stl_import(data_dir):
    doc = load_model(data_dir / "cube.stl")
    assert doc.kind == ModelKind.MESH
    mesh = doc.root.mesh
    assert mesh is not None and mesh.triangle_count == 12
    assert len(mesh.vertices) == 8  # merged vertices
    assert np.allclose(mesh.vertices.min(axis=0), 0) and np.allclose(mesh.vertices.max(axis=0), 20)


def test_stl_assembly_is_single_mesh(data_dir):
    doc = load_model(data_dir / "assembly.stl")
    assert doc.root.mesh is not None
    assert np.allclose(doc.root.mesh.vertices.max(axis=0), [70, 20, 40], atol=1e-4)


@pytest.mark.parametrize("ext", ["obj", "ply", "3mf", "glb", "off"])
def test_mesh_formats_roundtrip(tmp_path, data_dir, ext):
    import trimesh

    mesh = trimesh.load(data_dir / "cylinder_hole.stl")
    path = tmp_path / f"part.{ext}"
    mesh.export(path)
    doc = load_model(path)
    assert doc.kind == ModelKind.MESH
    leaves = doc.leaf_nodes()
    assert len(leaves) == 1
    vol = sum(trimesh.Trimesh(n.mesh.vertices, n.mesh.faces).volume for n in leaves)
    assert vol == pytest.approx(mesh.volume, rel=1e-6)


def test_brep_import(tmp_path, data_dir):
    from OCC.Core.BRepTools import breptools

    src = load_model(data_dir / "cylinder_hole.step").root.shape
    path = tmp_path / "part.brep"
    breptools.Write(src, str(path))
    doc = load_model(path)
    assert doc.format_name == "BREP"
    lo, hi = _bbox(doc)
    assert _close(lo, (-15, -15, 0), 1e-5) and _close(hi, (15, 15, 40), 1e-5)


def test_iges_import(tmp_path, data_dir):
    from OCC.Core.IGESControl import IGESControl_Writer

    shape = load_model(data_dir / "cube.step").root.shape
    writer = IGESControl_Writer("MM", 1)
    writer.AddShape(shape)
    writer.ComputeModel()
    path = tmp_path / "cube.igs"
    assert writer.Write(str(path))
    doc = load_model(path)
    assert doc.format_name == "IGES"
    assert doc.source_units == "mm"
    lo, hi = _bbox(doc)
    assert _close(lo, (0, 0, 0), 1e-4) and _close(hi, (20, 20, 20), 1e-4)


def test_dxf_import(tmp_path):
    import ezdxf

    dxf = ezdxf.new()
    dxf.header["$INSUNITS"] = 4  # mm
    dxf.layers.add("Outline", color=1)
    msp = dxf.modelspace()
    msp.add_lwpolyline([(0, 0), (100, 0), (100, 50), (0, 50)], close=True, dxfattribs={"layer": "Outline"})
    msp.add_circle((50, 25), 10, dxfattribs={"layer": "Holes"})
    msp.add_arc((20, 25), 5, 0, 180, dxfattribs={"layer": "Holes"})
    msp.add_text("ignored")
    path = tmp_path / "drawing.dxf"
    dxf.saveas(path)
    doc = load_model(path)
    assert doc.kind == ModelKind.DRAWING
    layers = {n.name: n for n in doc.root.children}
    assert set(layers) == {"Outline", "Holes"}
    assert layers["Outline"].color == pytest.approx((1.0, 0.0, 0.0))
    lo, hi = _bbox(doc)
    assert _close(lo[:2], (0, 0), 1e-6) and _close(hi[:2], (100, 50), 1e-6)
    assert doc.warnings  # the text entity is reported as not shown


def test_dxf_inch_units_are_converted(tmp_path):
    import ezdxf

    dxf = ezdxf.new()
    dxf.header["$INSUNITS"] = 1  # inch
    dxf.modelspace().add_line((0, 0), (1, 0))
    path = tmp_path / "inch.dxf"
    dxf.saveas(path)
    doc = load_model(path)
    lo, hi = _bbox(doc)
    assert hi[0] - lo[0] == pytest.approx(25.4)
    assert doc.source_units == "in"


def test_unsupported_extension(tmp_path):
    path = tmp_path / "model.xyz"
    path.write_text("hello")
    with pytest.raises(UnsupportedFormatError) as info:
        load_model(path)
    assert "STEP" in str(info.value)  # message lists the supported formats


@pytest.mark.parametrize(
    "name, content",
    [
        ("broken.step", b"ISO-10303-21;\nHEADER;\nthis is broken\n"),
        ("random.stl", bytes(range(256)) * 3),
        ("empty.obj", b""),
        ("broken.dxf", b"0\nSECTION\n2\nNOT_A_DXF\n"),
    ],
)
def test_corrupt_files_raise_clear_error(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(ModelImportError):
        load_model(path)


def test_missing_file(tmp_path):
    with pytest.raises(ModelImportError):
        load_model(tmp_path / "nothing.step")


def test_worker_process_success(data_dir):
    job = ImportJob(data_dir / "assembly.step")
    assert job.wait(timeout=120) == JobState.DONE
    doc = job.result()
    assert doc.root.name == "TestAssembly"
    assert len(doc.leaf_nodes()) == 4


def test_worker_process_reports_errors(tmp_path):
    path = tmp_path / "bad.step"
    path.write_bytes(b"garbage")
    job = ImportJob(path)
    assert job.wait(timeout=120) == JobState.FAILED
    assert "bad.step" in job.error


def test_worker_cancel(data_dir):
    job = ImportJob(data_dir / "assembly.step")
    job.cancel()
    assert job.state == JobState.CANCELLED
    assert not job._process.is_alive()


def test_mesh_to_face_roundtrip():
    verts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float)
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    face = geometry.mesh_to_face(verts, faces)
    v, f = geometry.triangulation_arrays(face)
    assert len(f) == 4 and np.allclose(v, verts)
    assert geometry.bbox_diagonal(geometry.bounding_box([face])) == pytest.approx(math.sqrt(3), abs=1e-5)
