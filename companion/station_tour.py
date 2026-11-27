"""0.74.25.50: the station tour (Dev Tools > STATION TOUR) - the maintainer 2026-11-01: "a teleporter in Dev Tools that takes
me to every kind of gas station and prefab - not every one on the map, but tick off every one that is different".

Map mods reuse the game's own pieces, so a shop door / parking spot / pump marked once per piece holds on every map
that uses it. data/station_tour.json (tools/map/station_tour.py, from the game's own map files) holds one place per
distinct piece: each gas prefab, each shop / canopy model, each 'trigger only' station layout. The core's TELEPORT
(0.9.38: the game's own console "teleport X;Y;Z;A;E", single player only, behind the fade) takes the truck there; the
player ticks what he saw. The ticks stay in <data>/station_tour_marks.json.
0.74.25.52 (core 0.9.40): the console command is "cheat teleport" (a bare "teleport" is unknown to the game); it worked
on a source checkout (with g_developer 1) and is refused while the game is paused (sent from the pause menu it left the game
stuck in pause).
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "station_tour.json"
MARKS = ("ok", "bad", "skip")


def load_stops(path: Path = DATA) -> list[dict]:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in d.get("stops", []) if isinstance(x, dict) and x.get("id")]


class Tour:
    def __init__(self, data_dir: Path, stops: list[dict] | None = None):
        self.path = Path(data_dir) / "station_tour_marks.json"
        self.stops = load_stops() if stops is None else stops
        try:
            m = json.loads(self.path.read_text(encoding="utf-8"))
            self.marks = {k: v for k, v in m.items() if v in MARKS} if isinstance(m, dict) else {}
        except (OSError, ValueError):
            self.marks = {}

    def __len__(self):
        return len(self.stops)

    def clamp(self, i) -> int:
        try:
            i = int(i)
        except (TypeError, ValueError):
            i = 1
        return max(1, min(len(self.stops), i)) if self.stops else 0

    def stop(self, i) -> dict | None:
        i = self.clamp(i)
        return self.stops[i - 1] if i else None

    def mark(self, i, what: str) -> None:
        s = self.stop(i)
        if s is None or what not in MARKS + ("",):
            return
        if what:
            self.marks[s["id"]] = what
        else:
            self.marks.pop(s["id"], None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.marks, indent=1, sort_keys=True), encoding="utf-8")

    def next_open(self, i, step: int = 1) -> int:
        """The next stop (step +1 / -1) not ticked yet, wrapping; the same one when all are ticked."""
        n = len(self.stops)
        if not n:
            return 0
        i = self.clamp(i)
        for k in range(1, n + 1):
            j = (i - 1 + step * k) % n + 1
            if self.stops[j - 1]["id"] not in self.marks:
                return j
        return i

    def counts(self) -> dict:
        c = {m: 0 for m in MARKS}
        ids = {s["id"] for s in self.stops}
        for k, v in self.marks.items():
            if k in ids:
                c[v] += 1
        c["open"] = len(self.stops) - sum(c[m] for m in MARKS)
        return c

    def command(self, i) -> str | None:
        """The core's TELEPORT for stop i (game metres: x, height, z; heading in radians, pitch 0)."""
        stop = self.stop(i)
        if stop is None:
            return None
        return f"TELEPORT {stop['x']:.2f} {stop['h'] + 0.5:.2f} {stop['z']:.2f} {stop.get('a', 0.0):.4f} 0"

    def describe(self, i) -> str:
        stop = self.stop(i)
        if stop is None:
            return "No station tour data."
        i = self.clamp(i)
        c = self.counts()
        mark = {"ok": "ticked OK", "bad": "marked: a problem", "skip": "skipped"}.get(self.marks.get(stop["id"]), "not seen yet")
        where = ", ".join(x for x in (stop.get("city"), stop.get("state")) if x)
        kind = {"prefab": "gas prefab", "trigger": "'trigger only' station", "model": "shop model"}.get(stop.get("kind"), stop.get("kind"))
        r = int(stop.get("reused") or 1)
        reuse = f"its pieces stand in {r} towns" if r >= 2 else "a landmark of this one place"
        return (f"#{i} / {len(self.stops)} - {kind}: {stop.get('name')} - near {where or '?'} - {reuse} - {mark}. "
                f"Seen {c['ok']} OK, {c['bad']} problems, {c['skip']} skipped, {c['open']} to go.")
