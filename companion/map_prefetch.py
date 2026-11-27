"""2026-11-06 (the maintainer: "download all the tiles in the background - ask for them by itself, not wait for my zoom"): our
base map's tiles (ofm_tiles.py) drawn ahead of time into the app's tile cache, so the map opens and zooms at once.

Every tile of every zoom of North America is millions of tiles (z12 alone ~500 000 for the game's area) - so, in this
order, again and again:
  1. around the truck: street level (z10-z14) within a few km, wider at the lower zooms;
  2. where the map was last left (map_view): its zoom and the next two;
  3. the whole game area (the game's cities, city_coords.json, plus a margin) at z3-z9 - about 11 000 tiles a style,
     nearest to the truck first.
A tile already in the cache (and fresh) is skipped. The styles are the ones the map shows: light + dark while day /
night is automatic, else the one chosen; the satellite's road lines. One background thread, below normal priority;
slow while ATS runs (a tile every 1.5 s), quick while it is closed. Off: settings map_prefetch = False."""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

from . import ofm_tiles

AREA_MAXZ = 9                      # the whole area down to here
TRUCK_RINGS = {14: 1, 13: 2, 12: 2, 11: 3, 10: 3}   # zoom -> tiles each side of the truck's tile
REPLAN_S = 60.0
MOVED_TILES_Z12 = 2                # a new plan when the truck moved this many z12 tiles

_STARTED = threading.Lock()
_THREAD: "Prefetcher | None" = None


