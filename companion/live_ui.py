"""0.59: the app side of the live weather and the radar map (companion/live_weather.py, geo.py, web/common/map.js).

Every network call runs on a worker thread (the Tk thread only reads the result). The map's own requests (map tiles,
radar, route, NWS alerts) are made by the page itself. Live mode "log": the app shows and logs what it WOULD set in
the game; setting it needs a probe command.
"""
from __future__ import annotations

import threading
import time

from . import probe_dashboard
from .geo import Places, split_place, state_code
from .live_weather import LiveConfig, LiveWeather
from .wx_alerts import NWS_POINT, AlertConfig, Watch, from_model, from_nws, tone

ALERT_KEYS = {"alert_on": "enabled", "alert_min_severity": "min_severity", "alert_warnings_only": "warnings_only",
              "alert_kinds": "kinds", "alert_sound": "sound", "alert_volume": "volume", "alert_tone_s": "tone_seconds",
              "alert_banner": "banner", "alert_ingame": "ingame", "alert_ahead_h": "ahead_hours", "alert_poll_min": "poll_min"}
LIVE_KEYS = {"live_interval_min": "interval_min", "live_min_rain_mm": "min_rain_mm", "live_confirm": "confirm"}
SOURCES = ("off", "app", "live")      # which weather the game gets: none / the app's climate model / the real one now
SKY = {"clear": ("Clear", "Senin"), "partly": ("Partly cloudy", "Parțial noros"), "cloudy": ("Cloudy", "Înnorat"),
       "rain": ("Rain", "Ploaie"), "storm": ("Thunderstorm", "Furtună"), "snow": ("Snow", "Ninsoare"), "fog": ("Fog", "Ceață")}


