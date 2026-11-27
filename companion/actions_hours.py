"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Hours & Logbook (free addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
from . import probe_dashboard
from pathlib import Path
import random

from . import ui_state

from . import settings_store
from dataclasses import asdict


class HoursActionsMixin:
    ACTION_HANDLERS = ((1016, '_act_hours_1016'),)

    APPLY = {"parking": "_apply_parking"}

    def _apply_parking(self, f, key, v):
        if self.settings.get("park_mod") and hasattr(self, "_parking_mod_sync"):   # the Game mods addon
            self._later("park_mod", 3000, self._parking_mod_sync)

    def _act_hours_1016(self, fid, action, arg):
        if not (action == "waits_noload"):
            return False
        self.waits_no_loads()
        return True

    # -- full truck stops (0.41) ------------------------------------------------------
    def _parking_text(self, kind, **kw):
        import csv as _csv
        import random as _r
        if not hasattr(self, "_parking_texts"):
            self._parking_texts = {}
            try:
                with open(res.find("data", "parking_texts.csv"), encoding="utf-8-sig", newline="") as f:
                    for row in _csv.DictReader(f):
                        self._parking_texts.setdefault(row["kind"], []).append((row["title"], row["text"]))
            except OSError:
                pass
        title, text = _r.choice(self._parking_texts.get(kind) or [(self.t("cond_title"), kind)])
        try:
            return title, text.format(**kw)
        except (KeyError, IndexError):
            return title, text

    def _parking_tick(self, d):
        pos = d.get("truck.world.placement") or [None, None, None]
        place = (self.where_parked(d)["place"] if self.parking.config.enabled and self.parking.spots
                 and hasattr(self, "where_parked") else None)          # where_parked: Law & Road's
        ev = self.parking.tick(d.get("game.time"), pos[0], pos[2], d.get("truck.speed"),
                               bool(d.get("truck.brake.parking")), place)
        self._parking_probe_log(d, pos)
        import time as _time
        if self.parking.found_spot:              # 0.55.11: recorded lines for a free spot / staying on a full lot
            self.parking.found_spot = False
            if self.settings.get("cond_voice") and random.random() < 0.5:
                self.announcer.play(["react_lot_spot_found"])
        if self.parking.illegal and self.parking.at is not None:
            since = getattr(self, "_illegal_since", None)
            if since is None:
                self._illegal_since = _time.monotonic()
            elif since > 0 and _time.monotonic() - since > 120:
                self._illegal_since = -1.0           # once per stop
                if self.settings.get("cond_voice"):
                    self.announcer.play(["react_lot_illegal"])
        else:
            self._illegal_since = None
        if not ev:
            return
        nxt = ev["next"]
        place = self.t("park_" + nxt["type"]) if nxt else self.t("park_truck_stop")
        dist = f"{ev['dist_mi']} mi" if ev["dist_mi"] is not None else "?"
        title, text = self._parking_text(ev["event"], next=place, dist=dist)
        self._toast(text + " " + self.t("park_off_lot"), "needs", "map", title, "bad")
        self._log(f"Parking: left the {ev['spot']['type']} without a spot, stopped on {ev['place']} - next {place} {dist}")
        if self.settings.get("cond_voice"):
            self.announcer.play(["react_lot_full"])

    def _parking_probe_log(self, d, pos):
        """0.43 finder (read-only): stopped with the parking brake at a lot, log once how many AI vehicles the probe
        sees and how many stand still. Compared with what the player sees there, it tells whether the game's parked
        trucks are in SPF's vehicle list (then the app can count the real lot) or only scenery."""
        gt = d.get("game.time")
        if not d.get("truck.brake.parking") or abs(d.get("truck.speed") or 0) > 0.5 or pos[0] is None                 or not isinstance(gt, (int, float)) or not self.parking.spots:
            if abs(d.get("truck.speed") or 0) > 2:
                self._park_seen = None
            return
        spot, dist = self.parking.nearest(pos[0], pos[2], {"truck_stop", "rest_area", "parking"})
        if spot is None or dist > self.parking.config.arrive_m:
            return
        key = (spot["x"], spot["y"])
        if getattr(self, "_park_seen", None) == key:
            return
        self._park_seen = key
        hour = (gt % 1440) / 60
        self._log(f"Parking check: {spot['type']} {dist:.0f} m away, game {int(hour):02d}:{int(gt % 60):02d}, "
                  f"app odds {self.parking.occupancy(spot, gt, getattr(self.where, 'region', None)):.0f}%, "
                  f"probe sees {d.get('world.vehicles')} AI vehicles, {d.get('world.vehicles_slow')} standing. "
                  "How many parked trucks do YOU see?")

    def _long_stop_tick(self, d):
        """A refuel may turn into a long stop: the probe moves the game clock forward (SKIP)."""
        import random as _random
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            n = session.counts.get("derived_refuel", 0)
        seen = getattr(self, "_long_stop_seen", None)
        self._long_stop_seen = n
        speed = d.get("truck.speed")
        if isinstance(speed, (int, float)) and abs(speed) > 3:
            self._long_stop_taken = False                  # the truck left: the next stop may be a long one
        if seen is None or n <= seen or not self.settings.get("long_stop"):
            return
        if getattr(self, "_long_stop_taken", False):       # 2026-11-08: one refuel seen twice (508 l + 161 l) = two stops
            self._log("Long stop not taken: there was one at this stop")
            return
        if _random.random() * 100 >= float(self.settings.get("long_stop_chance") or 0):
            return
        sp = d.get("truck.speed")
        if not isinstance(sp, (int, float)) or abs(sp) > 0.5:
            # 0.63.6: the refuel event can arrive after the truck has left the pump - never jump the clock (and
            # eat the "long stop" meal) while driving
            self._log(f"Long stop not taken: the truck is moving ({sp})")
            return
        maxed = sum(1 for v in self.needs.level.values() if v >= 90)
        minutes = min(110, int(_random.uniform(30, 75)) + 20 * maxed)
        left, gps = d.get("job.left"), d.get("truck.navigation.time")
        if d.get("job.on") and isinstance(left, (int, float)) and isinstance(gps, (int, float)) and gps > 0:
            room = left - gps / 60 - 30                    # 0.73.22: never makes the load late ( buffer)
            if room < 30:
                self._log(f"Long stop not taken: the load is due ({left:.0f} min left, GPS {gps / 60:.0f} min)")
                return
            minutes = int(min(minutes, room))
        if hasattr(probe_dashboard, "skip_screen"):                       # 0.80.0: the waiting screen
            probe_dashboard.skip_screen("rest", self.t("ph_stop"), self.t("skip_stop_t", m=minutes), minutes)
            probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 9000)
        if not probe_dashboard.send_command(f"SKIP {minutes}"):
            return
        self._long_stop_taken = True
        if getattr(self, "needs", None) is not None and hasattr(self, "needs_path"):   # the needs addon
            self.needs.level["stretch"] = 0.0
            self.needs.level["fatigue"] = max(0.0, self.needs.level["fatigue"] - 10)
            self.needs.last_time = None                    # no growth for the skipped minutes
            self.needs.save(self.needs_path)
        self._toast(self.t("long_stop_done", m=minutes), "road", "fuel", self.t("ph_stop"), "info")
        self._log(f"Long stop at the truck stop: +{minutes} min" + (f" ({maxed} need(s) at 90 %+)" if maxed else ""))

    def _cal_log(self):
        """0.73.99: the day log of the profile being played (data/calendar/<profile>.jsonl)."""
        from .calendar_log import CalendarLog
        lg = getattr(self, "ledger", None)
        prof = getattr(lg, "profile", None) or "default"
        cur = getattr(self, "_cal_log_obj", None)
        if cur is None or cur[0] != prof:
            cur = self._cal_log_obj = (prof, CalendarLog(self.data_dir / "calendar" / f"{prof}.jsonl"))
        return cur[1]

    def _cal_note(self, kind: str, text: str, style: str = "info"):
        """One line in the calendar's day log - if the log and that kind are switched on (Settings > Calendar)."""
        s = self.settings
        if s.get("cal_log_on") is False or s.get(f"cal_k_{kind}") is False:
            return
        day = self._game_date() if hasattr(self, "_game_date") else None
        if day is None:
            return
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        self._cal_log().add(day.isoformat(), gt, kind, text, style)

    def _job_note_tick(self, d):
        """Any job: a notification and maybe a text when one starts."""
        on = d.get("job.on")
        if not isinstance(on, bool):
            return
        was, self._job_note_on = getattr(self, "_job_note_on", None), on
        if was is False and on:
            km = d.get("job.km")
            us = self.settings.get("fuel_unit") == "gal"
            dist = (f"{km * 0.621371:,.0f} mi" if us else f"{km:,.0f} km") if isinstance(km, (int, float)) and km > 0 else ""
            if hasattr(self, "_phone_note"):                # the phone addon
                self._phone_note("job", "truck", d.get("job.cargo") or self.t("ph_new_job"),
                                 " ".join(x for x in (f"{d.get('job.from') or ''} -> {d.get('job.to') or ''}", dist) if x.strip()),
                                 "info", 8)
            if hasattr(self, "_phone_sms_event"):
                self._phone_sms_event("new_job")

    def _parking_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .parking import Parking, ParkingConfig                  # 0.41: full truck stops
        self.parking = Parking.load(self.data_dir / "sleep_spots.json", ParkingConfig.from_dict(self.settings.get("parking_cfg")))
        if not self.settings.get("parking_paused_v1"):
            # 0.55.12 (the player's call): the app cannot see the trucks parked in the game, so its "lot full" can
            # contradict what is on screen - off until it can read the real lot; the switch stays in Settings
            self.parking.config.enabled = False
            self.settings.set("parking_cfg", self.parking.config_dict())
            self.settings.set("parking_paused_v1", True)
        if not self.settings.get("parking_observed_v1"):
            # 0.74.17: back on - it no longer guesses a full lot, it follows where the player really parked
            self.parking.config.enabled = True
            self.settings.set("parking_cfg", self.parking.config_dict())
            self.settings.set("parking_observed_v1", True)

    def _parking_reload(self):
        """The full-lots data again (a content pack may have just brought sleep_spots.json)."""
        from .parking import Parking
        self.parking = Parking.load(self.data_dir / "sleep_spots.json", self.parking.config)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings stores ("park." the full lots, "duty." the duty status)
