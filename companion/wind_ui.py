"""0.74.26: the wind / temperature layer's side in the app (wind_grid.py): the grids (North America every 1 deg, the
whole world every 1.5 deg) fetched in the background when the model step changes (every 3 h; kept in
<data>/wind_grid.json across starts), served to the map at /api/wind, and what the road ahead holds (the truck -> the
job's end) for the map's panel and the Dashboard.
Needs: self.settings, self.data_dir, self._log, probe_dashboard, self._map_pts / self.truck_ll (live_ui)."""
from __future__ import annotations

import json
import threading
import time
import urllib.request

from . import probe_dashboard
from . import wind_grid as wg

RETRY_S = 15 * 60
# 0.74.25.76 (the maintainer's wind test 2026-11-03, core WINDTYPE): the game's wind type sways the trees and the grass - 1
# barely, 2 a little more, 4 the most (a few tens of cm at the crown), 3 looks still, so it is never used. The real
# wind at the truck (km/h, 10 m) picks it, on the Beaufort steps: < 6 calm, light up to 20, moderate up to 39, strong
# from 39 (Beaufort 6) - or gusts from 62 (Beaufort 8).
SWAY = ((39.0, 4), (20.0, 2), (6.0, 1))
GUST_STRONG = 62.0


def sway_level(kmh, gust=None) -> int | None:
    """The game's wind type for the real wind; None without a reading."""
    if not isinstance(kmh, (int, float)):
        return None
    if isinstance(gust, (int, float)) and gust >= GUST_STRONG:
        return 4
    return next((level for speed, level in SWAY if kmh >= speed), 0)


class WindMixin:
    def _wind_wanted(self) -> bool:
        s = self.settings
        return s.get("wx_source") == "live" and s.get("map_on") is not False

    def _wind_grids(self) -> list:
        return [g for g in (getattr(self, "_winds", None) or []) if g is not None]

    def _sway_tick(self):
        """The trees' sway follows the real wind (core WINDTYPE): sent when the step changes or the game connects
        again (a new game starts with its own wind type); switched off / not LIVE = the game's own one back."""
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        want, r = None, {}
        if connected and self.settings.get("wx_sway") is not False and self.settings.get("wx_source") == "live":
            r = getattr(getattr(self, "live", None), "last", None) or {}
            want = sway_level(r.get("wind"), r.get("gust"))
        sent = getattr(self, "_sway_sent", None)
        if not connected:
            self._sway_sent = None                       # the next game connection sends it again
            return
        if want is None:
            if sent is not None and probe_dashboard.send_command("WINDTYPE restore"):
                self._log("Wind sway: the game's own wind type back")
                self._sway_sent = None
            return
        if want != sent and probe_dashboard.send_command(f"WINDTYPE {want}"):
            self._log(f"Wind sway: wind type {want} (real wind {r.get('wind')} km/h, gusts {r.get('gust')})")
            self._sway_sent = want

    def _wind_tick(self):
        """From the live tick: new grids when the model step changed (never two fetches at once)."""
        self._sway_tick()
        if not self._wind_wanted():
            return
        if not getattr(self, "_wind_loaded", False):
            self._wind_loaded = True
            try:
                raw = json.loads((self.data_dir / "wind_grid.json").read_text(encoding="utf-8"))
                self._winds = [wg.Grid(**g) for g in raw.get("grids") or []]
                self._wind_rev = 1 if self._winds else 0
            except (OSError, ValueError, TypeError, AttributeError):
                self._winds = []
        want = wg.step_time()
        have = self._wind_grids()
        if (len(have) == len(wg.REGIONS) and all(g.time == want for g in have)) or getattr(self, "_wind_busy", False):
            return
        if time.monotonic() - getattr(self, "_wind_tried", -1e9) < RETRY_S:
            return
        self._wind_tried = time.monotonic()
        self._wind_busy = True
        threading.Thread(target=self._wind_fetch, args=(want,), daemon=True).start()

    def _wind_fetch(self, when: str):
        try:
            grids = []
            for rid, *_ in wg.REGIONS:                    # the fine one first: the map shows it while the world loads
                req = urllib.request.Request(wg.url(when, rid), headers={"User-Agent": "TruckerLife (wind layer)"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    g = wg.parse(r.read())
                if g.ny < 2 or g.nx < 2:
                    raise ValueError(f"empty {rid} grid")
                grids.append(g)
                self._winds = grids + [x for x in self._wind_grids()[len(grids):]]
                self._wind_rev = getattr(self, "_wind_rev", 0) + 1
            try:
                (self.data_dir / "wind_grid.json").write_text(json.dumps({"grids": [g.__dict__ for g in grids]}),
                                                              encoding="utf-8")
            except OSError:
                pass
            self._log(f"Wind / temperature: GFS {when} ({', '.join(f'{g.ny} x {g.nx}' for g in grids)})")
        except Exception as e:  # noqa: BLE001 - no grid this time: the map keeps the last one (or has none)
            self._log(f"Wind / temperature: not read ({type(e).__name__}: {e})")
        finally:
            self._wind_busy = False

    def wind_web(self) -> dict | None:
        """/api/wind - the grids for the map page (the fine one first)."""
        grids = self._wind_grids()
        return {"grids": [g.web() for g in grids], "source": wg.SOURCE} if grids else None

    def wind_ahead(self) -> dict | None:
        """The road ahead: the truck -> the job's end (or nothing without a job)."""
        grids = self._wind_grids()
        if not grids:
            return None
        d = probe_dashboard.telemetry()
        if not d.get("job.on"):
            return None
        truck = self.truck_ll(d.get("truck.world.placement")) if hasattr(self, "truck_ll") else None
        from .geo import split_place
        c, st = split_place(d.get("job.to"))
        dest = getattr(self, "_map_pts", {}).get((c, st))
        if not truck or not dest:
            return None
        a = wg.ahead(grids, [tuple(truck), tuple(dest)])
        if not a:
            return None
        metric = self.settings.get("fuel_unit") != "gal"
        return dict(a, to=c, lines=wg.summary_text(a, metric))

    def wind_state(self) -> dict:
        """For the snapshot (small): which grids, what the road ahead holds."""
        grids = self._wind_grids()
        return {"rev": getattr(self, "_wind_rev", 0) if grids else 0, "time": grids[0].time if grids else None,
                "ahead": self.wind_ahead()}
