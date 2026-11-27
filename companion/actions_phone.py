"""0.74.26 (docs/MODULAR_BASE.md): the phone in the cab - its Settings buttons, its feed, its notes. In Base since
2026-11-02 (the maintainer: "the drawn phone can stay"): the home page and the map; what the addons add (the needs, the CB, the
wallet, the duty buttons, the phone in your hand) is read only when that addon is in the build (loaded by name)."""
from __future__ import annotations

import importlib

from . import probe_dashboard
from .ui_util import dollars

from . import settings_store


def _addon(name: str):
    """An addon's module, or None in a build without it (by name: the Base build tool does not follow it)."""
    try:
        return importlib.import_module("." + name, __package__)
    except ImportError:
        return None


class PhoneActionsMixin:
    ACTION_HANDLERS = ((954, '_act_phone_954'), (958, '_act_phone_958'), (1301, '_act_phone_1301'), (1303, '_act_phone_1303'), (1305, '_act_phone_1305'),)
    CLOSED_STEPS = ("_phone_mod_sync",)        # 2026-11-04: run by the host while ATS is closed (was in host._quiet_sync)

    def _phone_mod_sync(self):
        """0.74.23.40: the vent phone mod, kept up to date (ATS closed)."""
        from .phone import update_phone_mod
        try:
            pm = update_phone_mod()
        except OSError as e:
            self._log(f"Phone mod: could not update it ({e})")
            return
        if pm:
            self._log(f"Phone mod: updated to the game-screen version ({', '.join(pm)})")

    APPLY = {"phone_web": "_apply_phone_web"}

    def _apply_phone_web(self, f, key, v):
        if key == "s.phone_web_actions":
            if getattr(self, "phone_web", None) is not None:
                self.phone_web.allow_actions = bool(v)
        else:
            (self._phone_web_start if self.settings.get("phone_web") else self._phone_web_stop)()
            self._pw_status()

    def _act_phone_954(self, fid, action, arg):
        if not (action == "pw_qr"):
            return False
        import webbrowser
        if getattr(self, "phone_web", None) is not None:
            webbrowser.open(f"http://127.0.0.1:{self.phone_web.port}/pair")
        return True

    def _act_phone_958(self, fid, action, arg):
        if not (action == "pw_new"):
            return False
        s = self.settings
        import secrets
        s.set("phone_web_token", secrets.token_urlsafe(12))
        self._phone_web_stop()
        if s.get("phone_web"):
            self._phone_web_start()
        self._pw_status()
        return True

    def _act_phone_1301(self, fid, action, arg):
        if not (action in ("test_phone_open", "test_phone_note", "test_phone_sms")):
            return False
        self.test_phone(action.rsplit("_", 1)[1])
        return True

    def _act_phone_1303(self, fid, action, arg):
        if not (action == "cab_reset"):
            return False
        self.restore_feature("phone_cab")
        return True

    def _act_phone_1305(self, fid, action, arg):
        if not (action == "phone_screen_test"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        ok = probe_dashboard.send_command("SCREENTEST")
        status(self.t("phone_screen_test_sent") if ok else self.t("sky_no_probe"))
        return True

    # -- statuses the app knows ------------------------------------------------------------------------------------
    def _pw_status(self):
        w = getattr(self, "phone_web", None)
        self.feature_status("phone_web", self.t("pw_url", u=w.url()) if w else "")

    # -- the phone in the game (core 0.5.4+) ------------------------------
    def _phone_tick(self, d, st):
        if not hasattr(self, "phone"):
            from .phone import Phone
            if not self.settings.get("phone_same_v1"):       # 2026-11-03 (the maintainer): the phone's map = the app's map, once
                self.settings.set("phone_map_base", "same")
                self.settings.set("phone_same_v1", True)
            if not self.settings.get("phone_real_v1"):       # 2026-11-03 (the maintainer): the real map only, seen from further
                self.settings.set("phone_map_base", "same")
                if float(self.settings.get("phone_map_mpp") or 12) < 20:
                    self.settings.set("phone_map_mpp", 20)
                self.settings.set("phone_real_v1", True)
            if not self.settings.get("cab_flip_v1"):         # 2026-11-02 (the maintainer): the flip on for everybody, once
                self.settings.set("hud_cab_flip", True)
                self.settings.set("cab_flip_v1", True)
            self.phone = Phone(self.settings, probe_dashboard.send_command, play=lambda n: self.announcer.play([n]))
            self._ph = {}
            orig = self.phone.notify

            def notify(cat, icon, title, text, style="info", seconds=6):    # 0.55: the web phone gets every message
                if getattr(self, "phone_web", None) is not None:
                    self.phone_web.note(cat, icon, title, text, style)
                return orig(cat, icon, title, text, style, seconds)
            self.phone.notify = notify
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            self.phone.reset()
            return
        self.phone.cab_key = _cab_key(self)
        self.phone.config()
        if getattr(self, "phone_web", None) is not None:
            self._phone_web_feed(d, st)
        import time as _time                            # 0.74.23.23: the phone is always on (no switch)
        now = _time.monotonic()
        self.phone.feed(self._phone_fields(d, st))
        from .phone_map import PhoneMap
        from .radar_weather import ats_bearing, ats_north, game_night
        if not hasattr(self, '_phone_map'):
            self._phone_map = PhoneMap(self.data_dir)
        with probe_dashboard.lock:
            phone_state = dict(probe_dashboard.state.get('phone') or {})
        if phone_state.get('map'):
            # 0.64.4: kept fresh in the background too (every 90 s), so the page opens on a recent map, not black
            visible = phone_state.get('open') and phone_state.get('page') == 4
            pos = d.get('truck.world.placement')
            self.phone.feed(self._phone_map.tick(
                self.truck_ll(pos), getattr(getattr(self, 'radar', None), 'frame', None),
                self.settings.get('wx_source') == 'live',
                bool(self.settings.get('map_night_auto')) and game_night(d.get('game.time')),
                every=self._phone_map_every() if visible else 90, live_arrow=bool(phone_state.get('arrow')),
                bearing=ats_bearing(pos, d.get('truck.heading')), north=ats_north(pos), pos=pos,
                trail=self._phone_trail(), base=self._phone_map_base(),
                project=lambda x, z: self.truck_ll([x, 0.0, z]), heading=d.get('truck.heading'),
                mpp=self._phone_map_mpp(), layers=self._phone_layers(),
                grids=self._wind_grids() if hasattr(self, '_wind_grids') else None,
                alerts=self._phone_alerts(self.truck_ll(pos))))
        ph = self._ph
        # logbook: an hour, half an hour, out of time
        if st.get("known"):
            left = st.get("drive_left_signed", 999)
            for mark, style, key in ((60, "warn", "ph_hos_60"), (30, "warn", "ph_hos_30"), (0, "bad", "ph_hos_0")):
                was = ph.get("hos_left")
                if was is not None and was > mark >= left:
                    self.phone.notify("hos", "clock", self.t("ph_hos_t"), self.t(key), style, 8)
                    if mark == 0:
                        self._phone_sms_event("hos_over", now)
            ph["hos_left"] = left
        # new state / province
        reg = self.where.state if hasattr(self, "where") else None
        if reg and ph.get("state") and reg != ph["state"]:
            self.phone.notify("region", "map", self.t("ph_welcome", s=reg.replace("_", " ").title()),
                              self.t("ph_region", r=(self.where.region or "").replace("_", " ").title()), "good", 7)
        if reg:
            ph["state"] = reg
        # rain starts / stops
        rain = d.get("world.rain")
        if isinstance(rain, (int, float)):
            wet = rain > 0.15
            if ph.get("wet") is not None and wet != ph["wet"]:
                self.phone.notify("weather", "rain" if wet else "sun", self.t("ph_wx_t"),
                                  self.t("ph_rain" if wet else "ph_dry"), "info", 6)
            ph["wet"] = wet
        # text messages that fit the moment
        moment = set()
        needs = getattr(self, "needs", None)
        if needs is not None and needs.config.enabled and needs.level.get("hunger", 0) >= 75:
            moment.add("hungry")
        gt = d.get("game.time")
        if isinstance(gt, (int, float)) and gt > 0 and (int(gt) % 1440 >= 23 * 60 or int(gt) % 1440 < 4 * 60):
            moment.add("late")
        if isinstance(rain, (int, float)) and rain > 0.3:
            moment.add("rain")
        left = d.get("job.left")
        if d.get("job.on") and isinstance(left, (int, float)) and 0 < left < 120:
            moment.add("late_load")
        if self.settings.get("hud_n_sms"):
            got = self.phone.texts.tick(now, moment, float(self.settings.get("hud_sms_minutes") or 0),
                                        bool(self.settings.get("cb_nsfw")))
            if got:
                self.phone.sms(*got)

    # -- 0.55: the phone in your hand (web page on the home Wi-Fi) -----------------------------
    def _phone_web_start(self):
        pw = _addon("phone_web")
        if pw is None:                                  # Base: no phone in your hand
            return
        PhoneWeb = pw.PhoneWeb
        if not self.settings.get("phone_web_token"):
            import secrets
            self.settings.set("phone_web_token", secrets.token_urlsafe(12))
        if getattr(self, "phone_web", None) is None:
            self.phone_web = PhoneWeb(self.settings.get("phone_web_token"))
            if not self.phone_web.start():
                self._log(f"Phone web: could not start ({self.phone_web.error})")
                self.phone_web = None
                return
            self._log("Phone web: " + self.phone_web.url().split("?")[0])
            self._phone_web_poll()                    # one poll loop per server
        self.phone_web.allow_actions = bool(self.settings.get("phone_web_actions"))

    def _phone_web_poll(self):
        """0.55.1: buttons tapped on the phone = the in-game keys (the same events the probe sends)."""
        w = getattr(self, "phone_web", None)
        if w is None:
            return
        self.root.after(300, self._phone_web_poll)
        for a in w.take_actions():
            self._log(f"Phone button: {a}")
            self._do_button(a)

    def _do_button(self, a):
        """What the in-game keys do - for the phone page and the web UIs (0.56), nothing more."""
        if a.startswith("cb_"):
            self._inject_event("spf.cb_report", {"kind": a[3:]})
        elif a == "weigh":
            self._inject_event("spf.weigh", {})
        elif a in ("phone", "phone_next", "phone_prev"):
            probe_dashboard.send_command("PHONE " + {"phone": "toggle", "phone_next": "next", "phone_prev": "prev"}[a])
        elif a == "announce" and hasattr(self, "_announce_today"):    # the Tachograph addon
            self._announce_today()
        elif a == "pretrip" and hasattr(self, "_pretrip_start"):
            self._pretrip_start()
        elif a == "sleep" and hasattr(self, "_sleep_start"):  # 0.65.5
            self._sleep_start()
        elif a == "noloads" and hasattr(self, "waits_no_loads"):   # 0.73.66: the no-loads wait from the phone
            self.waits_no_loads()
        elif a.startswith("duty_") and hasattr(self, "_duty_set"):
            du = _addon("duty_ui")
            if du is not None and a[5:] in du.MANUAL:
                self._duty_set(a[5:])

    def _inject_event(self, name, data):
        """As if the probe had sent it: the ticks that count events pick it up."""
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            session.event_counts[name] += 1
            session.last_events[name] = dict(data)

    def _phone_web_stop(self):
        if getattr(self, "phone_web", None) is not None:
            self.phone_web.stop()
            self.phone_web = None

    def _phone_web_feed(self, d, st):
        self._pw_n = getattr(self, "_pw_n", 0) + 1
        extra = None
        if self._pw_n % 10 == 1:
            extra = {}
            lg = getattr(self, "ledger", None)
            led = _addon("ledger") if lg is not None else None
            if led is not None:
                from .game_calendar import date_for, describe
                Ledger = led.Ledger
                today = date_for(lg.created, d.get("game.time"))
                if today is not None:
                    tot = Ledger.totals(lg.between(today, today))
                    extra = {"spent": dollars(tot["spent"]), "earned": dollars(tot["earned"]), "date": describe(today)}
        self.phone_web.update(self._phone_fields(d, st), extra)

    def _phone_sms_event(self, trigger, now=None):
        if not hasattr(self, "phone") or not self.settings.get("hud_n_sms"):
            return
        import time as _time
        got = self.phone.texts.event(trigger, _time.monotonic() if now is None else now)
        if got:
            self.root.after(int(1000 * __import__("random").uniform(8, 25)), lambda: self.phone.sms(*got))

    def _phone_note(self, cat, icon, title, text, style="info", sec=6):
        if hasattr(self, "phone"):
            self.phone.notify(cat, icon, title, text, style, sec)
        if not hasattr(self, "_cal_note"):                    # Base: the calendar's road log is the hours addon's
            return
        try:                                                  # 0.73.99: everything the phone tells goes in the calendar
            from .calendar_log import FROM_PHONE
            pre = title in (self.t("pretrip_title"), self.t("spare_title"))
            kind = "pretrip" if pre else "game" if title == self.t("gamever_title") else FROM_PHONE.get(cat, "road")
            self._cal_note(kind, f"{title}: {text}" if text else title, style)
        except Exception as e:  # noqa: BLE001 - the log never stops a note
            self._log(f"Calendar log: {e}")

    def _phone_fields(self, d, st):
        from .tachograph import hm
        f = {}
        gt = d.get("game.time")
        if isinstance(gt, (int, float)) and gt > 0:
            m = int(gt) % 1440
            f["time"] = f"{m // 60:02d}:{m % 60:02d}"
            f["day"] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[int(gt) // 1440 % 7]
        temp = self.temp_now(d) if hasattr(self, "temp_now") else d.get("world.temperature")   # 0.73
        us = self.settings.get("fuel_unit") == "gal"
        if isinstance(temp, (int, float)):
            f["temp"] = f"{temp * 9 / 5 + 32:.0f}°F" if us else f"{temp:.0f}°C"
        rain = d.get("world.rain") or 0
        hour = int(gt) % 1440 // 60 if isinstance(gt, (int, float)) else 12
        f["wx"] = ("snow" if isinstance(temp, (int, float)) and temp < 0 else "rain") if rain > 0.15 else (
            "night" if hour >= 20 or hour < 6 else "sun")
        city = d.get("world.city")
        state = getattr(getattr(self, "where", None), "state", None)
        f["where"] = ", ".join(x for x in (city, state.replace("_", " ").title() if state else None) if x) or "On the road"
        on = d.get("job.on")
        f["job_on"] = 1 if on else 0
        if on:
            f["cargo"] = d.get("job.cargo") or "Cargo"
            f["from"], f["to"] = d.get("job.from") or "", d.get("job.to") or ""
            km = d.get("job.km")
            if isinstance(km, (int, float)) and km > 0:
                f["km"] = f"{km * 0.621371:,.0f} mi" if us else f"{km:,.0f} km"
            pay = d.get("job.income")
            f["pay"] = f"${pay:,.0f}" if isinstance(pay, (int, float)) and pay > 0 else ""
        if st.get("known"):
            cap = max(1, st.get("day_max") or 660)
            f["drive_left"] = hm(st["drive_left"])
            f["drive_frac"] = f"{min(1.0, st['drive_left'] / cap):.3f}"
            f["rest_note"] = self.t("ph_rest_note", r=hm(st["rest"])) if st.get("resting") else ""
            for key, used, mx in (("tacho_day", "day", "day_max"), ("tacho_week", "week", "week_max"),
                                  ("tacho_2w", "two_weeks", "two_weeks_max")):
                f[key] = f"{hm(st[used])} / {hm(st[mx])}"
                f[key + "_f"] = f"{min(1.0, st[used] / max(1, st[mx])):.3f}"
        needs = getattr(self, "needs", None)
        if needs is not None and needs.config.enabled:
            for k, v in needs.level.items():
                f["n_" + k] = f"{v:.0f}"
            f["battery"] = f"{max(3, 100 - needs.level.get('fatigue', 0)):.0f}"
            f["carry"] = needs.carry_text() or ""
        f["signal"] = 4 if self.settings.get("cb_enabled") else 0
        feed = getattr(self, "cb_feed", [])[-8:]
        for i in range(8):
            f[f"cb{i + 1}"] = f"{feed[i][0]}|{feed[i][1]}" if i < len(feed) else ""
        p = getattr(self, "_pending_last", None)
        if p is not None:
            f["pending"] = dollars(p["total_cents"]) if p["count"] else "$0"
            items = p["items"][-6:]
            for i in range(6):
                f[f"w{i + 1}"] = (f"{items[i]['reason'].split(' (')[0]}|{dollars(items[i]['amount_cents'])}"
                                  if i < len(items) else "")
        money = getattr(self, "_money_last", None)
        f["money"] = f"${money:,}" if isinstance(money, (int, float)) else ""
        f.update(self._phone_cards())
        return f

    def _phone_cards(self) -> dict:
        """0.73.65: the wallet's rewards cards, most points first: lc<n> = chain|tier|points|worth|showers + store."""
        out = {f"lc{i}": "" for i in range(1, 4)}
        lo = getattr(self, "loyalty", None)
        loy = _addon("loyalty") if lo is not None else None
        if loy is None or not lo.config.enabled:
            return out
        program, tier = loy.program, loy.tier
        t = self._loy_time if isinstance(getattr(self, "_loy_time", None), (int, float)) else None
        cards = sorted(lo.cards.values(), key=lambda c: -c.points)[:3]
        for i, c in enumerate(cards, 1):
            showers = len([x for x in c.showers if t is None or x > t])
            line = self.t("ph_card_line", s=showers, u=self.t("ph_card_use" if c.use_points else "ph_card_save"))
            out[f"lc{i}"] = "|".join(str(v).replace("|", "/") for v in (
                c.chain, tier(c.window_gallons(t))[0], f"{int(c.points):,}",
                dollars(int(c.points * program(c.chain).cents_per_point)), line))
        return out

    def test_phone(self, what):
        if not hasattr(self, "phone"):
            return
        if what == "open":
            probe_dashboard.send_command("PHONE toggle")
        elif what == "sms":
            self.phone.sms(*self.phone.texts._pick("random"))  # noqa: SLF001
        else:
            for cat, icon, title, text, style in (
                    ("needs", "water", "Thirsty", "Grab the water from the cup holder.", "warn"),
                    ("money", "money", "Charged $84.20", "Diesel snacks and a coffee at the truck stop.", "money"),
                    ("region", "map", "Welcome to Nevada", "Region: Southwest", "good")):
                self.phone.notify(cat, icon, title, text, style, 7)

    # 0.74.26 (the maintainer: "the phone and the app's map the same - the layers I leave on in the app show on the phone too")
    def _phone_layers(self) -> dict:
        s = self.settings
        return {"precip": s.get("map_precip") is not False, "clouds": bool(s.get("map_clouds")),
                "temp": bool(s.get("map_temp")), "wind": bool(s.get("map_wind")), "alerts": bool(s.get("map_alerts"))}

    def _phone_alerts(self, ll) -> list:
        """The NWS warnings at the truck (their areas), asked every 10 minutes in the background; none off the US."""
        import threading
        import time as _t
        if not self.settings.get("map_alerts") or not ll:
            return []
        now = _t.monotonic()
        if now - getattr(self, "_ph_alerts_at", -1e9) > 600 and not getattr(self, "_ph_alerts_busy", False):
            self._ph_alerts_at, self._ph_alerts_busy = now, True
            lat, lon = ll
            threading.Thread(target=self._phone_alerts_fetch, args=(lat, lon), daemon=True).start()
        return list(getattr(self, "_ph_alerts", []))

    def _phone_alerts_fetch(self, lat, lon):
        import json
        import urllib.request
        from .phone_map import alert_color
        try:
            req = urllib.request.Request(f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}",
                                         headers={"Accept": "application/geo+json",
                                                  "User-Agent": "ATS Trucker Life (game companion)"})
            with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - a fixed https host
                j = json.loads(r.read(4_000_000))
            out = []
            for f in j.get("features") or []:
                g, pr = f.get("geometry") or {}, f.get("properties") or {}
                if g.get("type") == "Polygon":
                    polys = [g["coordinates"][0]]
                elif g.get("type") == "MultiPolygon":
                    polys = [p[0] for p in g.get("coordinates") or []]
                else:
                    polys = []
                if polys:
                    out.append({"color": alert_color(pr.get("event") or "", pr.get("severity") or ""), "polys": polys})
            self._ph_alerts = out
        except Exception:  # noqa: BLE001 - offline / outside the US: none
            self._ph_alerts = []
        finally:
            self._ph_alerts_busy = False

    # 0.73.38: the phone's map on the game's own roads (the maintainer: the arrow off the green line, roads not the mods')
    def _phone_map_base(self) -> str:
        """2026-11-03 (the maintainer: "drop the roads, lay it on the real map"): the app's own base, always - the map of the
        game's roads (0.73.38) is retired."""
        return self.settings.get('map_base') or 'satellite'

    def _phone_map_mpp(self) -> float:
        try:
            return max(2.0, min(60.0, float(self.settings.get('phone_map_mpp') or 12)))
        except (TypeError, ValueError):
            return 6.0

    def _phone_map_every(self) -> float:
        """0.73.41: seconds between redraws of the shown map (the app draws it, off the game; the arrow moves every
        frame in the probe anyway). The game map needs no download, so it can be quick."""
        try:
            return max(1.0, min(30.0, float(self.settings.get('phone_map_every') or 3)))
        except (TypeError, ValueError):
            return 3.0

    def _phone_trail(self):
        """The green line only with its switch on (Settings > Phone). On the game map in game metres (x, z), else lat / lon."""
        if not self.settings.get('phone_trail'):
            return None
        if self._phone_map_base() != 'game':
            return self.trail_points(150)
        tr = getattr(self, '_trail', None)
        if tr is None or self.settings.get('map_trail') is False:
            return None
        return [[p[2], p[3]] if p is not None and len(p) >= 4 else None for p in tr.recent(150)]

    def _phone_keys_migration(self):
        """0.63.5 (the player's call): phone on Tab, "<" back, ">" next. SPF keeps the old keys in its settings file,
        so the old defaults (0 / -) are moved once - only those, a key the player chose stays. ATS must be closed
        (SPF writes the file back on exit): otherwise the next start tries again."""
        if self.settings.get("phone_keys_v1"):
            return
        from . import keybinds as kbm
        from .updater import ats_running
        path = kbm.settings_path(self._probe_dir())
        if path is None or not path.is_file() or ats_running():
            return
        keys = kbm.read(path)
        new = {}
        if keys.get(("Phone", "toggle")) == "KEY_0":
            new[("Phone", "toggle")] = "KEY_TAB"
        if keys.get(("Phone", "next")) == "KEY_HYPHEN":
            new[("Phone", "next")] = "KEY_PERIOD"
        new[("Phone", "prev")] = keys.get(("Phone", "prev")) or "KEY_COMMA"
        try:
            kbm.write(path, new)
        except OSError as e:
            self._log(f"Phone keys: {e}")
            return
        self.settings.set("phone_keys_v1", True)
        self._log("Phone keys: Tab = phone, < back, > next")


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings store ("cab." where the phone sits in each cab)
def _cab_key(a):
    return (a.cab.get("key") if hasattr(a, "cab") else None) or "default"


def _cab_get(a, name):
    from .phone import cab_place
    return cab_place(a.settings, _cab_key(a)).get(name)


def _cab_default(name):
    from .phone import CAB_DEFAULT
    return CAB_DEFAULT.get(name)


def _cab_set(a, name, value):
    from .phone import cab_place
    s, ck = a.settings, _cab_key(a)
    places = dict(s.get("hud_cab_places") or {})
    place = dict(cab_place(s, ck))
    place[name] = value
    places[ck] = place
    s.set("hud_cab_places", places)
    return None


settings_store.special_store("cab", _cab_get, _cab_default, _cab_set)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .edition import edition
    from .settings_schema import B, C, Feature, K, N
    # Base: the phone on the screen or in the cab; the vent phone (our accessory mod) once it works (the maintainer 2026-11-02)
    modes = ("screen", "cab") if edition() == "base" else ("screen", "cab", "accessory")
    return [
        (8, Feature("phone_web", "general", "pw_card", "pw_hint", on="s.phone_web",
                fields=(B("s.phone_web_actions", "pw_actions"),),
                actions=(("pw_qr", "pw_qr"), ("pw_new", "pw_new")), apply="phone_web", status=True)),
        (94, # 0.74.23.23 the maintainer: "take the phone's on / off switch out, leave it on all the time" - no switch
        Feature("phone", "cab", "phone_card", "hud_hint",
                fields=(C("s.hud_phone_corner", "hud_phone_corner", ((0, "corner_tl"), (1, "corner_tr"), (2, "corner_bl"), (3, "corner_br"))),
                        C("s.hud_toast_corner", "hud_toast_corner", ((0, "corner_tl"), (1, "corner_tr"), (2, "corner_bl"), (3, "corner_br"))),
                        N("s.hud_scale", "hud_scale", 60, 180, 5, "%"), B("s.hud_sound", "hud_sound"),
                        N("s.hud_sms_minutes", "hud_sms_minutes", 0, 600)),
                actions=(("test_phone_open", "test_phone_open"), ("test_phone_note", "test_phone_note"),
                         ("test_phone_sms", "test_phone_sms")))),
        (95, Feature("phone_cab", "cab", "phone_cab_title", "hud_cab_hint",
                fields=(C("s.hud_phone_mode", "phone_cab_title", modes, "hud_mode_"),
                        N("cab.x", "cab_x", -80, 80, unit="cm"), N("cab.y", "cab_y", -60, 40, unit="cm"),
                        N("cab.z", "cab_z", 25, 120, unit="cm"), N("cab.yaw", "cab_yaw", -70, 70, unit="°"),
                        N("cab.pitch", "cab_pitch", -70, 70, unit="°"), N("cab.size", "cab_size", 8, 40, unit="cm"),
                        # 2026-11-02 (the maintainer): "Flip" is right in every cab - always on, no switch (app_settings)
                        B("s.hud_cab_head", "cab_head"), N("s.hud_cab_sway", "cab_sway", 0, 300, 5, "%"))
                        # the vent phone's brightness: not in Base until the vent phone is (the maintainer 2026-11-02)
                        + (() if edition() == "base" else (N("s.hud_phone_bright", "phone_n_bright", 10, 100, 5, "%"),))
                        + (B("s.phone_trail", "phone_c_trail"),
                        N("s.phone_map_mpp", "phone_n_map_mpp", 2, 60, 1, "m/px"),
                        N("s.phone_map_every", "phone_n_map_every", 1, 30, 1, "s"),
                        K("s.phone_key_toggle", "phone_key_toggle"), K("s.phone_key_next", "phone_key_next"),
                        K("s.phone_key_prev", "phone_key_prev"),
                        B("s.phone_radio", "phone_c_radio")),
                actions=(("cab_reset", "cab_reset"),))),
        (96, Feature("phone_notes", "cab", "phone_notes_title", on="s.hud_toasts",
                fields=tuple(B("s.hud_n_" + c, "hud_n_" + c) for c in
                             ("cb", "needs", "money", "hos", "job", "region", "weather", "road", "sms")))),
    ]
