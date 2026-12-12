"""Measurement geometry checked against the known dimensions of the test models."""

from __future__ import annotations

import csv
import math

import numpy as np
import pytest
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCC.Core.TopExp import topexp
from OCC.Core.TopTools import TopTools_IndexedMapOfShape

from cadviewer.core import measure as M
from cadviewer.core.io import load_model
from cadviewer.core.model import ModelDocument


def _subshapes(shape, kind):
    """Distinct sub-shapes (an explorer would visit shared edges twice)."""
    m = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, kind, m)
    return [m.FindKey(i) for i in range(1, m.Size() + 1)]


def _part(doc: ModelDocument, name: str):
    return next(n for n in doc.leaf_nodes() if n.name == name)


@pytest.fixture(scope="module")
def cylinder(source_data_dir):
    return load_model(source_data_dir / "cylinder_hole.step").leaf_nodes()[0].shape


@pytest.fixture(scope="module")
def cube(source_data_dir):
    return load_model(source_data_dir / "cube.step").leaf_nodes()[0].shape


@pytest.fixture(scope="module")
def assembly(source_data_dir):
    return load_model(source_data_dir / "assembly.step")


def test_cylinder_faces_give_hole_and_outer_diameter(cylinder):
    infos = [M.face_info(f) for f in _subshapes(cylinder, TopAbs_FACE)]
    radii = sorted(round(i.radius, 9) for i in infos if i.surface == "cylinder")
    assert radii == [5.0, 15.0]
    planes = [i for i in infos if i.surface == "plane"]
    assert len(planes) == 2
    ring = math.pi * (15**2 - 5**2)
    assert all(i.area == pytest.approx(ring) for i in planes)
    assert sorted(round(i.normal[2]) for i in planes) == [-1, 1]  # outward normals


def test_circle_edges_and_snap_centre(cylinder):
    circles = [M.edge_info(e) for e in _subshapes(cylinder, TopAbs_EDGE)]
    circles = [c for c in circles if c.curve == "circle"]
    assert sorted(round(c.radius, 9) for c in circles) == [5.0, 5.0, 15.0, 15.0]
    hole_top = next(c for c in circles if c.radius == pytest.approx(5) and c.centre[2] == pytest.approx(40))
    assert hole_top.length == pytest.approx(2 * math.pi * 5)
    assert hole_top.closed
    # Snapping on the top face offers both circle centres (0, 0, 40)
    top = next(
        f for f in _subshapes(cylinder, TopAbs_FACE) if M.face_info(f).centroid[2] == pytest.approx(40)
    )
    cands = M.snap_candidates(top)
    assert any(c.kind == "centre" and np.allclose(c.point, (0, 0, 40)) for c in cands)


def test_cube_edges_distance_and_angles(cube):
    edges = [M.edge_info(e) for e in _subshapes(cube, TopAbs_EDGE)]
    assert len(edges) == 12 and all(e.length == pytest.approx(20) and e.curve == "line" for e in edges)
    e = edges[0]
    cands = M.snap_candidates(_subshapes(cube, TopAbs_EDGE)[0])
    assert {c.kind for c in cands} == {"vertex", "midpoint"}
    assert any(np.allclose(c.point, e.mid) for c in cands if c.kind == "midpoint")

    verts = [M.snap_candidates(v)[0].point for v in _subshapes(cube, TopAbs_VERTEX)]
    lo, hi = min(verts), max(verts)
    d = M.point_distance(lo, hi)
    assert d["distance"] == pytest.approx(20 * math.sqrt(3))
    assert (d["dx"], d["dy"], d["dz"]) == pytest.approx((20, 20, 20))

    faces = [M.face_info(f) for f in _subshapes(cube, TopAbs_FACE)]
    assert all(f.area == pytest.approx(400) for f in faces)
    a, b = M.direction_of_face(faces[0]), M.direction_of_face(faces[1])
    opposite = [f for f in faces if np.allclose(f.normal, -np.array(faces[0].normal))][0]
    adjacent = next(f for f in faces if abs(np.dot(f.normal, faces[0].normal)) < 1e-9)
    assert M.angle_between(a, M.direction_of_face(adjacent))[0] == pytest.approx(90)
    assert M.angle_between(a, M.direction_of_face(opposite))[0] == pytest.approx(0, abs=1e-6)
    assert b is not None

    # two edges meeting at a corner: 90°
    eds = [M.direction_of_edge(x) for x in edges]
    pairs = [(p, q) for p in eds for q in eds if p is not q and M._common_point(p.ends, q.ends) is not None]
    assert M.angle_between(*pairs[0]) == pytest.approx((90, 90))


def test_angle_between_line_and_plane():
    line = M.Direction("line", (0, 0, 1), (0, 0, 0))
    plane = M.Direction("plane", (0, 0, 1), (0, 0, 0))
    assert M.angle_between(line, plane)[0] == pytest.approx(90)
    slanted = M.Direction("line", (1 / math.sqrt(2), 0, 1 / math.sqrt(2)), (0, 0, 0))
    assert M.angle_between(slanted, plane)[0] == pytest.approx(45)


