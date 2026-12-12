"""Length units: conversion and formatting. All internal values are millimetres."""

from __future__ import annotations

# symbol -> millimetres per unit
LENGTH_UNITS: dict[str, float] = {
    "µm": 0.001,
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "ft": 304.8,
}

#: Units offered in the user interface (as required: mm, cm, m, inch).
DISPLAY_UNITS = ("mm", "cm", "m", "in")

_ALIASES = {
    "um": "µm",
    "micron": "µm",
    "micrometre": "µm",
    "micrometer": "µm",
    "microns": "µm",
    "millimetre": "mm",
    "millimeter": "mm",
    "millimetres": "mm",
    "millimeters": "mm",
    "centimetre": "cm",
    "centimeter": "cm",
    "centimetres": "cm",
    "centimeters": "cm",
    "metre": "m",
    "meter": "m",
    "metres": "m",
    "meters": "m",
    "inch": "in",
    "inches": "in",
    '"': "in",
    "foot": "ft",
    "feet": "ft",
}


def normalize_unit_name(name: str) -> str:
    """Map unit names found in files ("millimetre", "Inches", "MM", ...) to a symbol.

    Unknown names are returned unchanged (stripped); empty input returns "".
    """
    text = (name or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low in LENGTH_UNITS:
        return low
    if text in LENGTH_UNITS:
        return text
    return _ALIASES.get(low, text)


def to_unit(value_mm: float, unit: str) -> float:
    """Convert a length in mm to ``unit``."""
    return value_mm / LENGTH_UNITS[unit]


def from_unit(value: float, unit: str) -> float:
    """Convert a length in ``unit`` to mm."""
    return value * LENGTH_UNITS[unit]


def format_number(value: float, decimals: int = 3) -> str:
    """Fixed-point text without a confusing "-0.000" for tiny negative values."""
    text = f"{value:.{decimals}f}"
    if text.startswith("-") and float(text) == 0.0:
        text = text[1:]
    return text


def format_length(value_mm: float, unit: str = "mm", decimals: int = 3) -> str:
    """Format a length for display, e.g. "12.500 mm"."""
    return f"{format_number(to_unit(value_mm, unit), decimals)} {unit}"


def format_area(value_mm2: float, unit: str = "mm", decimals: int = 3) -> str:
    """Format an area (input in mm²)."""
    return f"{format_number(value_mm2 / LENGTH_UNITS[unit] ** 2, decimals)} {unit}²"


def format_volume(value_mm3: float, unit: str = "mm", decimals: int = 3) -> str:
    """Format a volume (input in mm³)."""
    return f"{format_number(value_mm3 / LENGTH_UNITS[unit] ** 3, decimals)} {unit}³"
