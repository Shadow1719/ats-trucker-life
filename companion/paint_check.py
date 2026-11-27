"""0.42: the truck's paint job colors, from the save and from the probe's read-only paint finder.

The live colors only count as the player's paint job when they match the save (same truck, same paint).
Nothing is ever written from here; this is step (a) of the "dirty truck" test.
"""
from __future__ import annotations

import re
import struct

FIELDS = ("base_color", "mask_r_color", "mask_g_color", "mask_b_color")


def parse_float(token: str) -> float | None:
    """A save float: plain ("0.5", "1") or hex bits ("&3ebb7e91")."""
    token = token.strip()
    try:
        if token.startswith("&"):
            return struct.unpack(">f", bytes.fromhex(token[1:].zfill(8)))[0]
        return float(token)
    except (ValueError, struct.error):
        return None


def parse_color(value: str | None) -> list[float] | None:
    m = re.fullmatch(r"\s*\(([^,]+),([^,]+),([^)]+)\)\s*", value or "")
    if not m:
        return None
    vals = [parse_float(g) for g in m.groups()]
    return None if None in vals else [round(v, 3) for v in vals]


def paint_from_unit(unit) -> dict | None:
    """The four colors of a vehicle_paint_job_accessory unit, or None."""
    if unit is None or unit.unit_type != "vehicle_paint_job_accessory":
        return None
    out = {}
    for name in FIELDS:
        field = unit.first(name)
        out[name] = parse_color(field.value if field else None)
    return out if out.get("base_color") else None


def matches(live: dict, saved: dict | None, tolerance: float = 0.01) -> bool:
    """True when every color the save has equals the live one (within float rounding)."""
    if not saved or not live:
        return False
    compared = 0
    for name in FIELDS:
        a, b = live.get(name), saved.get(name)
        if a is None or b is None:
            continue
        if len(a) != 3 or any(abs(x - y) > tolerance for x, y in zip(a, b)):
            return False
        compared += 1
    return compared >= 2
