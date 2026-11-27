"""0.69.9: which map archive covers which part of the map (the player: "see the active mods once, then you know where
to look").

A map archive's sector files are map/<map>/sec-XXXX-YYYY.base (one square of the game map each); their names alone
say what area the base map, a DLC or a map mod covers - nothing is opened. Listed once per archive and kept in
<data>/map_coverage.json by path + size + date, so a new / changed / removed mod is the only thing read again.
owner(x, z) = the archive that defines the sector under that game position (the last one in load order: mods over
DLC over the base map). The next step reads the roads of exactly those sectors.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .ui_util import atomic_write_json
from .game_files import ATS, MODS, Source

SECTOR_M = 4000.0                                   # one map sector is 4 km of game world
SEC = re.compile(r"sec([+-]\d{4})([+-]\d{4})\.base$")


def candidates(ats: Path = ATS, mods: Path = MODS) -> list[Path]:
    """The base map, the DLC, then the mods (mod folder + Workshop), in the game's usual order."""
    from .mod_sources import _active, workshop_package
    active = _active()                              # mods on in the last game session (None = unknown: all)
    out = [p for p in [Path(ats) / "base_map.scs"] if p.is_file()]
    out += sorted(Path(ats).glob("dlc_*.scs"))
    if Path(mods).is_dir():
        out += sorted(p for p in Path(mods).iterdir() if p.suffix.lower() in (".scs", ".zip")
                      and not p.name.lower().startswith("zz_trucker_life")
                      and (active is None or p.stem.lower() in active))
    ws = Path(ats).parents[1] / "workshop" / "content" / "270880"
    if ws.is_dir():
        for d in sorted(x for x in ws.iterdir() if x.is_dir()):
            if active is None or workshop_package(d.name) in active or d.name in active:
                out += sorted(d.rglob("*.scs"))
    return out


def sectors(src: Source) -> dict[str, list]:
    """{map name: [[sx, sy], ...]} from the sector file names of one archive."""
    out: dict[str, list] = {}
    if src.hfs is not None:
        r = src.hfs.listdir("map")
        for m in (r[0] if r else []):
            sub = src.hfs.listdir(f"map/{m}")
            for f in (sub[1] if sub else []):
                k = SEC.match(f)
                if k:
                    out.setdefault(m, []).append([int(k.group(1)), int(k.group(2))])
    elif src.zip is not None:
        for n in src.zip.namelist():
            parts = n.split("/")
            if len(parts) == 3 and parts[0] == "map":
                k = SEC.match(parts[2])
                if k:
                    out.setdefault(parts[1], []).append([int(k.group(1)), int(k.group(2))])
    return out


class Coverage:
    def __init__(self, data_dir: Path):
        self.file = Path(data_dir) / "map_coverage.json"
        try:
            self.cache = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        self.order: list[str] = []                   # archive keys in load order
        self.grid: dict[tuple, str] = {}             # (sx, sy) -> archive name (the winner)

    def scan(self, paths: list[Path] | None = None) -> dict:
        """List the sectors of every archive not seen before (or changed); returns {read, kept, archives, sectors}."""
        paths = candidates() if paths is None else paths
        read, keep, order = 0, {}, []
        for p in paths:
            try:
                st = p.stat()
            except OSError:
                continue
            key = f"{p}|{st.st_size}|{int(st.st_mtime)}"
            entry = self.cache.get(key)
            if entry is None:
                try:
                    src = Source(p)
                    try:
                        entry = {"name": p.name, "maps": sectors(src)}
                    finally:
                        src.close()
                except Exception:  # noqa: BLE001 - an unreadable archive covers nothing
                    entry = {"name": p.name, "maps": {}}
                read += 1
            keep[key] = entry
            order.append(key)
        self.cache, self.order = keep, order
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(self.file, self.cache)
        except OSError:
            pass
        self.grid = {}
        for key in order:
            for _m, secs in (self.cache[key].get("maps") or {}).items():
                for sx, sy in secs:
                    self.grid[(sx, sy)] = self.cache[key]["name"]
        return {"read": read, "kept": len(order) - read, "archives": self.summary(), "sectors": len(self.grid)}

    def summary(self) -> list[tuple[str, int]]:
        """(archive, sectors it wins) for the archives that cover any map, most first."""
        n: dict[str, int] = {}
        for name in self.grid.values():
            n[name] = n.get(name, 0) + 1
        return sorted(n.items(), key=lambda kv: -kv[1])

    def owner(self, x: float, z: float) -> str | None:
        """The archive that defines the map under game position (x, z), None when not known."""
        import math
        return self.grid.get((math.floor(x / SECTOR_M), math.floor(z / SECTOR_M)))
