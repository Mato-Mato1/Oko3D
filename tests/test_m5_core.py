"""M5 core tests: bill of materials, interference check, export and batch conversion."""

from __future__ import annotations

import csv

import numpy as np
import pytest

from cadviewer.core.bom import (
    BOM_COLUMNS,
    CUSTOM,
    Material,
    bom_table,
    build_bom,
    totals,
    write_bom_csv,
    write_bom_xlsx,
)
from cadviewer.core.interference import (
    CLEARANCE,
    OVERLAP,
    TOUCH,
    InterferenceOptions,
    PartInput,
    candidate_pairs,
    check_interference,
    write_interference_csv,
)
from cadviewer.core.io import load_model
from cadviewer.core.io.base import ModelExportError
from cadviewer.core.io.export import (
    ExportOptions,
    ExportSource,
    batch_convert,
    batch_target,
    export_model,
    find_model_files,
)
from cadviewer.core.jobs import BackgroundJob, JobState, run_inline
from cadviewer.core.model import MeshData
from cadviewer.core.properties import node_properties


@pytest.fixture(scope="module")
def assembly(source_data_dir):
    return load_model(source_data_dir / "assembly.step")


def _parts(doc, index=0):
    return [PartInput((index, n.uid), n.name, n.shape, n.mesh) for n in doc.leaf_nodes()]


# ---------------------------------------------------------------------- BOM
def test_bom_flat_groups_instances(assembly):
    rows = build_bom([assembly])
    assert [(r.position, r.name, r.quantity) for r in rows] == [
        ("1", "Block_A", 1),
        ("2", "Block_B", 1),
        ("3", "Pin", 2),
    ]
    assert rows[0].volume == pytest.approx(16000, rel=1e-6)
    assert rows[2].volume == pytest.approx(np.pi * 3**2 * 20, rel=1e-6)
    assert rows[0].size == pytest.approx((40, 20, 20), abs=1e-3)
    assert rows[0].weight is None  # no material chosen yet


def test_bom_weights_from_materials(assembly, expected):
    rows = build_bom([assembly])
    materials = {rows[0].part: Material("steel"), rows[1].part: Material("aluminium")}
    materials[rows[2].part] = Material(CUSTOM, 1.5)
    rows = build_bom([assembly], materials)
    assert rows[0].weight == pytest.approx(16.0 * 7.85)  # 16 cm³ of steel
    assert rows[1].weight == pytest.approx(16.0 * 2.70)
    pin = np.pi * 0.3**2 * 2.0  # cm³
    assert rows[2].weight == pytest.approx(pin * 1.5)
    assert rows[2].total_weight == pytest.approx(2 * pin * 1.5)
    t = totals(rows)
    assert t.parts == 4 and t.unique == 3
    assert t.weight == pytest.approx(16 * 7.85 + 16 * 2.70 + 2 * pin * 1.5)


def test_bom_structured(assembly):
    rows = build_bom([assembly], structured=True)
    assert [(r.position, r.name, r.quantity, r.is_assembly, r.level) for r in rows] == [
        ("1", "Block_A", 1, False, 0),
        ("2", "Block_B", 1, False, 0),
        ("3", "PinGroup", 1, True, 0),
        ("3.1", "Pin", 2, False, 1),
    ]
    assert totals(rows).parts == 4


def test_bom_export_csv_and_xlsx(assembly, tmp_path):
    rows = build_bom([assembly], {r.part: Material("steel") for r in build_bom([assembly])})
    headers = [h.format(unit="mm") for h in BOM_COLUMNS]
    table = bom_table(rows, "mm", 3)
    csv_path = tmp_path / "bom.csv"
    write_bom_csv(csv_path, headers, table)
    with open(csv_path, encoding="utf-8-sig") as fh:
        lines = list(csv.reader(fh, delimiter=";"))
    assert lines[0][1] == "Part name" and lines[3][1] == "Pin" and lines[3][2] == "2"
    xlsx = tmp_path / "bom.xlsx"
    write_bom_xlsx(xlsx, headers, table, title="assembly.step", total_label="Total", total_weight_kg=0.26)
    from openpyxl import load_workbook

    book = load_workbook(xlsx)
    assert book.properties.creator.startswith("Oko3D ")
    ws = book.active
    assert ws.cell(row=1, column=1).value == "assembly.step"
    assert ws.cell(row=3, column=2).value == "Part name"
    assert ws.cell(row=4, column=2).value == "Block_A"
    assert ws.cell(row=4, column=8).value == pytest.approx(0.1256, rel=1e-6)  # kg
    assert ws.cell(row=6, column=3).value == 2


def test_bom_of_mesh_file(source_data_dir):
    doc = load_model(source_data_dir / "cube.stl")
    rows = build_bom([doc], {f"0:{doc.root.prototype}": Material("pla")})
    assert len(rows) == 1 and rows[0].quantity == 1
    assert rows[0].weight == pytest.approx(8.0 * 1.24, rel=1e-6)


