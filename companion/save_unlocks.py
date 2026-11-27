"""2026-11-03 (open_world.py; the maintainer: "no logic in not being able to buy a truck or travel to another city"): unlock a
profile - every city of its world visited (its garage purchasable, its companies on the map) and every truck dealer
known. Moved out of save_fields.py so the Open world addon carries no money code (save_io.py is the plain I/O).

Only cities that exist in this save's world are used (its garages and companies), so map mods stay consistent. Which
cities have a truck dealer comes from the city table (city_table.py: the dev catalog, else this PC's game files);
recruitment agencies are not in the game's definitions (only on the map), so they are not unlocked here."""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

from . import save_io
from .save_editor_functional.parser import Document, SaveEditorError


UNLOCKS = ("visited_cities", "unlocked_dealers")


def _array(lines: list[str], start: int, end: int, name: str) -> tuple[int, int, list[str]]:
    """(count line, last line, values) of an economy array ``name: N`` + ``name[i]: v``."""
    head = re.compile(r"^\s*" + re.escape(name) + r"\s*:\s*(\d+)")
    item = re.compile(r"^\s*" + re.escape(name) + r"\[\d+\]\s*:\s*(\S+)")
    for i in range(start, end):
        if head.match(lines[i]):
            values, j = [], i + 1
            while j < end and item.match(lines[j]):
                values.append(item.match(lines[j]).group(1))
                j += 1
            return i, j - 1, values
    raise SaveEditorError(f"{name} not found in the save")


def _block(name: str, values: list[str], indent: str, eol: str) -> list[str]:
    return [f"{indent}{name}: {len(values)}{eol}"] + [f"{indent}{name}[{i}]: {v}{eol}" for i, v in enumerate(values)]


def _economy_span(lines: list[str]) -> tuple[int, int]:
    start = next(i for i, l in enumerate(lines) if re.match(r"^\s*economy\s*:", l))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
    return start, end


def _world_cities(text: str) -> set[str]:
    cities = set(re.findall(r"^\s*garages\[\d+\]\s*:\s*garage\.(\w+)", text, re.M))
    cities |= set(re.findall(r"company\.volatile\.[^.\s]+\.(\w+)", text))
    return cities


def _unlock_targets(text: str, cities: dict | None = None) -> dict[str, list[str]]:
    """cities = the city table ({token: {"dealer": bool, ...}}); None = the dev catalog's."""
    if cities is None:
        from . import city_table
        cities = city_table.from_catalog() or {}
    world = _world_cities(text)
    return {"visited_cities": sorted(world),
            "unlocked_dealers": sorted(c for c in world if (cities.get(c) or {}).get("dealer"))}


def unlock_preview(game_sii: Path, cities: dict | None = None) -> dict:
    plain, _ = save_io.open_save(Path(game_sii).read_bytes())
    text = plain.decode("utf-8")
    lines = text.splitlines(keepends=True)
    start, end = _economy_span(lines)
    targets = _unlock_targets(text, cities)
    out = {"active_jobs": save_io.active_jobs(Document.parse(text))}
    for name in UNLOCKS:
        have = _array(lines, start, end, name)[2]
        out[name] = {"now": len(have), "available": len(set(have) | set(targets[name])),
                     "new": sorted(set(targets[name]) - set(have))}
    return out


def write_unlocks(game_sii: Path, which: tuple[str, ...], cities: dict | None = None) -> dict:
    game_sii = Path(game_sii)
    which = tuple(w for w in which if w in UNLOCKS)
    if not which:
        raise SaveEditorError("Nothing selected to unlock")
    plain, _ = save_io.open_save(game_sii.read_bytes())
    text = plain.decode("utf-8")
    if save_io.active_jobs(Document.parse(text)):
        raise SaveEditorError("The save has an active delivery; loading an edited save would cancel it.")
    lines = text.splitlines(keepends=True)
    targets = _unlock_targets(text, cities)
    before, after = {}, {}
    # bottom-up so earlier line numbers stay valid; visited_cities_count runs parallel to visited_cities
    edits = []
    start, end = _economy_span(lines)
    for name in which:
        first, last, have = _array(lines, start, end, name)
        merged = have + [c for c in targets[name] if c not in have]
        before[name], after[name] = len(have), len(merged)
        m = re.match(r"^(\s*)\S.*?(\r?\n)?$", lines[first], re.S)
        indent, eol = m.group(1), m.group(2) or "\n"
        edits.append((first, last, _block(name, merged, indent, eol)))
        if name == "visited_cities":
            cf, cl, counts = _array(lines, start, end, "visited_cities_count")
            if len(counts) != len(have):
                raise SaveEditorError("visited_cities and visited_cities_count differ in length; not touching them")
            edits.append((cf, cl, _block("visited_cities_count", counts + ["1"] * (len(merged) - len(have)), indent, eol)))
    for first, last, block in sorted(edits, reverse=True):
        lines[first:last + 1] = block
    new_plain = save_io.drop_hash("".join(lines).encode("utf-8"))
    backup = game_sii.with_name(f"game.sii.editor-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(game_sii, backup)
    save_io.atomic_write(game_sii, new_plain)
    check = unlock_preview(game_sii, cities)
    bad = {n: (after[n], check[n]["now"]) for n in which if check[n]["now"] != after[n] or check[n]["new"]}
    if bad:
        raise SaveEditorError(f"Verification failed: {bad}; backup kept at {backup}")
    return {"before": before, "after": after, "backup": str(backup)}
