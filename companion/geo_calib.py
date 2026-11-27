"""0.69: put the truck on the real map where the game's geography really is.

ats_latlon() is the ATS climate projection: one formula for the whole map. The game map is compressed (~1:20 between
cities, cities larger), so it drifts from the real places by kilometres, sometimes tens. The probe (0.7.4+) writes the
game position of every city once per world (<data>/game_cities.json); data/city_coords.json has the real position of
the same cities. Each city is an anchor: real minus projected. The truck gets the inverse-distance mix of the offsets
of its nearest anchors (in game metres), so at a city it is on the real city and between cities it moves smoothly.

A city is matched by name and by being the nearest same-name real city to its projected point (same-name towns are
hundreds of km apart); a match further than 150 km is not trusted. No file / no anchors = the plain projection.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from .geo import DATA, norm
from .radar_weather import ats_latlon

K = 6                     # anchors mixed for one position
MAX_MATCH_KM = 150


def _km(a, b):
    return math.hypot((a[0] - b[0]) * 111.0, (a[1] - b[1]) * 111.0 * math.cos(math.radians((a[0] + b[0]) / 2)))


def _one_edit(a: str, b: str) -> bool:
    """a and b differ by at most one inserted, deleted or changed character."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = diff = 0
    while i < len(a) and j < len(b):
        if a[i] != b[j]:
            diff += 1
            if diff > 1:
                return False
            if len(a) == len(b):
                i += 1
            j += 1
            continue
        i += 1
        j += 1
    return diff + (len(b) - j) <= 1


class Calibration:
    def __init__(self, data_dir: Path | None = None):
        base = Path(data_dir) if data_dir else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ATSDriverExpenses"
        self.file = base / "game_cities.json"
        self.stamp = None
        self.anchors: list[tuple[float, float, float, float]] = []      # game x, game z, d lat, d lon
        self.real: dict[str, list] = {}
        try:
            for k, v in json.loads((DATA / "city_coords.json").read_text(encoding="utf-8")).items():
                self.real.setdefault(norm(k.split("/", 2)[2]), []).append(v)
        except (OSError, ValueError):
            pass

    def _near_names(self, key: str) -> list:
        """2026-11-05 (the maintainer's CanaMania "Russel" = the real "Russell"): one letter more, less or changed - only for
        names of 5+ letters; the 150 km rule then keeps a look-alike town elsewhere out."""
        if len(key) < 5:
            return []
        out = []
        for k, v in self.real.items():
            if abs(len(k) - len(key)) <= 1 and _one_edit(k, key):
                out += v
        return out

    def refresh(self) -> int:
        """Reload the probe's city file when it changed; returns the number of anchors."""
        try:
            st = self.file.stat()
        except OSError:
            return len(self.anchors)
        stamp = (st.st_size, int(st.st_mtime))
        if stamp == self.stamp:
            return len(self.anchors)
        self.stamp = stamp
        try:
            cities = json.loads(self.file.read_text(encoding="utf-8")).get("cities") or []
        except (OSError, ValueError):
            return len(self.anchors)
        out = []
        for c in cities:
            x, z, name = c.get("x"), c.get("z"), c.get("n")
            if not isinstance(x, (int, float)) or not isinstance(z, (int, float)) or not name:
                continue
            proj = ats_latlon([x, 0.0, z])
            cands = self.real.get(norm(name)) or self._near_names(norm(name))
            if not proj or not cands:
                continue
            best = min(cands, key=lambda r: _km(proj, r))
            if _km(proj, best) > MAX_MATCH_KM:
                continue
            out.append((float(x), float(z), best[0] - proj[0], best[1] - proj[1]))
        self.anchors = out
        return len(out)

    def latlon(self, position) -> list | None:
        """The truck's real-map [lat, lon]: a local fit on the nearest cities (scale + turn + shift), else the mixed
        offsets of the nearest cities. Measured on the player's 866 cities (leave-one-out, between cities): plain
        projection 17.7 km median, offsets 16.2, local fit 14.0 - the game's cities are placed by hand, ~15 km of
        their own each way, so between cities no formula does much better (the game's roads, , will)."""
        proj = ats_latlon(position)
        if not proj or not self.anchors:
            return proj
        x, z = float(position[0]), float(position[2])
        fit = self._affine(x, z)
        if fit is not None:
            return fit
        near = sorted(self.anchors, key=lambda a: (a[0] - x) ** 2 + (a[1] - z) ** 2)[:K]
        ws = [1.0 / ((a[0] - x) ** 2 + (a[1] - z) ** 2 + 250.0 ** 2) for a in near]     # 250 m: no blow-up at a city
        sw = sum(ws)
        dlat = sum(w * a[2] for w, a in zip(ws, near)) / sw
        dlon = sum(w * a[3] for w, a in zip(ws, near)) / sw
        return [proj[0] + dlat, proj[1] + dlon]

    def _affine(self, x: float, z: float, k: int = 10):
        """Weighted least squares on the k nearest cities: real lat / lon = a*u + b*v + c (u, v = game metres)."""
        if len(self.anchors) < k:
            return None
        near = sorted(self.anchors, key=lambda a: (a[0] - x) ** 2 + (a[1] - z) ** 2)[:k]
        cx = sum(a[0] for a in near) / k
        cz = sum(a[1] for a in near) / k
        out = []
        for col in (0, 1):
            ata = [[0.0] * 3 for _ in range(3)]
            aty = [0.0] * 3
            for a in near:
                w = 1.0 / (math.hypot(a[0] - x, a[1] - z) + 2000.0)
                real = ats_latlon([a[0], 0.0, a[1]])
                y = (real[col] + a[2 + col]) * w
                r = [(a[0] - cx) / 1e4 * w, (a[1] - cz) / 1e4 * w, w]
                for i in range(3):
                    aty[i] += r[i] * y
                    for j in range(3):
                        ata[i][j] += r[i] * r[j]
            m = [row[:] + [v] for row, v in zip(ata, aty)]
            for i in range(3):
                piv = max(range(i, 3), key=lambda q: abs(m[q][i]))
                m[i], m[piv] = m[piv], m[i]
                if abs(m[i][i]) < 1e-15:
                    return None
                for q in range(3):
                    if q != i:
                        f = m[q][i] / m[i][i]
                        for c in range(i, 4):
                            m[q][c] -= f * m[i][c]
            coef = [m[i][3] / m[i][i] for i in range(3)]
            out.append(coef[0] * (x - cx) / 1e4 + coef[1] * (z - cz) / 1e4 + coef[2])
        return out