# ---------------------------------------------------------------------- interference
def test_interference_finds_the_overlap(assembly, expected):
    results = run_inline(check_interference, _parts(assembly), InterferenceOptions(include_touching=False))
    assert len(results) == 1
    r = results[0]
    assert r.kind == OVERLAP and {r.name_a, r.name_b} == {"Block_A", "Block_B"}
    assert r.volume == pytest.approx(expected["assembly_overlap_volume"], rel=1e-6)
    assert r.overlap_shape is not None


def test_interference_touching_and_clearance(assembly):
    results = run_inline(check_interference, _parts(assembly), InterferenceOptions(include_touching=True))
    kinds = sorted((r.kind, tuple(sorted((r.name_a, r.name_b)))) for r in results)
    assert kinds == [
        (OVERLAP, ("Block_A", "Block_B")),
        (TOUCH, ("Block_A", "Pin:1")),
        (TOUCH, ("Block_B", "Pin:2")),
    ]
    # Pin:1 stands at x 7..13, Block_B starts at x 30: 17 mm apart
    results = run_inline(
        check_interference, _parts(assembly), InterferenceOptions(include_touching=False, clearance=20)
    )
    clearance = [r for r in results if r.kind == CLEARANCE]
    pairs = {tuple(sorted((r.name_a, r.name_b))): r.distance for r in clearance}
    assert pairs[("Block_B", "Pin:1")] == pytest.approx(17.0, abs=1e-6)
    assert pairs[("Block_A", "Pin:2")] == pytest.approx(17.0, abs=1e-6)


def test_interference_between_meshes(source_data_dir):
    a = load_model(source_data_dir / "cube.stl")
    b = load_model(source_data_dir / "cube.stl")
    moved = MeshData(b.root.mesh.vertices + np.array([15.0, 0, 0]), b.root.mesh.faces)
    parts = [
        PartInput((0, "0"), "A", a.root.shape, a.root.mesh),
        PartInput((1, "0"), "B", b.root.shape, moved),
    ]
    results = run_inline(check_interference, parts, InterferenceOptions())
    assert len(results) == 1 and results[0].kind == OVERLAP
    assert results[0].volume == pytest.approx(5 * 20 * 20, rel=1e-6)


def test_candidate_pairs_sweep():
    boxes = [
        np.array([[0, 0, 0], [1, 1, 1]]),
        np.array([[5, 0, 0], [6, 1, 1]]),
        np.array([[0.5, 0, 0], [2, 1, 1]]),
    ]
    assert candidate_pairs(boxes, 0.0) == [(0, 2)]
    assert candidate_pairs(boxes, 3.0) == [(0, 2), (1, 2)]  # boxes 0 and 1 are 4 apart


def test_interference_in_background_process_and_csv(assembly, tmp_path):
    job = BackgroundJob(check_interference, _parts(assembly), InterferenceOptions())
    assert job.wait(120) == JobState.DONE
    results = job.result()
    assert results[0].kind == OVERLAP and results[0].overlap_shape is not None
    path = tmp_path / "interference.csv"
    write_interference_csv(
        path, results, ["A", "B", "Type", "Volume", "Distance"], {OVERLAP: "Overlap", TOUCH: "Touch"}
    )
    with open(path, encoding="utf-8-sig") as fh:
        lines = list(csv.reader(fh, delimiter=";"))
    assert lines[1][2] == "Overlap" and float(lines[1][3]) == pytest.approx(4000)
    assert lines[2][2] == "Touch" and float(lines[2][4]) == pytest.approx(0)


def test_background_job_can_be_cancelled(assembly):
    job = BackgroundJob(check_interference, _parts(assembly) * 30, InterferenceOptions())
    job.cancel()
    assert job.state == JobState.CANCELLED


# ---------------------------------------------------------------------- export
@pytest.mark.parametrize("ext", [".step", ".iges", ".brep", ".stl", ".obj", ".ply", ".3mf", ".gltf", ".glb"])
def test_export_round_trip(assembly, tmp_path, ext):
    path = export_model(ExportSource.from_document(assembly), tmp_path / f"out{ext}", ExportOptions())
    back = load_model(path)
    props = node_properties(back.root, back)
    assert props.size == pytest.approx((70, 20, 40), abs=1e-3)
    if ext != ".iges":
        assert props.volume == pytest.approx(node_properties(assembly.root, assembly).volume, rel=2e-3)


def test_step_export_keeps_names_colours_and_structure(assembly, tmp_path):
    back = load_model(export_model(ExportSource.from_document(assembly), tmp_path / "a.step"))
    names = [(n.name, n.kind.value) for n in back.nodes()]
    assert names == [(n.name, n.kind.value) for n in assembly.nodes()]
    pins = [n for n in back.leaf_nodes() if n.name.startswith("Pin")]
    assert pins[0].prototype == pins[1].prototype  # still one part with two instances
    block = next(n for n in back.leaf_nodes() if n.name == "Block_A")
    assert block.color == pytest.approx((0.85, 0.35, 0.25), abs=0.01)


