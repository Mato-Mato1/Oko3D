"""Tests of volume, area, centre of mass and counts against the known test models."""

from __future__ import annotations

import math

import pytest

from cadviewer.core.io import load_model
from cadviewer.core.io.mesh import set_mesh_units
from cadviewer.core.properties import node_properties


def test_cube_step(data_dir, expected):
    doc = load_model(data_dir / "cube.step")
    p = node_properties(doc.root, doc)
    assert p.volume == pytest.approx(expected["cube"]["volume"], rel=1e-9)
    assert p.area == pytest.approx(expected["cube"]["area"], rel=1e-9)
    assert p.center_of_mass == pytest.approx((10, 10, 10), abs=1e-9)
    assert p.size == pytest.approx((20, 20, 20), abs=1e-6)
    assert (p.solids, p.faces, p.edges) == (1, 6, 12)


def test_cylinder_with_hole_step(data_dir, expected):
    doc = load_model(data_dir / "cylinder_hole.step")
    p = node_properties(doc.root, doc)
    assert p.volume == pytest.approx(expected["cylinder_hole"]["volume"], rel=1e-6)
    assert p.area == pytest.approx(expected["cylinder_hole"]["area"], rel=1e-6)
    assert p.center_of_mass == pytest.approx((0, 0, 20), abs=1e-6)


def test_cube_stl_matches_step(data_dir, expected):
    doc = load_model(data_dir / "cube.stl")
    p = node_properties(doc.root, doc)
    assert p.watertight
    assert p.triangles == 12
    assert p.volume == pytest.approx(expected["cube"]["volume"], rel=1e-9)
    assert p.area == pytest.approx(expected["cube"]["area"], rel=1e-9)


def test_cylinder_stl_is_close_to_exact(data_dir, expected):
    """Tessellated cylinder: volume is slightly smaller than exact (chords)."""
    doc = load_model(data_dir / "cylinder_hole.stl")
    p = node_properties(doc.root, doc)
    assert p.volume == pytest.approx(expected["cylinder_hole"]["volume"], rel=2e-3)


def test_assembly_totals(data_dir):
    doc = load_model(data_dir / "assembly.step")
    cache: dict = {}
    total = node_properties(doc.root, doc, cache)
    block = 40 * 20 * 20
    pin = math.pi * 3**2 * 20
    assert total.parts == 4
    assert total.volume == pytest.approx(2 * block + 2 * pin, rel=1e-6)
    assert total.size == pytest.approx((70, 20, 40), abs=1e-6)
    pin_group = node_properties(doc.root.children[2], doc, cache)
    assert pin_group.parts == 2
    assert pin_group.volume == pytest.approx(2 * pin, rel=1e-6)
    assert len(cache) == 4  # leaves were cached and reused


def test_mesh_units_change(data_dir, expected):
    doc = load_model(data_dir / "cube.stl")
    set_mesh_units(doc, "cm")  # the 20-unit cube is now 200 mm wide
    p = node_properties(doc.root, doc)
    assert p.size == pytest.approx((200, 200, 200))
    assert p.volume == pytest.approx(expected["cube"]["volume"] * 1000)
    from cadviewer.core import geometry

    lo, hi = geometry.bounding_box([doc.root.shape])
    assert hi[0] - lo[0] == pytest.approx(200, abs=1e-3)
    set_mesh_units(doc, "mm")  # and back
    assert node_properties(doc.root, doc).size == pytest.approx((20, 20, 20))