def tile_of(lat: float, lon: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    lat = max(-85.0511, min(85.0511, lat))
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def area_box(margin: float = 1.0) -> tuple[float, float, float, float] | None:
    """(south, west, north, east) of the game's cities (data/city_coords.json), with a margin in degrees."""
    try:
        d = json.loads((Path(__file__).resolve().parent / "data" / "city_coords.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pts = [v for v in (d.values() if isinstance(d, dict) else d)
           if isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(c, (int, float)) for c in v[:2])]
    if not pts:
        return None
    la, lo = [p[0] for p in pts], [p[1] for p in pts]
    return min(la) - margin, min(lo) - margin, max(la) + margin, max(lo) + margin


def area_tiles(box, z: int) -> list[tuple[int, int]]:
    s, w, n, e = box
    x0, y0 = tile_of(n, w, z)
    x1, y1 = tile_of(s, e, z)
    return [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def ring(lat: float, lon: float, z: int, r: int) -> list[tuple[int, int]]:
    cx, cy = tile_of(lat, lon, z)
    n = 2 ** z
    return [(x % n, y) for y in range(cy - r, cy + r + 1) for x in range(cx - r, cx + r + 1) if 0 <= y < n]


def styles_for(get) -> list[str]:
    """The styles the map shows with these settings (get: settings.get)."""
    base = get("map_base") or "dark"
    if base == "satellite":
        return ["roads"]
    if get("map_night_auto") and base in ("dark", "light"):
        return ["light", "dark"]
    return ["dark" if base == "dark" else "light"]


def plan(truck, view, box, styles) -> list[str]:
    """Our tile addresses in the order to draw them (duplicates out)."""
    want: list[tuple[int, int, int]] = []
    if truck:
        for z, r in sorted(TRUCK_RINGS.items(), reverse=True):
            want += [(z, x, y) for x, y in ring(truck[0], truck[1], z, r)]
    if view:
        for z in range(view["zoom"], min(view["zoom"] + 2, 14) + 1):
            r = 3 + (z - view["zoom"]) * 3              # about the window at its zoom, more at the next ones
            want += [(z, x, y) for x, y in ring(view["lat"], view["lon"], z, r)]
    if box:
        here = truck or (view and (view["lat"], view["lon"]))
        for z in range(3, AREA_MAXZ + 1):
            ts = area_tiles(box, z)
            if here:
                hx, hy = tile_of(here[0], here[1], z)
                ts.sort(key=lambda t: (t[0] - hx) ** 2 + (t[1] - hy) ** 2)
            want += [(z, x, y) for x, y in ts]
    seen, out = set(), []
    for z, x, y in want:
        for st in styles:
            u = f"{ofm_tiles.PREFIX}{st}/{z}/{x}/{y}.png"
            if u not in seen:
                seen.add(u)
                out.append(u)
    return out


def _below_normal():
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetThreadPriority(k.GetCurrentThread(), -1)        # THREAD_PRIORITY_BELOW_NORMAL
    except Exception:  # noqa: BLE001 - not Windows / no ctypes: normal priority
        pass


class Prefetcher(threading.Thread):
    def __init__(self, cache, get, truck, ats_running, log=lambda m: None):
        super().__init__(name="map-prefetch", daemon=True)
        self.cache, self.get, self.truck, self.ats_running, self.log = cache, get, truck, ats_running, log
        self.stop = threading.Event()
        self.done = 0

    def _fresh(self, url: str, now: float) -> bool:
        from .tile_cache import fresh
        try:
            return fresh(self.cache.path(url).stat().st_mtime, 30 * 86400, False, now)
        except OSError:
            return False

    def run(self):
        _below_normal()
        box = area_box()
        todo, made_at, made_for, fails = [], 0.0, None, 0
        while not self.stop.is_set():
            if self.get("map_prefetch") is False:
                self.stop.wait(60)
                continue
            try:
                truck = self.truck()
            except Exception:  # noqa: BLE001 - no position yet
                truck = None
            from .map_view import clean_view
            view = clean_view(self.get("map_view"))
            styles = styles_for(self.get)
            key = (tile_of(*truck, 12) if truck else None, json.dumps(view, sort_keys=True), tuple(styles))
            now = time.time()
            moved = made_for is None or key[1:] != made_for[1:] or (
                key[0] and made_for[0] and max(abs(key[0][0] - made_for[0][0]), abs(key[0][1] - made_for[0][1])) >= MOVED_TILES_Z12)
            if moved or now - made_at > REPLAN_S or not todo:
                todo = [u for u in plan(truck, view, box, styles) if not self._fresh(u, now)]
                made_at, made_for = now, key
                if not todo:                              # all there: look again later
                    self.stop.wait(REPLAN_S)
                    continue
            url = todo.pop(0)
            try:
                got = self.cache.get(url)
            except Exception:  # noqa: BLE001
                got = None
            if got is None:
                fails += 1
                if fails >= 5:                            # offline / OpenFreeMap down: try again in a while
                    self.log("Map prefetch: tiles not reachable - again in 5 min")
                    fails = 0
                    todo = []
                    self.stop.wait(300)
                    continue
            else:
                fails = 0
                self.done += 1
                if self.done % 500 == 0:
                    self.log(f"Map prefetch: {self.done} tiles drawn ahead ({len(todo)} left in this plan)")
            try:
                busy = bool(self.ats_running())
            except Exception:  # noqa: BLE001
                busy = True
            self.stop.wait(1.5 if busy else 0.02)


def start(app, cache) -> "Prefetcher | None":
    """Once per run, from the web map's tile cache (ui_web._web_roads)."""
    global _THREAD
    with _STARTED:
        if _THREAD is not None and _THREAD.is_alive():
            return _THREAD
        from . import probe_dashboard, updater

        def truck():
            with probe_dashboard.lock:
                pos = (probe_dashboard.state.get("data") or {}).get("truck.world.placement")
            if pos is None or not hasattr(app, "truck_ll"):
                return None
            ll = app.truck_ll(pos)
            return (float(ll[0]), float(ll[1])) if ll else None
        _THREAD = Prefetcher(cache, app.settings.get, truck, updater.ats_running,
                             log=lambda m: app.root.after(0, lambda: app._log(m)))
        _THREAD.start()
        return _THREAD
