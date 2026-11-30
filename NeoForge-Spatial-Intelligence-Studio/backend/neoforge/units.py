"""Unit helpers. Internally everything is metres."""
from __future__ import annotations

TO_METRES = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}
DECIMALS = {"m": 3, "cm": 1, "mm": 0}
DXF_INSUNITS = {"m": 6, "cm": 5, "mm": 4, "ft": 2, "in": 1}


def to_m(value, unit: str):
    return value * TO_METRES[unit]


def from_m(value, unit: str):
    return value / TO_METRES[unit]


def check_unit(unit: str) -> str:
    if unit not in TO_METRES:
        raise ValueError(f"Unknown unit '{unit}'. Use one of {sorted(TO_METRES)}")
    return unit