@pytest.mark.parametrize("unit,ext", [("in", ".step"), ("cm", ".step"), ("in", ".iges"), ("cm", ".stl")])
def test_export_units(assembly, tmp_path, unit, ext):
    path = export_model(ExportSource.from_document(assembly), tmp_path / f"u{ext}", ExportOptions(unit=unit))
    back = load_model(path)
    size = node_properties(back.root, back).size
    if ext == ".stl":  # mesh files have no unit: the numbers are in cm, read as mm
        assert size[0] == pytest.approx(7.0, abs=1e-3)
    else:
        assert back.source_units == unit
        assert size[0] == pytest.approx(70.0, abs=1e-3)


def test_export_selected_parts_only(assembly, tmp_path):
    pin = next(n for n in assembly.nodes() if n.name == "Pin:1")
    back = load_model(export_model(ExportSource.from_document(assembly, [pin.uid]), tmp_path / "pin.step"))
    assert [n.name for n in back.leaf_nodes()] == ["Pin:1"]
    stl = load_model(export_model(ExportSource.from_document(assembly, [pin.uid]), tmp_path / "pin.stl"))
    # triangles lie inside the true cylinder: slightly less volume
    assert node_properties(stl.root, stl).volume == pytest.approx(np.pi * 9 * 20, rel=5e-3)


def test_stl_ascii_and_binary(assembly, tmp_path):
    a = export_model(ExportSource.from_document(assembly), tmp_path / "a.stl", ExportOptions(stl_ascii=True))
    b = export_model(ExportSource.from_document(assembly), tmp_path / "b.stl", ExportOptions(stl_ascii=False))
    assert a.read_bytes()[:5] == b"solid"
    assert b.read_bytes()[:5] != b"solid"


def test_mesh_cannot_become_step(source_data_dir, tmp_path):
    doc = load_model(source_data_dir / "cube.stl")
    with pytest.raises(ModelExportError, match="triangles"):
        export_model(ExportSource.from_document(doc), tmp_path / "cube.step")
    assert not (tmp_path / "cube.step").exists()
    obj = load_model(export_model(ExportSource.from_document(doc), tmp_path / "cube.obj"))
    assert node_properties(obj.root, obj).volume == pytest.approx(8000, rel=1e-6)


def test_step_to_stl_conversion(source_data_dir, tmp_path, expected):
    """M5 acceptance: STEP to STL conversion works."""
    doc = load_model(source_data_dir / "cylinder_hole.step")
    stl = export_model(ExportSource.from_document(doc), tmp_path / "cylinder_hole.stl", ExportOptions())
    back = load_model(stl)
    props = node_properties(back.root, back)
    assert props.watertight
    assert props.volume == pytest.approx(expected["cylinder_hole"]["volume"], rel=5e-3)
    assert props.size == pytest.approx((30, 30, 40), abs=0.1)  # polygon corners touch the circle


# ---------------------------------------------------------------------- batch
def test_batch_conversion(data_dir, tmp_path):
    (data_dir / "broken.step").write_text("not a step file")
    files = [str(p) for p in find_model_files(data_dir)]
    assert all(not p.endswith(".json") for p in files)
    out = tmp_path / "out"
    job = BackgroundJob(batch_convert, files, str(out), ".stl", ExportOptions())
    assert job.wait(300) == JobState.DONE
    summary = job.result()
    assert summary.failed == 1 and summary.succeeded == len(files) - 1
    assert len(job.take_events()) == len(files)
    failed = next(i for i in summary.items if not i.ok)
    assert failed.source.endswith("broken.step") and failed.error
    written = sorted(p.name for p in out.iterdir())
    assert "cube.stl" in written and "cube_stl.stl" in written  # cube.step and cube.stl both convert
    assert len(written) == summary.succeeded


def test_batch_never_overwrites_inputs(tmp_path):
    src = tmp_path / "a.step"
    assert batch_target(src, tmp_path, ".step").name == "a_step.step"
    used = {(tmp_path / "a.stl").resolve()}
    assert batch_target(src, tmp_path, ".stl", used).name == "a_step.stl"


@pytest.mark.parametrize("ext", [".step", ".iges", ".gltf", ".glb", ".3mf"])
def test_exports_name_the_program(assembly, tmp_path, ext):
    """STEP/IGES headers and glTF/3MF metadata name Oko3D as the program that wrote them."""
    import zipfile

    from cadviewer.app_info import APP_NAME, APP_VERSION

    path = export_model(ExportSource.from_document(assembly), tmp_path / f"out{ext}", ExportOptions())
    if ext == ".3mf":
        with zipfile.ZipFile(path) as z:
            data = b"".join(z.read(n) for n in z.namelist())
    else:
        data = path.read_bytes()
    assert f"{APP_NAME} {APP_VERSION}".encode() in data
