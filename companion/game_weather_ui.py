"""0.61: the app side of the game's weather (game_weather.py): which source drives, the probe's answers, the CB.

Once a second (from _live_tick): the source (Settings > Weather for the game: app = LOCAL, live, off), what it wants
now, the probe's weather_result answers and the readback (world.weather_bad / world.rain), then at most one line to
the probe. Nothing is written unless "Apply to the game" is on (off by default) and the probe says single player.

CB: in LOCAL the channel may announce weather ahead - the event is reserved in the WeatherSchedule FIRST and the line
is made from what was reserved (no reservation, no line). In LIVE the CB only says what is observed (as observed);
it never changes the weather. Every part switchable, with Restore defaults.
"""
from __future__ import annotations

import random
import threading
import time

from . import probe_dashboard
from .game_weather import (RAIN_LEVEL, ControlConfig, OpenMeteoProvider, Probe, WeatherController, WeatherSchedule,
                           cb_live_line, cb_local_line, from_live, local_target)

GW_KEYS = {"wx_apply": "apply", "wx_apply_live": "apply_live", "wx_rain": "rain", "wx_thunder": "thunder",
           "wx_instant": "instant", "wx_transition_min": "transition_min", "wx_lease_s": "lease_s", "wx_min_interval_s": "min_interval_s",
           "wx_rain_step": "rain_step", "wx_ramp": "ramp", "wx_sky_min_s": "sky_min_s",
           "wx_settle_s": "settle_s"}
# 0.67: the storm look - app-side settings (not part of the controller config)
STORM_KEYS = ("wx_storm", "wx_storm_pct")
SOURCE_OF = {"app": "local", "live": "live", "off": "off"}
# 0.69.12: debug tools - mode, rain, thunder
DBG_WX = {"clear": ("nice", None, 0.0), "rain": ("bad", 0.5, 0.0), "storm": ("bad", 0.95, 1.0),
          "drizzle": ("bad", 0.12, 0.0), "fog": ("bad", 0.0, 0.0)}       # 0.73.15; 0.74.5: fog = overcast, dry


