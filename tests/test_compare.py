"""Similarity check: alignment, deviation, score, regions and the report."""

from __future__ import annotations

import numpy as np
import pytest

from cadviewer.core.compare import (
    AUTO,
    NONE,
    ONLY_A,
    ONLY_B,
    POINTS,
    CompareOptions,
    SurfaceInput,
    apply_tolerance,
    color_bins,
    compare_models,
    deviation_colors,
    rigid_from_pairs,
    surface_from_document,
    transform_points,
)
from cadviewer.core.io import load_model
from cadviewer.core.jobs import JobError, _InlineReporter
from cadviewer.core.report import Report, ReportImage, ReportTable, report_html, write_html

FAST = dict(samples=6000)


def _surface(data_dir, name: str) -> SurfaceInput:
    return surface_from_document(load_model(data_dir / name))


def _rotation(rx: float, ry: float, rz: float, t=(0.0, 0.0, 0.0)) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    m = np.eye(4)
    m[:3, :3] = Rotation.from_euler("xyz", [rx, ry, rz], degrees=True).as_matrix()
    m[:3, 3] = t
    return m


@pytest.fixture(scope="module")
def cyl(data_dir_module):
    return _surface(data_dir_module, "cylinder_hole.step")


@pytest.fixture(scope="module")
def data_dir_module():
    from pathlib import Path

    return Path(__file__).parent / "data"


def test_identical_models_score_100(cyl):
    result = compare_models(_InlineReporter(), cyl, cyl, CompareOptions(**FAST))
    assert result.score == pytest.approx(100.0)
    assert result.max_deviation < 1e-6
    assert result.regions == []
    assert np.allclose(result.transform, np.eye(4))
    assert result.facts_a.holes == 1 and result.facts_b.holes == 1
    assert result.facts_a.bodies == 1


def test_step_against_stl(cyl, data_dir_module):
    stl = _surface(data_dir_module, "cylinder_hole.stl")
    assert not stl.is_brep
    result = compare_models(_InlineReporter(), cyl, stl, CompareOptions(tolerance=0.1, **FAST))
    assert result.score == pytest.approx(100.0)
    assert result.max_deviation < 0.05  # tessellation only
    assert result.facts_b.faces is None  # no topology for meshes


@pytest.mark.parametrize("other", ["cylinder_hole_modified.step", "cylinder_hole_modified.stl"])
def test_modified_copy_shows_the_boss(cyl, data_dir_module, other):
    modified = _surface(data_dir_module, other)
    result = compare_models(_InlineReporter(), cyl, modified, CompareOptions(alignment=NONE, **FAST))
    assert 97.0 < result.score < 100.0
    assert result.max_deviation == pytest.approx(3.0, abs=0.05)  # boss height
    region = result.regions[0]
    assert region.kind == ONLY_B  # material added in B
    assert np.allclose(region.center, (11.0, 0.0, 41.5), atol=0.6)
    assert np.allclose(region.size, (6.0, 6.0, 3.0), atol=0.6)
    if modified.is_brep:
        assert result.facts_b.volume - result.facts_a.volume == pytest.approx(108.0, rel=1e-3)
    # the colour map is red at the boss and green elsewhere
    centers = result.b_map.mean(axis=1)
    top = centers[:, 2] > 42.9
    assert top.any() and result.b_map_dev[top].min() > 2.5
    far = centers[:, 0] < 0
    assert result.b_map_dev[far].max() <= 0.1
    colors = deviation_colors(result.b_map_dev, result.tolerance, result.max_deviation)
    assert np.allclose(colors[top].mean(axis=0), (0.941, 0.314, 0.290), atol=0.05)
    # model A has no boss, but its top face under the boss is shown as different too
    a_centers = result.a_map.mean(axis=1)
    under = (
        (np.abs(a_centers[:, 2] - 40) < 1e-6)
        & (np.abs(a_centers[:, 0] - 11) < 2)
        & (np.abs(a_centers[:, 1]) < 2)
    )
    assert under.any() and result.a_map_dev[under].min() > 0.5
    bins = color_bins(result.a_map_dev, result.tolerance, result.max_deviation)
    assert bins[under].min() > 0 and bins[a_centers[:, 0] < 0].max() == 0


def test_removed_material_is_only_in_a(cyl, data_dir_module):
    modified = _surface(data_dir_module, "cylinder_hole_modified.step")
    result = compare_models(_InlineReporter(), modified, cyl, CompareOptions(alignment=NONE, **FAST))
    assert result.regions[0].kind == ONLY_A


def test_automatic_alignment_recovers_a_rotation(data_dir_module):
    model = _surface(data_dir_module, "assembly.stl")
    moved = SurfaceInput(
        "moved", transform_points(_rotation(25, -40, 70, (80, -30, 12)), model.vertices), model.faces
    )
    result = compare_models(_InlineReporter(), model, moved, CompareOptions(alignment=AUTO, **FAST))
    assert result.score == pytest.approx(100.0)
    assert result.max_deviation < 0.05


def test_point_alignment():
    src = np.array([[0, 0, 0], [10, 0, 0], [0, 5, 0], [0, 0, 3.0]])
    m = _rotation(10, 20, 30, (1, 2, 3))
    found = rigid_from_pairs(src, transform_points(m, src))
    assert np.allclose(found, m, atol=1e-9)
    with pytest.raises(ValueError):
        rigid_from_pairs(src[:3] * [1, 0, 0], src[:3])  # on one line


def test_three_point_alignment(cyl):
    m = _rotation(0, 90, 0, (50, 0, 0))
    moved = SurfaceInput("moved", transform_points(m, cyl.vertices), cyl.faces, [], True)
    a_pts = np.array([[15.0, 0, 0], [0, 15.0, 40], [-15.0, 0, 20]])
    options = CompareOptions(alignment=POINTS, points_a=a_pts, points_b=transform_points(m, a_pts), **FAST)
    result = compare_models(_InlineReporter(), cyl, moved, options)
    assert result.score == pytest.approx(100.0)
    assert np.allclose(transform_points(result.transform, transform_points(m, a_pts)), a_pts, atol=0.05)


def test_bad_points_give_a_clear_error(cyl):
    line = np.array([[0.0, 0, 0], [1, 0, 0], [2, 0, 0]])
    options = CompareOptions(alignment=POINTS, points_a=line, points_b=line, **FAST)
    with pytest.raises(JobError):
        compare_models(_InlineReporter(), cyl, cyl, options)


def test_changing_the_tolerance(cyl, data_dir_module):
    modified = _surface(data_dir_module, "cylinder_hole_modified.step")
    result = compare_models(_InlineReporter(), cyl, modified, CompareOptions(alignment=NONE, **FAST))
    loose = apply_tolerance(result, 5.0)
    assert loose.score == pytest.approx(100.0) and loose.regions == []
    again = apply_tolerance(loose, result.tolerance)
    assert again.score == pytest.approx(result.score)
    assert len(again.regions) == len(result.regions)


def test_report_html(tmp_path):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0xFF0000)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    report = Report(
        "Comparison <A & B>",
        "a.step vs b.stl",
        score="98.9 %",
        tables=[ReportTable("Deviation", [["Max", "3.000 mm"]], ["", "Value"], {0})],
        images=[ReportImage(bytes(buf.data()), "Colour map")],
        legend=[("#3CCB7F", "within")],
    )
    text = report_html(report)
    assert "Comparison &lt;A &amp; B&gt;" in text and "data:image/png;base64," in text and "3.000 mm" in text
    path = tmp_path / "r.html"
    write_html(report, path)
    assert path.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
