"""Shared pytest fixtures. Generates the test models on first use."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import make_test_models  # noqa: E402

DATA = make_test_models.DATA_DIR
REQUIRED = [
    "cube.step",
    "cube.stl",
    "cylinder_hole.step",
    "cylinder_hole.stl",
    "cylinder_hole_modified.step",
    "cylinder_hole_modified.stl",
    "assembly.step",
    "assembly.stl",
]


@pytest.fixture(scope="session")
def source_data_dir() -> Path:
    """Folder with the generated test models (created if missing)."""
    if not all((DATA / name).exists() for name in REQUIRED):
        make_test_models.main(DATA)
    return DATA


@pytest.fixture
def data_dir(source_data_dir, tmp_path) -> Path:
    """A private copy of the test models for each test.

    The program writes ``.cadview.json`` files next to opened models; with a copy
    the tests neither leave files in tests/data nor see each other's annotations.
    """
    target = tmp_path / "data"
    target.mkdir()
    for name in REQUIRED:
        shutil.copy2(source_data_dir / name, target / name)
    return target


@pytest.fixture(scope="session")
def expected() -> dict:
    """Exact reference values of the test models."""
    return make_test_models.EXPECTED