def test_min_distance_between_parts(assembly):
    pins = [n for n in assembly.leaf_nodes() if n.name.startswith("Pin")]
    d, pa, pb = M.min_distance(pins[0].shape, pins[1].shape)
    assert d == pytest.approx(50 - 6)
    assert abs(pa[0] - pb[0]) == pytest.approx(44)
    # pins stand on the blocks: touching = 0
    d, _, _ = M.min_distance(_part(assembly, "Block_A").shape, pins[0].shape)
    assert d == pytest.approx(0, abs=1e-7)


def test_part_properties(cube):
    props = M.shape_properties(cube)
    assert props["volume"] == pytest.approx(8000)
    assert props["area"] == pytest.approx(2400)
    assert props["centre_of_mass"] == pytest.approx((10, 10, 10))


def test_mesh_hole_diameter_is_fitted(data_dir):
    doc = load_model(data_dir / "cylinder_hole.stl")
    mesh = doc.leaf_nodes()[0].mesh
    q = M.MeshQuery(mesh.vertices, mesh.faces)
    # a point on the hole wall (r = 5) and one on the outside (r = 15)
    for point, radius in (((5.0, 0.0, 20.0), 5.0), ((0.0, -15.0, 20.0), 15.0)):
        info = q.region_info(q.nearest_face(point))
        assert info.surface == "cylinder"
        assert info.approximate
        assert info.radius == pytest.approx(radius, rel=2e-3)
        assert abs(info.axis[2]) == pytest.approx(1, abs=1e-3)
    top = q.region_info(q.nearest_face((10.0, 0.0, 40.0)))
    assert top.surface == "plane" and not top.approximate
    assert top.area == pytest.approx(math.pi * (15**2 - 5**2), rel=2e-3)
    assert q.nearest_vertex((15.2, 0.0, 40.3)) == pytest.approx((15, 0, 40), abs=1e-6)


def test_mesh_min_distance():
    import trimesh

    a = trimesh.creation.box((10, 10, 10))
    b = trimesh.creation.box((10, 10, 10))
    b.apply_translation((25, 0, 0))
    d, pa, pb = M.mesh_min_distance((a.vertices, a.faces), (b.vertices, b.faces))
    assert d == pytest.approx(15)
    assert pb[0] - pa[0] == pytest.approx(15)


def test_section_through_cylinder(cylinder):
    cut = M.section_edges(cylinder, (0, 0, 20), (0, 0, 1))
    assert cut is not None
    radii = sorted(round(M.edge_info(e).radius, 6) for e in _subshapes(cut, TopAbs_EDGE))
    assert radii[0] == 5.0 and radii[-1] == 15.0
    assert M.section_edges(cylinder, (0, 0, 100), (0, 0, 1)) is None
    assert M.point_inside(cylinder, (10, 0, 20))
    assert not M.point_inside(cylinder, (0, 0, 20))  # in the hole
    hit = M.ray_plane((10, 0, 100), (0, 0, -1), (0, 0, 20), (0, 0, 1))
    assert hit == pytest.approx((10, 0, 20))


def test_mesh_section(data_dir):
    mesh = load_model(data_dir / "cube.stl").leaf_nodes()[0].mesh
    seg = M.mesh_section_segments(mesh.vertices, mesh.faces, (10, 10, 10), (0, 0, 1))
    assert len(seg) >= 4
    assert np.allclose(seg[:, :, 2], 10)


def test_format_and_csv(tmp_path):
    dist = M.Measurement(M.MeasureKind.DISTANCE, "D1", M.point_distance((0, 0, 0), (25.4, 0, 0)))
    assert M.format_measurement(dist, "in", 2) == ("1.00 in", "dX 1.00 · dY 0.00 · dZ 0.00 in")
    dia = M.Measurement(M.MeasureKind.DIAMETER, "Bore", {"radius": 5, "diameter": 10}, approximate=True)
    assert M.format_measurement(dia, "mm", 3) == ("≈ Ø 10.000 mm", "R 5.000 mm")
    ang = M.Measurement(M.MeasureKind.ANGLE, "A", {"angle": 90, "supplement": 90})
    assert M.format_measurement(ang)[0] == "90.000°"
    area = M.Measurement(M.MeasureKind.AREA, "F", {"area": 10000})
    assert M.format_measurement(area, "cm", 1)[0] == "A 100.0 cm²"
    part = M.Measurement(
        M.MeasureKind.PART,
        "P",
        {
            "volume": 8000,
            "area": 2400,
            "cx": 10,
            "cy": 10,
            "cz": 10,
            "size_x": 20,
            "size_y": 20,
            "size_z": 20,
        },
    )
    main, details = M.format_measurement(part)
    assert main == "V 8000.000 mm³" and "CoM (10.000, 10.000, 10.000) mm" in details

    back = M.Measurement.from_dict(dia.to_dict())
    assert back == dia

    path = tmp_path / "m.csv"
    names = {k: k.value for k in M.MeasureKind}
    M.write_measurements_csv(
        path,
        [dist, dia],
        ["Name", "Type", "Value", "Unit", "Details", "Approx."],
        names,
        "approximate",
        unit="mm",
        decimals=2,
        decimal_comma=True,
    )
    rows = list(csv.reader(path.open(encoding="utf-8-sig"), delimiter=";"))
    assert rows[0] == ["Name", "Type", "Value", "Unit", "Details", "Approx."]
    assert rows[1][:4] == ["D1", "distance", "25,40", "mm"]
    assert rows[2][2:4] == ["10,00", "mm"] and rows[2][5] == "approximate"
