"""0.69: the roads you really drove, as a line on the maps (radar map window and the in-game phone).

A point every ~0.4 real km of the calibrated position (geo_calib), per profile, in <data>/trail.json (the last 6,000
points, a few thousand km). A ferry / teleport (a jump over 30 km) starts a new piece of line instead of drawing
across the sea. It shows the game's own roads where you went - the real-map roads underneath stay real.

0.69.13: each point keeps the game position too ([lat, lon, x, z]) and is placed again with the calibration of NOW when
drawn - points made with an older calibration sat off the roads and off the truck (the player's screenshots). Points
from before (no game position) are not drawn.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

STEP_KM, JUMP_KM, KEEP = 0.4, 30.0, 6000


def _km(a, b):
    return math.hypot((a[0] - b[0]) * 111.0, (a[1] - b[1]) * 111.0 * math.cos(math.radians((a[0] + b[0]) / 2)))


class Trail:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.profile, self.pts, self.dirty, self.saved_at = None, [], False, 0.0
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.profile, self.pts = d.get("profile"), [p if p is None else list(p) for p in d.get("pts") or []]
        except (OSError, ValueError):
            pass

    def add(self, ll, profile: str | None, now: float | None = None, game=None) -> bool:
        if not ll:
            return False
        if profile and profile != self.profile:
            self.profile, self.pts, self.dirty = profile, [], True
        last = next((p for p in reversed(self.pts) if p), None)
        if last is not None:
            d = _km(last, ll)
            if d < STEP_KM:
                return False
            if d > JUMP_KM:
                self.pts.append(None)                       # a ferry / teleport: a new piece of line
        pt = [round(ll[0], 5), round(ll[1], 5)]
        if game is not None:
            pt += [round(float(game[0]), 1), round(float(game[1]), 1)]
        self.pts.append(pt)
        if len(self.pts) > KEEP:
            self.pts = self.pts[-KEEP:]
        self.dirty = True
        now = time.monotonic() if now is None else now
        if now - self.saved_at > 60:
            self.save(now)
        return True

    def save(self, now: float | None = None):
        if not self.dirty:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"profile": self.profile, "pts": self.pts}), encoding="utf-8")
            tmp.replace(self.path)
            self.dirty = False
            self.saved_at = time.monotonic() if now is None else now
        except OSError:
            pass

    def recent(self, km: float = 500.0, most: int = 800, project=None) -> list:
        """The last `km` of line (None = a break), thinned to at most `most` points. project(x, z) -> [lat, lon]:
        placed with the calibration of now (a point without a game position is left out)."""
        pts = self.pts
        if project is not None:
            pts = []
            for p in self.pts:
                q = project(p[2], p[3]) if p is not None and len(p) >= 4 else None
                if q:
                    pts.append([round(q[0], 5), round(q[1], 5)])
                elif pts and pts[-1] is not None:
                    pts.append(None)
        out, total, prev = [], 0.0, None
        for p in reversed(pts):
            if p is not None and prev is not None:
                total += _km(p, prev)
                if total > km:
                    break
            out.append(p)
            prev = p if p is not None else None
        out.reverse()
        if len(out) > most:
            step = len(out) / most
            out = [out[int(i * step)] for i in range(most)] + [out[-1]]
        return out
