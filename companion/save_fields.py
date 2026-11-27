"""Save editor back end: read and safely change editable values in game.sii.

Editable now: money (bank.money_account), experience (economy.experience_points)
and the six skills (economy.adr bitmask 0-63; long_dist, heavy, fragile, urgent,
mechanical 0-6). Writes follow the path proven in game on ATS 1.60: plaintext
game.sii, the single economy.company_check_hash line removed, refused while a
delivery is active, backup first, atomic replace, re-read verification.
info.sii's load-menu money is updated too.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

from .save_editor_functional.parser import Document, SaveEditorError
from . import save_io

FIELDS = {  # name -> (unit type, min, max)
    "money_account": ("bank", 0, 2_000_000_000),
    "experience_points": ("economy", 0, 2_000_000_000),
    "adr": ("economy", 0, 63),
    "long_dist": ("economy", 0, 6),
    "heavy": ("economy", 0, 6),
    "fragile": ("economy", 0, 6),
    "urgent": ("economy", 0, 6),
    "mechanical": ("economy", 0, 6),
}


_drop_hash = save_io.drop_hash


def _units(doc: Document) -> dict:
    economy = doc.one("economy")
    bank, _ = doc.money_account()
    return {"economy": economy, "bank": bank}


def read_fields(game_sii: Path) -> dict:
    plain, header = save_io.open_save(Path(game_sii).read_bytes())
    doc = Document.parse(plain.decode("utf-8"))
    units = _units(doc)
    values = {}
    for name, (utype, _, _) in FIELDS.items():
        f = units[utype].first(name)
        values[name] = int(f.value) if f and re.fullmatch(r"-?\d+", f.value.strip()) else None
    return {"values": values, "active_jobs": save_io.active_jobs(doc),
            "format": "encrypted" if header else "plaintext"}


def write_fields(game_sii: Path, changes: dict) -> dict:
    game_sii = Path(game_sii)
    for name, value in changes.items():
        if name not in FIELDS:
            raise SaveEditorError(f"Unknown field {name}")
        _, lo, hi = FIELDS[name]
        if not isinstance(value, int) or not lo <= value <= hi:
            raise SaveEditorError(f"{name} must be an integer between {lo} and {hi}")
    raw = game_sii.read_bytes()
    plain, _ = save_io.open_save(raw)
    text = plain.decode("utf-8")
    doc = Document.parse(text)
    busy = save_io.active_jobs(doc)
    if busy:
        raise SaveEditorError("The save has an active delivery; loading an edited save would cancel it.")
    units = _units(doc)
    lines = text.splitlines(keepends=True)
    before = {}
    for name, value in changes.items():
        f = units[FIELDS[name][0]].first(name)
        if f is None:
            raise SaveEditorError(f"{name} not found in the save")
        before[name] = int(f.value)
        m = re.match(r"^(\s*" + re.escape(name) + r"\s*:\s*)(\S+)(.*?)(\r?\n?)$", lines[f.line], re.S)
        if not m:
            raise SaveEditorError(f"Unexpected line for {name}")
        lines[f.line] = m.group(1) + str(value) + m.group(3) + m.group(4)
    new_plain = _drop_hash("".join(lines).encode("utf-8"))
    backup = game_sii.with_name(f"game.sii.editor-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(game_sii, backup)
    save_io.atomic_write(game_sii, new_plain)
    check = read_fields(game_sii)["values"]
    bad = {k: (v, check.get(k)) for k, v in changes.items() if check.get(k) != v}
    if bad:
        raise SaveEditorError(f"Verification failed: {bad}; backup kept at {backup}")
    if "money_account" in changes and game_sii.with_name("info.sii").is_file():
        from .save_slot_tools import update_info
        update_info(game_sii.with_name("info.sii"), money=changes["money_account"], write_format="plaintext")
    return {"before": before, "after": changes, "backup": str(backup)}


# 2026-11-03: the unlocks moved to save_unlocks.py (the Open world addon); the old callers import them from here
from .save_unlocks import UNLOCKS, unlock_preview, write_unlocks  # noqa: E402,F401
