"""0.74.0: the app side of road_grip.py - every second while driving: the road state, the warning, the slides and the
gusts (sent to the probe as FX steer pulses), the driver's reactions. The wind = the real forecast's current hour at
the truck (wx_forecast, the calendar's source; fetched off the UI thread, cached 30 min). 0.74.25.26: in the US the wind
the nearest NWS station MEASURED wins (nws_wind.py, 10 minutes fresh); elsewhere MET Norway's forecast."""
from __future__ import annotations

import threading
import time

from . import probe_dashboard


class GripMixin:
    def _grip_cfg(self):
        from .road_grip import GripConfig
        s, d = self.settings, GripConfig()
        from .release_scope import lab_value
        keys = {"grip_on": "enabled", "grip_warn": "warn", "grip_voice": "voice", "grip_fx": "effects",
                "grip_strength": "strength", "grip_wind": "wind", "grip_wind_min": "wind_min", "grip_invert": "invert",
                "grip_wear": "wear"}                     # 2026-11-07 (LAB): worn tyres slide on a wet road
        # 2026-11-05: the wheel effects (slides, gusts) are LAB-only until the wind can be seen / heard (lab_value)
        return GripConfig(**{f: lab_value(s, "s." + k, s.get(k)) if s.get(k) is not None else lab_value(s, "s." + k, getattr(d, f))
                             for k, f in keys.items()}).clean()

    def _grip_wind(self, d: dict):
        """{"gust", "dir"} of the current real hour at the truck, or None (fetched in the background)."""
        from . import wx_forecast as wf
        city = d.get("world.city")
        state = getattr(getattr(self, "where", None), "state", None)
        if not (city and state and hasattr(self, "places")):
            return None
        placement = d.get("truck.world.placement")
        if not hasattr(self, "_wx_forecast"):
            self._wx_forecast = wf.Forecast()
        key = (city, state)
        got = getattr(self, "_grip_hours", None)
        if (got is None or got[0] != key or time.time() - got[1] > 600) and not getattr(self, "_grip_busy", False):
            self._grip_busy = True

            def work():
                try:
                    ll = self.places.lookup(city, state) or                         (self.truck_ll(placement) if hasattr(self, "truck_ll") else None)   # a map mod's city
                    self._grip_hours = (key, time.time(), self._wx_forecast.hours(ll) if ll else [])
                    if ll:                                    # 0.74.25.26: the wind measured near the truck (US)
                        if not hasattr(self, "_nws_wind"):
                            from .nws_wind import NwsWind
                            self._nws_wind = NwsWind()
                        self._grip_obs = (key, self._nws_wind.at(ll[0], ll[1]))
                finally:
                    self._grip_busy = False
            threading.Thread(target=work, daemon=True).start()
        if got is None or got[0] != key or not got[2]:
            return None
        obs = getattr(self, "_grip_obs", None)
        if obs and obs[0] == key and obs[1]:
            o = obs[1]
            return {"gust": o["gust"], "dir": o["dir"], "wind": o["wind"], "src": f"NWS {o['station']}"}
        now = time.time()
        h = min(got[2], key=lambda x: abs(x["t"] + 1800 - now))
        return {"gust": h.get("gust"), "dir": h.get("dir"), "wind": h.get("wind"), "src": "MET Norway"}

    def _grip_lean(self, d: dict, cfg, wind, gusting: bool):
        """0.74.25.27: the wind leans the truck - the core's TYRE lean (the wheels on the wind's side bigger, the other
        side smaller, eased in the core). Sent when it changes, and again every 5 s (a flat's restore resets it)."""
        from .road_grip import lean
        from .release_scope import lab_value
        on = lab_value(self.settings, "s.grip_lean", self.settings.get("grip_lean")) is not False and cfg.wind
        got = lean((wind or {}).get("wind"), (wind or {}).get("gust"), (wind or {}).get("dir"), d.get("truck.heading"),
                   self.settings.get("grip_lean_max") or 6, gusting) if on and wind else None
        got = got or {"truck": (1.0, 1.0), "trailer": (1.0, 1.0)}
        now = time.monotonic()
        last = getattr(self, "_grip_lean_sent", None)
        flat = last == got and got["truck"] == (1.0, 1.0)
        if last == got and (flat or now - getattr(self, "_grip_lean_at", 0.0) < 5.0):
            return
        self._grip_lean_sent, self._grip_lean_at = got, now
        for unit in ("truck", "trailer"):
            probe_dashboard.send_command(f"TYRE lean {unit} {got[unit][0]:.4f} {got[unit][1]:.4f}")

    def _grip_tick(self, d: dict):
        now = time.monotonic()
        if now - getattr(self, "_grip_at", 0.0) < 1.0:          # the odds are per second
            return
        self._grip_at = now
        cfg = self._grip_cfg()
        if not cfg.enabled:
            return
        if not hasattr(self, "_grip"):
            from .road_grip import RoadGrip
            self._grip = RoadGrip()
        if d.get("game.paused"):                    # 0.74.23.41 (an audit): nothing while paused, and the next
            self._grip.last_speed = None            # second back starts fresh (no braking read across the pause)
            return
        temp = self.temp_now(d) if hasattr(self, "temp_now") else d.get("world.temperature")
        wind = self._grip_wind(d) if cfg.wind and cfg.effects else None
        wear = [d.get(k) for k in ("truck.wear.wheels", "trailer.wear.wheels") if isinstance(d.get(k), (int, float))]
        acts = self._grip.tick(now, d.get("game.time"), temp, d.get("world.rain"), d.get("truck.speed"),
                               cfg, wind, d.get("truck.heading"), max(wear) if wear else None)
        self._grip_lean(d, cfg, wind, any(a[0] == "fx" for a in acts) and not self._grip.level)
        for a in acts:
            if a[0] == "warn":
                key = "grip_ice" if a[1] == "ice" else "grip_frost"
                self._toast(self.t(key, t=round(temp) if isinstance(temp, (int, float)) else "?"), "road", "warn",
                            self.t("grip_title"), "warn")
            elif a[0] == "fx":
                probe_dashboard.send_command(f"FX steer {a[1]:.3f} {a[2]:.2f}")
            elif a[0] == "say" and getattr(self, "announcer", None) is not None:
                self.announcer.play([a[1]])