class LiveMixin:
    def _live_init(self):
        self.places = Places(self.data_dir / "places.json")
        self.live = LiveWeather()
        self._live_busy = False
        self._map_pts: dict = {}
        from .radar_weather import RadarWeather
        self.radar = RadarWeather()
        from .cloud_weather import CloudWeather
        self.cloud_weather = CloudWeather()
        self._radar_busy = False
        self._radar_at = -1e20
        self._radar_last = None
        self._alert_watch = Watch()
        self._alert_busy = False
        self._alert_at = -1e9
        self._alert_now = None            # the alert on screen (the web pages show it until OK)
        self._alert_win = None
        self._live_cfg()

    def _live_cfg(self):
        s = self.settings
        selected = bool(s.get("live_radar"))
        if selected != getattr(self, "_radar_selected", None):
            self._radar_selected = selected
            self.live.last, self.live.game, self.live.place = None, None, None
            self.live.at, self.live.pending = 0, []
        d = LiveConfig()
        cfg = {f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in LIVE_KEYS.items()}
        src = self._wx_source()
        # the real sky is read when it drives the game, or for the map's panel
        cfg["mode"] = "log" if src == "live" or s.get("map_on") is not False else "off"
        self.live.config = LiveConfig(**cfg).clean()

    def _wx_source(self) -> str:
        v = self.settings.get("wx_source")
        return v if v in SOURCES else "app"

    def _game_light_doy(self) -> int:
        """The day of the year the game's light is drawn for: ATS's own 21 June, or the date our daylight mod gave
        the game (0.79.2: the map and the low-sun warning share it - the warning used 21 June under a November sky)."""
        from .radar_weather import GAME_DAY
        last = str(self.settings.get("daylight_last") or "")
        if self.settings.get("daylight_mod") and last[:10].count("-") == 2:
            try:
                import datetime as _dt
                return _dt.date.fromisoformat(last[:10]).timetuple().tm_yday
            except ValueError:
                pass
        return GAME_DAY

    def _glare_tick(self):
        """0.78.0 (the maintainer 2026-11-06): the low sun in your eyes - once per glare spell, a banner with the shade advice;
        with "glare_auto_shade" on, the shade on that side goes down by itself (the game's control, core CABCTL)."""
        import time as _t
        if self.settings.get("glare_on") is False:
            return
        now = _t.monotonic()
        if now < getattr(self, "_glare_next", 0.0):
            return
        self._glare_next = now + 5.0
        from . import sun_glare
        from .radar_weather import ats_bearing
        d = probe_dashboard.telemetry()
        sp = d.get("truck.speed")
        gm = d.get("game.time")
        if not isinstance(sp, (int, float)) or abs(sp) < 3 or not isinstance(gm, (int, float)) \
                or d.get("world.rain") or d.get("world.weather_bad"):
            self._glare_was = False
            return
        ll = self.truck_ll(d.get("truck.world.placement")) if hasattr(self, "truck_ll") else None
        b = ats_bearing(d.get("truck.world.placement"), d.get("truck.heading"))
        doy = self._game_light_doy()                       # 0.79.2: the game's date, not always 21 June
        g = sun_glare.glare(gm, ll[0], b, doy) if ll and b is not None else 0.0
        if g < 0.25:
            self._glare_was = False
            return
        if getattr(self, "_glare_was", False):
            return
        self._glare_was = True
        side = sun_glare.side(gm, ll[0], b, doy)
        self._log(f"Low sun ahead (glare {g:.2f}, {side})")
        self._toast(f"Low sun ahead - lower the {side} sun shade.", "road", "warn", "Low sun", "warn")
        if self.settings.get("glare_auto_shade"):
            probe_dashboard.send_command("CABCTL winlshadedwn" if side == "left" else "CABCTL winrshadedwn")

    def _live_tick(self):
        """Once a second: where the truck is; a new reading in the background when due; the job's two ends."""
        self._live_cfg()
        allowed = self._wx_source() == "live"
        button = getattr(self, "_map_open_button", None)
        if button is not None and button.winfo_exists():
            button.configure(state="normal" if allowed else "disabled")
        self._radar_tick()
        if hasattr(self, "_wind_tick"):
            self._wind_tick()                # 0.74.26: the wind / temperature grid (wind_ui.py)
        self._app_wx_tick()
        self._alert_tick()
        if hasattr(self, "_gw_tick"):
            self._gw_tick()                  # 0.61: the one controller that writes the game's weather
        self._temp_tick()                    # 0.73: the day's real low / high for the game's clock
        if self.live.config.mode == "off":
            return
        d = probe_dashboard.telemetry()
        city, state = d.get("world.city"), getattr(getattr(self, "where", None), "state", None)
        place = f"{city}, {state}" if city and state else None
        jobs = []
        if d.get("job.on"):
            for k in ("job.from", "job.to"):
                c, st = split_place(d.get(k))
                jobs.append((k, c, st))
        if self._live_busy:
            return
        need_live = self.live.due(place) and not self.settings.get("live_radar")
        need_pts = [j for j in jobs if (j[1], j[2]) not in self._map_pts] + \
            ([("truck", city, state)] if place and (city, state) not in self._map_pts else [])
        if not (need_live or need_pts):
            return
        self._live_busy = True

        def work():
            try:
                for _k, c, st in need_pts:
                    self._map_pts[(c, st)] = self.places.lookup(c, st)
                if need_live:
                    ll = self._map_pts.get((city, state)) or self.places.lookup(city, state) or \
                        self.truck_ll(d.get("truck.world.placement"))     # 0.74.25.26: a map mod's city
                    if ll:
                        res = self.live.update(place, ll)
                        if res and self._wx_source() == "live":
                            self.root.after(0, lambda: self._live_changed(res))
                    else:
                        self.live.place, self.live.at = place, time.time()
            finally:
                self._live_busy = False
        threading.Thread(target=work, daemon=True).start()

    # -- 0.73: one temperature for the game (map, phone, driver) ---------------------------------------------------
    def _temp_tick(self):
        if self._wx_source() != "live":
            return
        from .temp_profile import TempProfile
        if not hasattr(self, "_tprof"):
            self._tprof, self._tprof_busy = TempProfile(), False
        if self._tprof_busy:
            return
        d = probe_dashboard.telemetry()
        ll = self.truck_ll(d.get("truck.world.placement"))
        if not self._tprof.due(ll):
            return
        self._tprof_busy = True

        def work():
            try:
                if self._tprof.refresh(ll):
                    self._log(f"Temperature: today {self._tprof.low:.0f}..{self._tprof.high:.0f} C here (real), "
                              "laid on the game's clock")
            finally:
                self._tprof_busy = False
        threading.Thread(target=work, daemon=True).start()

    def temp_now(self, d: dict):
        """The one temperature: live mode -> the real day's low / high at the game's hour; else the game's own."""
        if self._wx_source() == "live" and getattr(self, "_tprof", None) is not None:
            v = self._tprof.value(d.get("game.time"))
            if v is not None:
                return v
        return d.get("world.temperature")

    def _radar_tick(self):
        """Read pixels off the UI thread. Tile/frame caches avoid repeated downloads."""
        if self._radar_busy or time.monotonic()-self._radar_at < 5:
            return
        if self.settings.get("map_on") is False and self._wx_source() != "live":
            return
        data = probe_dashboard.telemetry()
        ll = self.truck_ll(data.get("truck.world.placement"))
        place = data.get("world.city") or "Truck position"
        self._radar_busy = True
        self._radar_at = time.monotonic()

        def work():
            try:
                if self.settings.get("map_clouds"):
                    self.radar.refresh_clouds()
                self._radar_last = self.radar.read(ll, place)
                if self._radar_last is None and self.radar.status == "no_coverage":
                    self._radar_last = {"covered": False, "at": time.time(), "sample_ll": ll, "source": "radar"}
                if self.settings.get("live_radar") and self._wx_source() == "live":
                    self._om_last = self.cloud_weather.read(ll)          # 0.73.16: the fusion's model current
                if self.settings.get("live_radar") and self.settings.get("live_clouds") and self._wx_source() == "live":
                    cloud = getattr(self, "_om_last", None)
                    if self._radar_last and cloud and self._radar_last.get("covered") is not False:
                        self._radar_last["cloud"] = cloud
                        if not self._radar_last["radar_intensity"] and cloud["overcast"]:
                            self._radar_last.update(kind="cloudy", game="bad", en="Overcast, no radar precipitation",
                                                    ro="Înnorat, fără precipitații pe radar")
                if self.settings.get("live_radar"):
                    self.live.last = self._radar_last
                    self.live.game = (self._radar_last or {}).get("game")
            finally:
                self._radar_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _live_changed(self, game: str):
        r = self.live.last or {}
        what = r.get("ro" if self.lang == "ro" else "en", "?")
        applied = self.settings.get("wx_apply") and self.settings.get("wx_apply_live")
        self._log(f"Live weather: {what} in {r.get('place')} ({r.get('mm')} mm) - the game "
                  f"{'gets' if applied else 'would get'} {'bad' if game == 'bad' else 'nice'} weather" +
                  ("" if applied else " (log only)"))
        if hasattr(self, "_feed_add"):
            self._feed_add(self.t("live_feed", w=what, p=r.get("place") or ""), "warn" if game == "bad" else "info")

    def _app_wx_tick(self):
        """Source "app": the climate model ( normals) for the zone, the in-game date and hour."""
        if self._wx_source() != "app":
            self._app_wx = None
            return
        now = time.monotonic()
        if now - getattr(self, "_app_wx_at", -1e9) < 20:        # a game minute is ~3 s; the model moves by the hour
            return
        d = probe_dashboard.telemetry()
        gt = d.get("game.time")
        day = self._game_date() if hasattr(self, "_game_date") else None
        state = getattr(getattr(self, "where", None), "state", None)
        if not isinstance(gt, (int, float)) or day is None or not state:
            return
        if not hasattr(self, "_wx_model"):
            from .weather import WeatherModel
            self._wx_model = WeatherModel()
        zone = self._wx_model.climate.zone_for(state, d.get("world.city"))
        if zone is None:
            return
        self._app_wx_at = now
        w = self._wx_model.at(zone, day, (gt % 1440) / 60)
        sc = state_code(state)
        w["place"] = f"{d.get('world.city') or ''}, {sc[1] if sc else state}".strip(", ")
        sky = "fog" if w["fog"] and not w["bad"] else w["sky"]
        w["en"], w["ro"] = SKY.get(sky, (sky, sky))
        self._app_wx = w
        game = "bad" if w["bad"] else "nice"
        if game != getattr(self, "_app_wx_game", None):
            self._app_wx_game = game
            applied = bool(self.settings.get("wx_apply"))
            self._log(f"App weather ({zone}): {w['en']} in {w['place']} - the game {'gets' if applied else 'would get'} "
                      f"{game} weather (intensity {w['intensity']}{'' if applied else ', log only'})")
            if hasattr(self, "_feed_add"):
                self._feed_add(self.t("live_feed_app", w=w["ro" if self.lang == "ro" else "en"], p=w["place"]),
                                  "warn" if game == "bad" else "info")

    # -- 0.59: severe weather alerts (wx_alerts.py), like a phone emergency alert-----------------------------------------------
    def _alert_cfg(self) -> AlertConfig:
        s, d = self.settings, AlertConfig()
        return AlertConfig(**{f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in ALERT_KEYS.items()}).clean()

    def _alert_tick(self):
        """live: the NWS alerts for the truck's real place, every poll_min real minutes (worker thread);
        app: the climate model's next hours where the truck is; off: nothing."""
        cfg = self._alert_cfg()
        src = self._wx_source()
        if not cfg.enabled or src == "off" or self._alert_busy:
            return
        now = time.monotonic()
        if now - self._alert_at < (cfg.poll_min * 60 if src == "live" else 30):
            return
        d = probe_dashboard.telemetry()
        city, state = d.get("world.city"), getattr(getattr(self, "where", None), "state", None)
        if src == "app":
            gt = d.get("game.time")
            day = self._game_date() if hasattr(self, "_game_date") else None
            if not isinstance(gt, (int, float)) or day is None or not state:
                return
            if not hasattr(self, "_wx_model"):
                from .weather import WeatherModel
                self._wx_model = WeatherModel()
            zone = self._wx_model.climate.zone_for(state, city)
            if zone is None:
                return
            self._alert_at = now
            for a in self._alert_watch.new(from_model(self._wx_model, zone, day, (gt % 1440) / 60, cfg)):
                a["area"] = f"{city or ''}, {state_code(state)[1] if state_code(state) else state}".strip(", ")
                self._alert_fire(a, cfg)
            return
        sc = state_code(state)
        ll = self.truck_ll(d.get("truck.world.placement")) or self._map_pts.get((city, state))
        if not ll or not sc or sc[0] != "US":                # NWS covers the USA only
            return
        self._alert_at = now
        self._alert_busy = True

        def work():
            try:
                data = self.places.fetch(NWS_POINT.format(lat=ll[0], lon=ll[1]))
                got = self._alert_watch.new(from_nws(data, cfg))
                for a in got:
                    self.root.after(0, lambda a=a: self._alert_fire(a, cfg))
            except Exception:  # noqa: BLE001 - offline / blocked: try again next time
                pass
            finally:
                self._alert_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _alert_text(self, a: dict) -> tuple[str, str]:
        ro = self.lang == "ro"
        ev = self.t("alert_ev_" + a["kind"]) if a.get("source") == "app" else a.get("event") or ""
        if a.get("source") == "app":
            body = self.t("alert_app_body", ev=ev, h=a.get("start_h", "?"), p=a.get("area") or "")
        else:
            body = a.get("headline") or ev
        return (f"⚠ {'ALERTĂ METEO' if ro else 'SEVERE WEATHER WARNING'}: {ev}", body)

    def _alert_fire(self, a: dict, cfg: AlertConfig | None = None):
        cfg = cfg or self._alert_cfg()
        if not cfg.enabled:
            return
        title, body = self._alert_text(a)
        self._log(f"Weather alert ({a.get('source')}): {a.get('event')} - {body}")
        if a.get("kind") == "thunderstorm" and "warning" in str(a.get("event", "")).lower():
            self._tstorm_until = time.monotonic() + 45 * 60       # 0.67: lightning in the storm look ( gate)
        if hasattr(self, "sky_alert"):
            if hasattr(self, "sky_alert"):
                self.sky_alert(a)                                 # 0.69.12: the storm / tornado sky
        if hasattr(self, "_feed_add"):
            self._feed_add(f"{title} - {body}", "bad")
        if cfg.sound and getattr(self, "announcer", None):
            self.announcer.play_raw([tone(cfg.tone_seconds, cfg.volume)])
        if cfg.ingame and hasattr(self, "_phone_note"):   # 0.69: a short banner on the phone (2-3 s, then gone)
            self._phone_note("weather", "warn", title, body, style="bad",
                             sec=float(self.settings.get("alert_ingame_s") or 3))
        if cfg.banner:
            self._alert_now = {"id": a["id"], "kind": a["kind"], "title": title, "body": body,
                               "area": a.get("area") or "", "source": a.get("source"), "at": time.time()}
            hide = float(self.settings.get("alert_banner_s") or 0)
            if hide > 0:                     # 0.69: the banner goes away on its own (0 = until OK)
                aid = a["id"]
                self.root.after(int(hide * 1000), lambda: self._alert_ok() if (self._alert_now or {}).get("id") == aid else None)

    def _alert_ok(self):
        self._alert_now = None
        if self._alert_win is not None:
            try:
                self._alert_win.destroy()
            except Exception:  # noqa: BLE001
                pass
            self._alert_win = None

    def _alert_test(self):
        """A test alert, so the player hears and sees it once (marked TEST)."""
        self._alert_fire({"id": f"test/{time.time()}", "kind": "thunderstorm", "event": "TEST - Severe Thunderstorm Warning",
                          "headline": self.t("alert_test_body"), "source": "test", "area": ""})

    def _alert_test_tornado(self):
        """0.69.12 debug tools: a test tornado warning - the sound, the phone banner and the tornado sky."""
        self._alert_fire({"id": f"test/{time.time()}", "kind": "tornado", "event": "TEST - Tornado Warning",
                          "headline": self.t("alert_test_body"), "source": "test", "area": ""})

    def map_state(self) -> dict:
        """For the map pages: the truck / from / to with real coordinates, the states for NWS alerts, the reading."""
        d = probe_dashboard.telemetry()
        city, state = d.get("world.city"), getattr(getattr(self, "where", None), "state", None)
        src = self._wx_source()
        app = getattr(self, "_app_wx", None)
        game = self.live.game if src == "live" else (("bad" if app["bad"] else "nice") if src == "app" and app else None)
        sent = ((getattr(getattr(self, "gw", None), "sent", None) or {}).get("w") if src == "live" else None)
        if sent is not None and getattr(sent, "mode", None) in ("nice", "bad"):
            game = sent.mode                 # 2026-11-08: "bad, confirmed in game" while the game held nice (the reading's wish)
        live = self.live.last
        if src == "live" and live:           # 0.73: the map shows the game's temperature, the real one beside it
            # (0.74.25.36: only with a reading - a dict with just the temperature read "undefined" on the map page)
            live = dict(live, temp=self.temp_now(d), temp_real=live.get("temp"))
        out = {"truck": None, "from": None, "to": None, "states": [], "live": live,
               "app": app, "source": src, "game": game, "mode": self.live.config.mode,
               "control": self.gw_state() if hasattr(self, "gw_state") else None,
               "opts": {k: self.settings.get(k) for k in ("map_on", "map_base", "map_radar", "map_radar_style", "map_anim",
                                                         "map_route", "map_alerts", "map_opacity", "map_clouds", "map_precip",
                                                         "map_wind", "map_temp", "map_trail")}}
        if hasattr(self, "wind_state"):
            out["wind"] = self.wind_state()      # 0.74.26: the grid's revision + what the road ahead holds
        out["radar"] = {"frame": self.radar.frame, "status": self.radar.status, "cloud_times": self.radar.cloud_times}
        from .map_view import clean_view
        out["opts"]["map_view"] = clean_view(self.settings.get("map_view"))
        # 2026-11-05: Light / Dark follow the sun in game (map_night_auto): the light map by day, the dark one after
        # sunset, where the truck is; Satellite / OpenStreetMap only darken at night, as before
        from .radar_weather import map_dusk
        try:
            ll = self.truck_ll(d.get("truck.world.placement")) if d.get("truck.world.placement") is not None else None
        except Exception:  # noqa: BLE001 - no position yet: the fixed hours
            ll = None
        dusk = round(map_dusk(d.get("game.time"), ll[0] if ll else None, self._game_light_doy()), 2)
        auto = bool(self.settings.get("map_night_auto"))
        # 2026-11-06 (the maintainer: "a manual day / night switch + auto"): the map's own button shows / sets this
        base0 = out["opts"].get("map_base")
        out["opts"]["map_daynight"] = ("auto" if auto and base0 in ("dark", "light") else
                                       "night" if base0 == "dark" else "day" if base0 in ("light", "osm") else None)
        if auto and out["opts"].get("map_base") in ("dark", "light"):
            out["opts"]["map_base"] = "light"          # the light map, the dark one fading in over it (map.js)
            out["opts"]["map_dusk"] = dusk
            out["opts"]["map_night"] = False
        else:
            out["opts"]["map_night"] = auto and dusk >= 0.5
        if self.settings.get("live_radar"):
            out["opts"]["map_radar"] = "rainviewer"
        if city and state:
            out["truck"] = {"ll": self._map_pts.get((city, state)), "label": city}
            sc = state_code(state)
            if sc and sc[0] == "US":
                out["states"].append(sc[1])
        projected = self.truck_ll(d.get("truck.world.placement"))
        if projected:
            cal = getattr(self, "_calib", None)
            out["truck"] = {"ll": projected, "label": city or "Truck",
                            "precision": f"calibrated on {len(cal.anchors)} game cities" if cal and cal.anchors
                            else "ATS projection (approximate)"}
            out["trail"] = self.trail_points()
            out["truck"]["area"] = self.map_area(d.get("truck.world.placement"))
            from .radar_weather import ats_bearing
            b = ats_bearing(d.get("truck.world.placement"), d.get("truck.heading"))
            if b is not None:
                out["truck"]["bearing"] = round(b)              # 0.68.1: the map draws an arrow, not a dot
        if d.get("job.on"):
            for k, key in (("from", "job.from"), ("to", "job.to")):
                c, st = split_place(d.get(key))
                out[k] = {"ll": self._map_pts.get((c, st)), "label": c}
                sc = state_code(st)
                if sc and sc[0] == "US":
                    out["states"].append(sc[1])
        return out

