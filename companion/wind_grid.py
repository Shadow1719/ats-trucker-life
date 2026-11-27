"""0.74.26 (the maintainer 2026-11-02: "something like the weather sites' wind + temperature map on ours - so you know what to
expect on the way"): the wind at 10 m and the temperature at 2 m over North America, from NOAA's GFS model (public
domain) through the PacIOOS ERDDAP server (0.5 deg grid, 3-hourly steps, read every 1 deg). Pure logic: the request,
the grid, a value anywhere (bilinear), what the road ahead holds (crosswind / headwind against the way you drive,
freezing). wind_ui.py fetches it and gives it to the map; common/map.js draws it."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass

ERDDAP = "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.csv"
SOURCE = "Wind & temperature: NOAA GFS via PacIOOS ERDDAP"
# the maintainer: "it is not over the whole globe" - two grids: North America every 1 deg (where the trucks are), the whole
# world every 1.5 deg (the rest of the map; ETS2 later). The map takes the fine one where it has it.
REGIONS = (("na", (15, 72), (190, 310), 2),          # 0..360 east: -170 .. -50; every 2nd point of 0.5 deg = 1 deg
           ("world", (-80, 85), (0, 359.5), 3))      # every 3rd point = 1.5 deg
LAT, LON, STRIDE = REGIONS[0][1], REGIONS[0][2], REGIONS[0][3]
STEP_S = 3 * 3600               # GFS steps on the server


def step_time(now: float | None = None) -> str:
    """The model step nearest to now, as ERDDAP wants it."""
    now = time.time() if now is None else now
    t = round(now / STEP_S) * STEP_S
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def url(when: str, region: str = "na") -> str:
    _rid, lat, lon, stride = next(r for r in REGIONS if r[0] == region)
    sel = f"[({when})][({lat[0]}):{stride}:({lat[1]})][({lon[0]}):{stride}:({lon[1]})]"
    q = ",".join(v + sel for v in ("ugrd10m", "vgrd10m", "tmp2m"))
    return ERDDAP + "?" + q.replace("[", "%5B").replace("]", "%5D")


@dataclass
class Grid:
    time: str
    lats: list            # ascending
    lons: list            # ascending, -180..180
    u: list               # m/s east, [iy][ix]
    v: list               # m/s north
    t: list               # deg C

    @property
    def nx(self) -> int:
        return len(self.lons)

    @property
    def ny(self) -> int:
        return len(self.lats)

    @property
    def wrap(self) -> bool:
        """Round the whole globe: the last column joins the first across 180 deg."""
        return len(self.lons) > 2 and self.lons[-1] - self.lons[0] + (self.lons[1] - self.lons[0]) >= 359.9

    def sample(self, lat: float, lon: float):
        """(u, v, temp C) at a point, bilinear; None outside the grid."""
        la, lo = self.lats, self.lons
        if not la[0] <= lat <= la[-1]:
            return None
        step = (lo[-1] - lo[0]) / (len(lo) - 1)
        if self.wrap:
            fx = ((lon - lo[0]) % 360) / step
            x0 = int(fx) % len(lo)
            x1 = (x0 + 1) % len(lo)
            dx = fx - int(fx)
        else:
            if not lo[0] <= lon <= lo[-1]:
                return None
            fx = (lon - lo[0]) / step
            x0 = min(int(fx), len(lo) - 2)
            x1, dx = x0 + 1, fx - x0
        fy = (lat - la[0]) / (la[-1] - la[0]) * (len(la) - 1)
        y0 = min(int(fy), len(la) - 2)
        dy = fy - y0

        def bil(a):
            return (a[y0][x0] * (1 - dx) * (1 - dy) + a[y0][x1] * dx * (1 - dy)
                    + a[y0 + 1][x0] * (1 - dx) * dy + a[y0 + 1][x1] * dx * dy)
        return bil(self.u), bil(self.v), bil(self.t)

    def web(self) -> dict:
        """For the map page: the grid, rounded (km/h is the page's business)."""
        return {"time": self.time, "lat0": self.lats[0], "lat1": self.lats[-1], "lon0": self.lons[0],
                "lon1": self.lons[-1], "nx": self.nx, "ny": self.ny, "source": SOURCE, "wrap": self.wrap,
                "u": [round(x, 1) for row in self.u for x in row], "v": [round(x, 1) for row in self.v for x in row],
                "t": [round(x, 1) for row in self.t for x in row]}


def parse(raw) -> Grid:
    """ERDDAP's table -> a Grid (columns: time, latitude, longitude, ugrd10m, vgrd10m, tmp2m). CSV (a header row,
    a units row) or JSON ({"table": {"columnNames", "rows"}})."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if isinstance(raw, str) and not raw.lstrip().startswith("{"):
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        cols = lines[0].split(",")
        rows = []
        for ln in lines[2:]:
            f = ln.split(",")
            rows.append([f[0]] + [float(x) if x not in ("", "NaN") else None for x in f[1:]])
    else:
        d = json.loads(raw) if isinstance(raw, str) else raw
        cols, rows = d["table"]["columnNames"], d["table"]["rows"]
    ix = {c: cols.index(c) for c in ("time", "latitude", "longitude", "ugrd10m", "vgrd10m", "tmp2m")}
    lats = sorted({float(r[ix["latitude"]]) for r in rows})
    lons = sorted({(float(r[ix["longitude"]]) + 180) % 360 - 180 for r in rows})
    ly, lx = {v: i for i, v in enumerate(lats)}, {v: i for i, v in enumerate(lons)}
    u = [[0.0] * len(lons) for _ in lats]
    v = [[0.0] * len(lons) for _ in lats]
    t = [[0.0] * len(lons) for _ in lats]
    for r in rows:
        y, x = ly[float(r[ix["latitude"]])], lx[(float(r[ix["longitude"]]) + 180) % 360 - 180]
        u[y][x] = float(r[ix["ugrd10m"]] or 0.0)
        v[y][x] = float(r[ix["vgrd10m"]] or 0.0)
        tk = r[ix["tmp2m"]]
        t[y][x] = float(tk) - 273.15 if tk is not None else 0.0
    return Grid(str(rows[0][ix["time"]]) if rows else "", lats, lons, u, v, t)


def bearing(a, b) -> float:
    """Degrees from north, a -> b ((lat, lon))."""
    la1, la2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    y = math.sin(dl) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def km(a, b) -> float:
    la1, la2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def from_dir(u: float, v: float) -> str:
    """Where the wind blows FROM, as a compass point."""
    deg = (math.degrees(math.atan2(-u, -v)) + 360) % 360
    return COMPASS[int((deg + 22.5) // 45) % 8]


def sample_any(grids, lat: float, lon: float):
    """The first grid that has the point (the fine one first)."""
    for g in (grids if isinstance(grids, (list, tuple)) else (grids,)):
        s = g.sample(lat, lon) if g is not None else None
        if s is not None:
            return s
    return None


def ahead(grid, path: list, every_km: float = 40.0) -> dict | None:
    """What the road holds along path [(lat, lon), ...]: the strongest crosswind (km/h, from where, how far on),
    the mean head / tail wind, the coldest / warmest, freezing. None when the path is off the grid."""
    pts = []
    for a, b in zip(path, path[1:]):
        d = km(a, b)
        n = max(1, int(d // every_km))
        brg = bearing(a, b)
        for i in range(n):
            f = i / n
            pts.append(((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), brg))
    if path:
        pts.append((path[-1], bearing(path[-2], path[-1]) if len(path) > 1 else 0.0))
    done, best, head, temps, dist = 0.0, None, [], [], 0.0
    prev = None
    for (p, brg) in pts:
        if prev is not None:
            dist += km(prev, p)
        prev = p
        s = sample_any(grid, *p)
        if s is None:
            continue
        u, v, tc = s
        r = math.radians(brg)
        along = u * math.sin(r) + v * math.cos(r)          # + = blowing the way you drive (tailwind)
        cross = abs(u * math.cos(r) - v * math.sin(r))
        temps.append(tc)
        head.append(along)
        kmh = cross * 3.6
        if best is None or kmh > best[0]:
            best = (kmh, from_dir(u, v), dist)
        done += 1
    if not done:
        return None
    mean_along = sum(head) / len(head) * 3.6
    return {"cross_kmh": round(best[0]), "cross_from": best[1], "cross_at_km": round(best[2]),
            "along_kmh": round(mean_along), "tmin": round(min(temps), 1), "tmax": round(max(temps), 1),
            "freezing": min(temps) <= 0.5, "km": round(dist)}


def summary_text(a: dict | None, metric: bool = True) -> list[str]:
    """Two or three short lines for the map / the Dashboard."""
    if not a:
        return []
    sp = (lambda k: f"{k} km/h") if metric else (lambda k: f"{round(k / 1.609)} mph")
    dist = (lambda k: f"{k} km") if metric else (lambda k: f"{round(k / 1.609)} mi")
    deg = (lambda c: f"{c:.0f} °C") if metric else (lambda c: f"{c * 9 / 5 + 32:.0f} °F")
    out = []
    if a["cross_kmh"] >= 25:
        out.append(f"Crosswind up to {sp(a['cross_kmh'])} from the {a['cross_from']}, about {dist(a['cross_at_km'])} on")
    else:
        out.append(f"Light crosswinds (at most {sp(a['cross_kmh'])})")
    if abs(a["along_kmh"]) >= 10:
        out.append(("Tailwind" if a["along_kmh"] > 0 else "Headwind") + f" on average {sp(abs(a['along_kmh']))}")
    t = f"{deg(a['tmin'])} to {deg(a['tmax'])}"
    out.append(f"Temperatures {t}" + (" - freezing on the way, watch for ice" if a["freezing"] else ""))
    return out
