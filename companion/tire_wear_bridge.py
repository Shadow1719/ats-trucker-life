"""0.74.25: ETS2 & ATS Tire Wear (Rhaiderr, MIT, github.com/Rhaiderr/ets2-tire-wear) - the maintainer 2026-10-30: "there was
a plugin that also changed the tyres' look when there was a flat - we need that one too".

It is an SCS SDK plugin of its own: worn tread textures by the game's wear, blowouts from 60 % wear (a shredded
texture on the blown wheel, a pull, drag, a speed cap), repaired at a service. We only READ what it writes - nothing of
it is changed, no code of it is in here:
  Documents\\American Truck Simulator\\TireWear\\blowout_state.txt   one line per blown unit: key<TAB>wheel<TAB>wear
  (key = "<unit>|<model>|<plate>", wheel = the telemetry's wheel index, the same index our core's map uses).
With it installed it is the tyres' provider (wear look, blowouts, the pull); our inspection book takes its blowouts:
the driver felt it - that tyre is red in the book, and it thumps hollow at the pre-trip."""
from __future__ import annotations

import os
from pathlib import Path

GAME_DIR = {"ats": "American Truck Simulator", "ets2": "Euro Truck Simulator 2"}


def tire_wear_dir(game: str = "ats", documents: Path | None = None) -> Path:
    docs = documents or Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents"
    return Path(docs) / GAME_DIR.get(game, GAME_DIR["ats"]) / "TireWear"


def installed(plugins_dir: Path | None, game: str = "ats", documents: Path | None = None) -> bool:
    """Its DLL in the game's plugins folder, or its own folder in Documents (it makes it at its first start)."""
    if plugins_dir is not None:
        try:
            if any(p.suffix.lower() == ".dll" and "tire_wear" in p.name.lower() for p in Path(plugins_dir).iterdir()):
                return True
        except OSError:
            pass
    return tire_wear_dir(game, documents).is_dir()


def read_state(path: Path) -> dict:
    """{(unit, key): (wheel, wear)} - unit "truck" / "trailer" (the key's first part); unreadable lines skipped."""
    out = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        f = line.strip().split("\t")
        if len(f) < 2 or not f[0]:
            continue
        try:
            wheel = int(f[1])
            wear = float(f[2]) if len(f) > 2 else 0.0
        except ValueError:
            continue
        unit = "trailer" if f[0].lower().startswith("trailer") else "truck"
        out[(unit, f[0])] = (wheel, wear)
    return out


def zone_of(unit: str, wheel: int, wmap: list, tmap: list) -> str:
    """The core's tyre zone of that wheel ("" = not known)."""
    m = tmap if unit == "trailer" else wmap
    return str(m[wheel]) if isinstance(m, list) and 0 <= wheel < len(m) and m[wheel] else ""


class Watcher:
    """Reads the state file when it changes: what blew since, what was repaired since."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.mtime = None
        self.blown: dict = {}
        self.primed = False

    def poll(self):
        """(new, repaired): lists of (unit, key, wheel). The first read only learns what is there (no news)."""
        try:
            mt = self.path.stat().st_mtime
        except OSError:
            mt = None
        if mt == self.mtime and self.primed:
            return [], []
        self.mtime = mt
        now = read_state(self.path) if mt is not None else {}
        if not self.primed:
            self.primed, self.blown = True, now
            return [], []
        new = [(u, k, w) for (u, k), (w, _x) in now.items() if (u, k) not in self.blown or self.blown[(u, k)][0] != w]
        gone = [(u, k, w) for (u, k), (w, _x) in self.blown.items() if (u, k) not in now or now[(u, k)][0] != w]
        self.blown = now
        return new, gone
