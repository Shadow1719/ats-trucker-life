"""Debug: set the player truck's fuel and wear in the active save (game.sii).

Meanwhile-tool for testing from the cab (refuel / repair / damage flows) without driving to find the state. It edits the
player's assigned truck in a plaintext save, the same proven, fail-closed way money is written: decode -> parse -> refuse
an active delivery -> back up -> atomic write -> re-read and verify (on any mismatch it raises and keeps the backup, so a
wrong field name can never corrupt the save). Single player only - the caller must apply the multiplayer kill-switch.
Needs plaintext saves (``uset g_save_format "2"``, same as money editing); an encrypted save fails closed.

Takes effect after the game reloads that save (quick load), so it works even when you can't leave the cab.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

from .save_editor_functional.parser import Document, SaveEditorError
from .save_editor_v2 import actuator

FUEL_LOW = 0.08                 # ~a warning-light amount
DAMAGE_LEVEL = 0.6              # a clearly-worn truck for testing repair / inspection flows
# fixable wear on the truck body + wheels (NOT *_unfixable - a shop repair never clears that)
_WEAR_RE = re.compile(r"^(engine|transmission|cabin|chassis|wheels|tires)_wear(\[\d+\])?$")
# tolerant of 0 or 1 (a second edit before a game reload finds it already gone); the game rewrites it on save
_HASH = re.compile(rb"\r?\n[ \t]*company_check_hash[ \t]*:[ \t]*\d+[ \t]*(?=\r?\n)")


def _drop_hash(plain: bytes) -> bytes:
    n = len(_HASH.findall(plain))
    if n > 1:
        raise SaveEditorError(f"Expected at most one company_check_hash line; found {n}.")
    return _HASH.sub(b"", plain, count=1) if n == 1 else plain


def _player_truck(doc: Document):
    players = doc.find("player")
    if len(players) != 1:
        raise SaveEditorError(f"Expected exactly one player unit; found {len(players)}.")
    ref = players[0].first("assigned_truck")
    if ref is None or ref.value.strip() in ("null", ""):
        raise SaveEditorError("No assigned truck in this save (buy/select a truck first).")
    trucks = doc.find("vehicle", ref.value.strip())
    if len(trucks) != 1:
        raise SaveEditorError(f"Assigned truck {ref.value.strip()} not found in the save.")
    return trucks[0]


def _is_wear(name: str, value: str) -> bool:
    # a wear value is a float (0.0..1.0); the array COUNT line (e.g. "wheels_wear: 6") is an int - skip it
    return bool(_WEAR_RE.match(name)) and "unfixable" not in name and "." in value


def read_truck(game_sii: Path) -> dict:
    """Current fuel + wear of the player truck (read only)."""
    plain, header = actuator._open_save(Path(game_sii).read_bytes())  # noqa: SLF001
    doc = Document.parse(plain.decode("utf-8"))
    t = _player_truck(doc)
    out: dict[str, str] = {}
    for name, fields in t.fields.items():
        v = fields[0].value.strip()
        if name == "fuel_relative" or _is_wear(name, v):
            out[name] = v
    return {"truck": t.unit_id, "values": out, "format": "encrypted" if header else "plaintext"}


def _write(game_sii: Path, pick, value_for) -> dict:
    """Set every field of the player truck that `pick(name, value)` selects to `value_for(name)` (a string)."""
    game_sii = Path(game_sii)
    raw = game_sii.read_bytes()
    plain, _ = actuator._open_save(raw)  # noqa: SLF001
    text = plain.decode("utf-8")
    doc = Document.parse(text)
    busy = actuator.active_jobs(doc)
    if busy:
        raise SaveEditorError("The save has an active delivery; loading an edited save would cancel it.")
    truck = _player_truck(doc)
    lines = text.splitlines(keepends=True)
    want: dict[int, tuple[str, str]] = {}            # line -> (field name, new value)
    for name, fields in truck.fields.items():
        for f in fields:
            v = f.value.strip()
            if pick(name, v):
                want[f.line] = (name, value_for(name))
    if not want:
        raise SaveEditorError("Nothing to change on the truck (fields not found - share a save export so I can map them).")
    before: dict[str, str] = {}
    for line, (name, newval) in want.items():
        m = re.match(r"^(\s*" + re.escape(name.replace("[", r"\[").replace("]", r"\]")) + r"\s*:\s*)(\S+)(.*?)(\r?\n?)$",
                     lines[line], re.S)
        if not m:
            # name may contain regex-special brackets; rebuild from the parsed field name directly
            m = re.match(r"^(\s*\S+\s*:\s*)(\S+)(.*?)(\r?\n?)$", lines[line], re.S)
        if not m:
            raise SaveEditorError(f"Unexpected line for {name}")
        before[name] = m.group(2)
        lines[line] = m.group(1) + newval + m.group(3) + m.group(4)
    new_plain = _drop_hash("".join(lines).encode("utf-8"))
    backup = game_sii.with_name(f"game.sii.truckdbg-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(game_sii, backup)
    actuator._atomic_bytes_write(game_sii, new_plain)  # noqa: SLF001
    check = read_truck(game_sii)["values"]
    bad = {name: (newval, check.get(name)) for line, (name, newval) in want.items() if check.get(name) != newval}
    if bad:
        raise SaveEditorError(f"Verification failed: {bad}; backup kept at {backup}")
    return {"changed": len(want), "backup": str(backup)}


def set_fuel(game_sii: Path, relative: float) -> dict:
    relative = max(0.0, min(1.0, float(relative)))
    s = "1" if relative >= 0.999 else f"{relative:.4f}".rstrip("0").rstrip(".")
    return _write(game_sii, lambda n, v: n == "fuel_relative", lambda n: s)


def repair(game_sii: Path) -> dict:
    return _write(game_sii, lambda n, v: _is_wear(n, v), lambda n: "0.0")


def damage(game_sii: Path, level: float = DAMAGE_LEVEL) -> dict:
    level = max(0.0, min(1.0, float(level)))
    s = f"{level:.4f}".rstrip("0").rstrip(".")
    return _write(game_sii, lambda n, v: _is_wear(n, v), lambda n: s)