class GameWeatherMixin:
    def _gw_init(self):
        self.gw = WeatherController(self._gw_cfg())
        self.gw_schedule = WeatherSchedule()
        self.gw_provider = OpenMeteoProvider(self.live)
        self._gw_status = None
        self._gw_cb_next = time.monotonic() + 120
        self._gw_rng = random.Random()

    def _gw_cfg(self) -> ControlConfig:
        s, d = self.settings, ControlConfig()
        return ControlConfig(**{f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in GW_KEYS.items()}).clean()

    def _gw_where(self, d: dict):
        """(zone, day, hour, game minutes) or Nones."""
        gt = d.get("game.time")
        day = self._game_date() if hasattr(self, "_game_date") else None
        state = getattr(getattr(self, "where", None), "state", None)
        if not isinstance(gt, (int, float)) or day is None or not state:
            return None, None, None, None
        if not hasattr(self, "_wx_model"):
            from .weather import WeatherModel
            self._wx_model = WeatherModel()
        return self._wx_model.climate.zone_for(state, d.get("world.city")), day, (gt % 1440) / 60, float(gt)

    def _gw_tick(self):
        if not hasattr(self, "gw"):
            return
        self.gw.config = self._gw_cfg()
        with probe_dashboard.lock:
            st = probe_dashboard.state
            d = dict(st.get("data") or {})
            results = st.pop("weather_results", None) or []
            mp = st.get("mp")
            probe = Probe(bool(st.get("connected")), None if mp == "None" else (mp or "unknown"),
                          int(st.get("conn_messages") or 0), st.get("weather_api"))   # fail closed like multiplayer()
        src = SOURCE_OF.get(self._wx_source(), "off")
        if getattr(self, "_dbg_handsoff", False):  # 0.69.20 debug: the game's own weather (sky watch)
            src = "off"
        dbg = self._dbg_wx_now()
        if dbg is not None:                        # 0.69.12: debug tools - a forced weather, at once, for testing
            import dataclasses
            src = "local" if src == "off" else src
            self.gw.config = dataclasses.replace(self.gw.config, apply=True, apply_live=True, instant=True, ramp=0.0,
                                                 mode_hold_s=0.0, min_interval_s=5.0, sky_min_s=0.0,
                                                 settle_s=0.0)
        lines = self.gw.set_source(src)
        self.gw.note_game_time(d.get("game.time"))
        for r in results:
            self.gw.on_result(r)
        self.gw.on_observed(d.get("world.weather_bad"), d.get("world.rain"))
        zone, day, hour, gt = self._gw_where(d)
        planned = self.gw_schedule.update(gt, zone, src) if gt is not None else None
        desired = None
        self._wx_at = None
        if src == "local" and zone and day is not None:
            self._wx_at = self._wx_model.at(zone, day, hour)
            desired = local_target(self._wx_at, planned)
        elif src == "live":
            city, state = d.get("world.city"), getattr(getattr(self, "where", None), "state", None)
            if self.settings.get("live_radar") and self.settings.get("wx_fusion") is not False:
                desired = self._fusion_target(d, zone, day, hour)      # 0.73.16: live rain on the game's clock
            elif self.settings.get("live_radar"):
                from .radar_weather import current_sample
                r = getattr(self, "_radar_last", None)
                ll = self.truck_ll(d.get("truck.world.placement"))
                # Do not renew weather sampled far away before a teleport/load or long drive.
                desired = from_live(current_sample(r, ll))
            else:
                desired = from_live(self.gw_provider.current(f"{city}, {state}" if city and state else None))
        if dbg is not None:
            from .game_weather import GameWeather
            desired = GameWeather(src, *DBG_WX[dbg], f"debug: {dbg}")
            self._wx_at = {"fog": True, "fog_level": "dense"} if dbg == "fog" else {}
        lines += self.gw.tick(desired, probe)
        lines += self._gw_fx_lines(desired, d, probe)
        for ln in lines:
            if not probe_dashboard.send_command(ln):
                self.gw.log.append(f"not sent (no probe / multiplayer): {ln.split(' ', 1)[0]}")
        for text in self.gw.log:
            self._log(f"Game weather: {text}")
        self.gw.log.clear()
        if self.gw.status != self._gw_status:
            self._gw_status = self.gw.status
            if self.gw.status in ("old_probe", "confirmed", "refused", "not_confirmed") and hasattr(self, "_feed_add"):
                self._feed_add(self.t("gw_st_" + self.gw.status, r=self.gw.reason),
                                  "warn" if self.gw.status in ("old_probe", "refused", "not_confirmed") else "info")
        if hasattr(self, "_gw_cb_tick"):                   # 0.74.26: the CB's weather warnings (the CB addon)
            self._gw_cb_tick(d, src, zone, day, hour, gt)
        if hasattr(self, "_sky_tick"):                     # 0.74.26: the storm / tornado skies (the skies addon)
            self._sky_tick(d)

    # -- 0.73.16: live + climate fusion -----------------------------------------------------------------
    def _fusion_target(self, d: dict, zone, day, hour):
        """The radar / MET Norway at the truck's real place + the climate model at the game's hour -> what the game
        shows (weather_fusion). Also leaves the fog / thunder for the look (self._wx_at)."""
        import datetime
        import math as _m
        from .game_weather import GameWeather
        from .weather_fusion import Fusion, Inputs
        if not hasattr(self, "_fusion"):
            self._fusion, self._fusion_t, self._fusion_ll = Fusion(), None, None
        now = time.time()
        paused = bool(d.get("game.paused"))
        dt = 0.0 if paused or self._fusion_t is None else max(0.0, min(5.0, now - self._fusion_t))
        self._fusion_t = now
        ll = self.truck_ll(d.get("truck.world.placement"))
        moved, teleport = 0.0, False
        if ll and self._fusion_ll:
            moved = _m.hypot((ll[0] - self._fusion_ll[0]) * 111.2,
                             (ll[1] - self._fusion_ll[1]) * 111.2 * _m.cos(_m.radians(ll[0])))
            teleport = moved > 20 and dt <= 2.0
            if teleport:
                moved = 0.0
        self._fusion_ll = ll
        r = getattr(self, "_radar_last", None)
        radar = None
        if r and ll and r.get("sample_ll"):
            near = _m.hypot((ll[0] - r["sample_ll"][0]) * 111.2,
                            (ll[1] - r["sample_ll"][1]) * 111.2 * _m.cos(_m.radians(ll[0]))) < 10
            if near and r.get("covered") is False:
                radar = {"covered": False}
            elif near and r.get("frame_time"):
                radar = {"covered": True, "frame_time": r["frame_time"], "dbz": r.get("fp_dbz"),
                         "wet_fraction": r.get("wet_fraction") or 0.0, "core_dbz": r.get("core_dbz")}
        o = getattr(self, "_om_last", None)
        om = None
        if o:
            om = {"time": o.get("observed_at"), "code": o.get("code"), "rate": o.get("rate"), "temp": o.get("temp"),
                  "dew": o.get("dew"), "cape": o.get("cape"), "cloud": o.get("cover"), "wind": o.get("wind"),
                  "visibility": o.get("visibility")}
        climate, prior, none = {}, 0.0, False
        if zone and day is not None and hasattr(self, "_wx_model"):
            climate = self._wx_model.at(zone, day, hour)
            from .weather import I
            prior = self._wx_model.climate.month(zone, day.month)[I["thunder"]] / 100
            row = self._wx_model.hourly.row(zone, day.month) if self._wx_model.hourly else None
            none = bool(row and row["thunder"].get("none"))
        t_game = self.temp_now(d) if hasattr(self, "temp_now") else None
        st = self._fusion.tick(Inputs(
            now=now, dt_active=dt, moved_km=moved, teleport=teleport, radar=radar, om=om,
            t_game=t_game if isinstance(t_game, (int, float)) else None,
            real_month=datetime.datetime.now(datetime.timezone.utc).month,
            game_month=day.month if day is not None else 1, climate=climate, thunder_prior=prior, thunder_none=none))
        self._fusion_state = st
        self._wx_at = {"fog": st.fog in ("light", "dense"), "fog_level": st.fog if st.fog != "mist" else "",
                       "mist": st.fog == "mist"}
        why = f"fusion {st.source}: {st.kind or 'dry'} {st.cls} {st.rate:.1f} mm/h{' thunder' if st.thunder else ''}" \
              f" fog={st.fog or '-'} [{', '.join(st.reasons[-3:])}]"
        if st.wet:
            return GameWeather("live", "bad", st.render, 1.0 if st.thunder else 0.0, why)
        if st.cloud is not None and st.cloud >= 80:                  # overcast without rain: grey, no lightning
            return GameWeather("live", "bad", 0.0, 0.0, why)
        return GameWeather("live", "nice", None, 0.0, why)

    # -- 0.69.12: debug weather / storm skies --------------------------------------------------------------------------
    def _dbg_wx_now(self):
        w = getattr(self, "_dbg_wx", None)
        if w and time.monotonic() < w[1]:
            return w[0]
        self._dbg_wx = None
        return None

    def dbg_weather(self, what: str | None, minutes: float = 20):
        """Debug tools: clear / rain / storm for `minutes` real minutes (at once, any weather source), None = back to
        normal. The app's own weather source takes over again afterwards."""
        self._dbg_wx = (what, time.monotonic() + minutes * 60) if what in DBG_WX else None
        self._log(f"Debug weather: {what or 'off'}")


    def _gw_fx_lines(self, desired, d, probe) -> list[str]:
        """0.67: the storm look (fog, wet road, darker sky) for the rain we hold; "off" when we hold none."""
        from .game_weather import look_fx
        from .radar_weather import game_night
        if not probe.connected or probe.api is None:
            self._fx_sent = "WEATHERFX off"                       # a fresh / old probe starts without any
            return []
        s = self.settings
        held = desired is not None and self.gw.holding
        rain = desired.rain if held and desired.mode == "bad" else None
        bad = held and desired.mode == "bad"
        warn = time.monotonic() < getattr(self, "_tstorm_until", 0)
        thunder = bool(held and (desired.thunder or 0) > 0) or warn
        at = getattr(self, "_wx_at", None) or {}
        fog = "dense" if at.get("fog") and at.get("fog_level") == "dense" else "light" if at.get("fog") else \
            "mist" if at.get("mist") else ""
        # 0.73.15: lightning only in a storm, fog / mist (nice weather too), the storm look for the rain
        line = look_fx(rain if s.get("wx_storm") is not False else None, game_night(d.get("game.time")), thunder,
                       fog if held else "", bad, int(s.get("wx_storm_pct") or 100) / 100,
                       fog_on=s.get("wx_fog") is not False)
        if line == getattr(self, "_fx_sent", "WEATHERFX off"):
            return []
        self._fx_sent = line
        self.gw.log.append(f"storm look: {line[10:] or 'off'}")
        return [line]


    def gw_state(self) -> dict:
        st = self.gw.state() if hasattr(self, "gw") else {}
        st["planned"] = [{"id": e.id, "kind": e.kind, "zone": e.zone, "start": e.start, "end": e.end, "status": e.status,
                          "basis": e.basis} for e in getattr(getattr(self, "gw_schedule", None), "events", [])]
        st["apply"] = bool(self.settings.get("wx_apply"))
        return st

    # -- Settings card (v5) --------------------------------------------------------------------------------------------

    # -- 0.66: the rain mod (companion/weather_mod.py) ----------------------------------------------------------------