def _park_fresh():
    from .parking import ParkingConfig
    return ParkingConfig()


def _duty_obj(a):
    from .duty import DutyConfig
    raw = a.settings.get("duty_cfg") or {}
    return DutyConfig(**{k: v for k, v in raw.items() if k in DutyConfig.__dataclass_fields__}).clean()


def _duty_fresh():
    from .duty import DutyConfig
    return DutyConfig()


settings_store.obj_store("park", lambda a: a.parking.config, _park_fresh,
                         lambda a, obj: a.settings.set("parking_cfg", a.parking.config_dict()))
settings_store.obj_store("duty", _duty_obj, _duty_fresh, lambda a, obj: a.settings.set("duty_cfg", asdict(obj.clean())))


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N, T
    return [
        (41, Feature("parking", "driver", "park_card", "park_hint", on="park.enabled",
                fields=(N("park.busy", "park_busy", 0, 100, unit="%"), N("park.night_from", "park_f_night_from", 0, 23),
                        N("park.night_to", "park_f_night_to", 0, 23), N("park.illegal_quality", "park_f_illegal_quality", 0, 100)),
                apply="parking")),  # 0.74.17: the game fills the lots; the app follows where the truck really parked
        (44, Feature("duty", "hours", "duty_card", "duty_hint", on="duty.enabled",
                fields=(B("duty.on_duty_breaks_rest", "duty_c_on_duty_breaks_rest"), B("duty.yard_enabled", "duty_c_yard_enabled"),
                        B("duty.pc_enabled", "duty_c_pc_enabled"), N("duty.yard_kmh", "duty_n_yard_kmh", 5, 40),
                        N("duty.yard_grace_s", "duty_n_yard_grace_s", 1, 30)))),
        (49, # 0.73.99: the calendar's day log (calendar_log.py) - what gets noted, kind by kind
        Feature("cal_log", "hours", "cal_title", "cal_hint", on="s.cal_log_on",
                fields=tuple(B(f"s.cal_k_{k}", f"cal_k_{k}") for k in
                             ("road", "pretrip", "job", "money", "rest", "needs", "weather", "cb", "game")),
                tags=("calendar", "journal", "log", "diary", "history", "day"))),
        (50, # 0.73.18: waiting at the dock ( tables; companion/waits.py)
        Feature("waits", "hours", "waits_title", "waits_hint", on="s.waits_on",
                fields=(B("s.waits_pickup", "waits_c_pickup"), B("s.waits_delivery", "waits_c_delivery"),
                        C("s.waits_preset", "waits_preset", ("real", "medium", "easy"), "wp_"),
                        B("s.waits_owner", "waits_c_owner"), B("s.waits_pay", "waits_c_pay"),
                        N("s.waits_rate", "waits_n_rate", 0, 150, 1, "$/h"), N("s.waits_pay_pct", "waits_n_pay_pct", 0, 100, 5, "%"),
                        N("s.waits_noload_max", "waits_n_noload_max", 1, 24, 1, "h")),
                actions=(("waits_noload", "noload_btn"),),
                tags=("loading", "unloading", "dock", "detention", "wait", "no loads"))),
        (52, # 0.73.19: police / DOT / gate scenes
        Feature("scenes", "hours", "scenes_title", "scenes_hint", on="s.scenes_on",
                fields=(B("s.scenes_voice", "scenes_c_voice"), B("s.scenes_dialog", "scenes_c_dialog"), B("s.scenes_skip_button", "scenes_c_skip"),
                        T("s.scenes_audio_src", "scenes_audio_src", wide=True),
                        N("s.scenes_volume", "scenes_n_volume", 0, 300, 5, "%"),
                        B("s.scenes_glass", "scenes_c_glass"),     # 0.74.4: muffled behind a shut window
                        B("s.scenes_pullover", "po_c_on"), N("s.scenes_police_pct", "po_n_pct", 0, 100, 5, "%"),
                        N("s.scenes_pullover_s", "po_n_s", 15, 600, 5, "s"),
                        N("s.scenes_flee_fine", "po_n_fine", 0, 10000, 100, "$"),
                        N("s.scenes_leave_s", "po_n_leave_s", 5, 120, 5, "s"),
                        N("s.scenes_leave_fine", "po_n_leave_fine", 0, 10000, 100, "$"),
                        # 0.73.52: the patrol car's lights on the edges of the screen (probe 0.8.28)
                        B("s.po_lights", "po_c_lights"), N("s.po_lights_pct", "po_n_lights", 5, 150, 5, "%"),
                        C("s.po_lights_style", "po_lights_style", (("soft", "po_ls_soft"), ("flash", "po_ls_flash"))),
                        B("s.po_lights_night", "po_c_lights_night"), B("s.po_lights_streaks", "po_c_streaks"),
                        B("s.po_spawn", "po_c_spawn"),            # 0.74.19: the game's own police car (spawn)
                        N("s.scenes_pretrip_pct", "scenes_n_pretrip", 0, 100, 1, "%"),
                        B("s.scenes_limit", "scenes_c_limit"),
                        N("s.scenes_gap_s", "scenes_n_gap", 0, 900, 15, "s"),
                        N("s.scenes_place_min", "scenes_n_place", 0, 240, 5, "min"),
                        N("s.scenes_max_lines", "scenes_n_lines", 1, 8, 1, "")),
                actions=(("po_lights_test", "po_lights_test"),),
                tags=("police", "trooper", "dot", "guard", "gate", "inspection", "scale"))),
        (66, Feature("long_stop", "roads", "stop_card", "stop_hint", on="s.long_stop",
                fields=(N("s.long_stop_chance", "nf_stop_chance", 0, 100, unit="%"),))),
    ]


# 0.74.26 (docs/MODULAR_BASE.md): the snapshot's "duty" section (moved from ui_state)
def duty_block(app, now) -> dict | None:
    """0.57: the duty status, today's paper-log rows (off / sleeper / driving / on) and the pre-trip walk-around."""
    duty = getattr(app, "duty", None)
    if duty is None:
        return None
    rows = duty.day_rows(now)
    return {"on": duty.config.enabled, "status": duty.status_now(None, False), "manual": duty.manual,
            "yard_kmh": duty.config.yard_kmh, "pc": duty.config.pc_enabled, "yard": duty.config.yard_enabled,
            "pretrip": duty.config.pretrip_enabled,
            "pretrip_today": duty.pretrip_today(now), "rows": rows["rows"], "totals": rows["totals"],
            "now_of_day": (now % 1440) if isinstance(now, (int, float)) else None,
            "walk": app.pretrip_state() if hasattr(app, "pretrip_state") else None,
            "labels": {k: app.t("duty_" + k) for k in ("off", "sleeper", "on", "yard", "pc", "pretrip", "sleep", "driving")}}


ui_state.state_block("duty", lambda app, d, gt: duty_block(app, gt))
