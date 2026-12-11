"""Tests for unit conversion and formatting."""

import pytest

from cadviewer.core.units import (
    format_area,
    format_length,
    format_volume,
    from_unit,
    normalize_unit_name,
    to_unit,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("millimetre", "mm"),
        ("MM", "mm"),
        ("Inches", "in"),
        ("INCH", "in"),
        ("metre", "m"),
        ("", ""),
    ],
)
def test_normalize(raw, expected):
    assert normalize_unit_name(raw) == expected


def test_conversion_and_formatting():
    assert to_unit(25.4, "in") == pytest.approx(1.0)
    assert from_unit(2, "cm") == pytest.approx(20.0)
    assert format_length(12.5, "mm", 2) == "12.50 mm"
    assert format_area(100.0, "cm", 1) == "1.0 cm²"
    assert format_volume(1e9, "m", 3) == "1.000 m³"


def test_format_number_hides_negative_zero():
    from cadviewer.core.units import format_number

    assert format_number(-0.0000001, 3) == "0.000"
    assert format_number(-0.0006, 3) == "-0.001"
    assert format_number(2.5, 1) == "2.5"
