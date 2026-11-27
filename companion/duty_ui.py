"""0.57: the app side of the duty status (companion/duty.py): the buttons, the Backspace key, the pre-trip walk-around
(an animation in every UI + the steps as in-game notifications, then the clock skips), the yard / PC endings and the
defect a check may find without a pre-trip.

Backspace is registered only while American Truck Simulator is the window in front, so it never takes the key away
from other programs (Win32 RegisterHotKey is system-wide).
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import random
import sys
import time
from pathlib import Path
import tkinter as tk

from . import probe_dashboard

TAB = chr(9)
from .duty import MANUAL, Duty, DutyConfig, defect_found

PRETRIP_KEY = "backspace"
BUTTONS = ("off", "sleeper", "on", "yard", "pc")


from .ui_util import ats_in_front  # noqa: E402,F401 - 0.74.26: moved to ui_util (the radial keys need it in Base)


PRETRIP_SKIP_MAX = 10      # game minutes, at most, behind the black of getting back in after a pre-trip


class DutyMixin:
    """Needs: self.root, self.settings, self.t, self._log, self._toast, self._phone_note, self.tacho, self.needs."""

    # -- setup ---------------------------------------------------------------------------------------------------
    def _duty_init(self):
        self.duty_path = self.data_dir / "duty.json"
        self.duty = Duty.load(self.duty_path)
        self._duty_cfg_seen = None
        self._duty_apply_cfg()
        self._pretrip = None
        from .hotkey import HotkeyListener
        self._pretrip_key = HotkeyListener()
        self._pretrip_key_on = False

    def _duty_apply_cfg(self):
        raw = self.settings.get("duty_cfg") or {}
        if raw == self._duty_cfg_seen:
            return
        self._duty_cfg_seen = dict(raw)
        fields = DutyConfig.__dataclass_fields__
        self.duty.config = DutyConfig(**{k: v for k, v in raw.items() if k in fields}).clean()

    # -- once a second (from the tacho update) ---------------------------------------------------------------------
    def _duty_services(self, d) -> None:
        """What only rides on this tick. 2026-11-05: the service book, grip, the spare, flats and insurance moved to
        the host's own tick (host._services_tick) - in Base they belong to other addons and ran only with Duty."""
        if not hasattr(self, "_rate_meter"):                  # 0.74.0: game minutes per real minute (calendar forecast)
            from .wx_forecast import RateMeter
            self._rate_meter = RateMeter()
        if not d.get("game.paused"):
            self._rate_meter.feed(d.get("game.time"))

    def _duty_tick(self, d) -> bool:
        """Feeds the duty log; returns True when the tachograph must not count this as rest."""
        self._duty_apply_cfg()
        self._duty_services(d)          # 0.74.23.26: never behind Duty's switch (an audit: Duty off stopped them)
        if not self.duty.config.enabled:
            return False
        events = self.duty.update(d.get("game.time"), d.get("truck.speed"), bool(d.get("job.on")),
                                  bool(d.get("game.paused")), time.monotonic())
        for kind, value in events:
            if kind == "yard_end":
                self._toast(self.t("duty_yard_end", v=value, l=round(self.duty.config.yard_kmh)), "road", "warn",
                            self.t("duty_title"), "warn")
            elif kind == "pc_end":
                self._toast(self.t("duty_pc_end"), "road", "warn", self.t("duty_title"), "warn")
            elif kind == "slept":                                  # 0.64.3
                self._log(f"Duty: slept {value // 60}h{value % 60:02d} - status set to Sleeper")
                if hasattr(self, "_cal_note"):                    # 0.73.99: the calendar's day log
                    self._cal_note("rest", f"Slept {value // 60}h{value % 60:02d}")
        self._pretrip_engine_warn(d)                          # 0.74.21
        self._pretrip_key_tick()
        if self._pretrip:
            self._pretrip_watch(d)
        self._duty_saves = getattr(self, "_duty_saves", 0) + 1
        if self._duty_saves % 60 == 0:
            self.duty.save(self.duty_path)
        self._duty_paint()
        return self.duty.working() or bool(self._pretrip)

    def _pretrip_key_tick(self):
        # 0.74.22.3 (the maintainer: "the keys the app holds still do not work - e.g. Backspace", in the game's input wizard): the
        # key is taken (system-wide) only while a world is on screen - never in the game's menus, pause or main menu
        want = (bool(self.duty.config.enabled and self.duty.config.pretrip_enabled) and ats_in_front()
                and probe_dashboard.world_active())
        key = self.duty.config.pretrip_key or PRETRIP_KEY
        if self._pretrip_key_on and key != getattr(self, "_pretrip_key_name", key):
            self._pretrip_key.stop()                       # the key was changed in the settings
            self._pretrip_key_on = False
        self._pretrip_key_name = key
        if want != self._pretrip_key_on:
            if want:
                self._pretrip_key.start(key)
            else:
                self._pretrip_key.stop()
            self._pretrip_key_on = want
        if self._pretrip_key.poll():
            self._pretrip_key_press()
        self._walk_enter_tick(want and self.duty.config.walk_enter)
        self._walk_state_tick()
        self._sleep_key_tick()

    def _pretrip_key_press(self):
        """0.73.76 (the maintainer: "get out > you are by the truck > the pre-trip key > the list with the ticks > you go and check
        them"): the key only opens / closes the checklist when you are on foot.
        - right after a finding: repair it (0.70);
        - the list is open: close it;
        - on foot -> the list; in the cab -> out of the cab (our legs).
        2026-11-07 (the maintainer: "Scoatem pretripul vechi"): the quick walk-through is gone; without the Mechanical addon
        (its inspection book) there is no pre-trip ("Nu face pretrip si gata") - the key only gets you out and back."""
        p = self._pretrip
        if hasattr(self, "_ptf_offer_open") and hasattr(self, "ptf_repair") and hasattr(self, "_ptf_offer")                 and self._ptf_offer_open():                                             # Mechanical's findings
            self.ptf_repair(self._ptf_offer[1])
        elif p and p.get("foot") and not p.get("done") and not getattr(self, "_walking", False):
            self._walk_toggle(loud=True)                 # 0.74.21: back in the cab mid-check: out again, it goes on
        elif p and p.get("foot") and not p.get("done") and hasattr(self, "insp_close"):
            self.insp_close()
        elif getattr(self, "_walking", False):
            if self.pretrip_available():
                self._pretrip_start()
            else:
                self._walk_toggle(loud=True)               # no pre-trip without Mechanical: the key = back in the cab
        else:
            # 0.74.21 (the maintainer: "the ring only takes you out, then asks for Backspace"): out of the cab, and the
            # checklist opens by itself once you stand by the truck
            self._pt_after_out = self.pretrip_available()
            self._walk_toggle(loud=True)

    def pretrip_available(self) -> bool:
        """2026-11-07: the pre-trip is the Mechanical addon's inspection on foot - none without it."""
        return hasattr(self, "insp_wanted") and hasattr(self, "insp_start") and bool(self.insp_wanted())

    # -- 0.71: walk-around (probe 0.8.0 WALK) ----------------------------------------------------------------------------
    def _walk_toggle(self, loud: bool):
        """The pre-trip key in walk mode: out of the cab (the probe checks: stopped, parking brake, single player) or
        back in (at the driver's door)."""
        c = self.duty.config
        if getattr(self, "_walking", False):
            probe_dashboard.send_command("WALK stop")
            return
        d = probe_dashboard.telemetry()
        sp, brake = d.get("truck.speed"), d.get("truck.brake.parking")
        if not loud and ((isinstance(sp, (int, float)) and abs(sp) > 0.3) or brake is False or d.get("game.paused")):
            return                                     # Enter while driving / no brake: it was meant for the game
        # 0.73.30: the game's ground and walls first (probe 0.8.13, ; the probe falls back by itself)
        probe_dashboard.send_command(f"WALK physics {1 if c.walk_physics else 0}")
        probe_dashboard.send_command(f"WALK drive {0 if self.settings.get('walk_own_keys') is False else 1}")
        # 0.74.25.15: footsteps (tools/sfx/make_footsteps.py) - the surface from the map, when it was read
        steps = res.find("assets", "sounds", "steps")
        surf = str(getattr(self, "_surf_logged", "") or "").split(" ")[0].lower()
        kind = "gravel" if surf in ("gravel", "dirt") else "asphalt"
        # 0.74.25.19: the maintainer's recordings - snow when it snows / freezes after rain, wet when it rains
        rain, temp = d.get("world.rain"), d.get("world.temperature")
        if isinstance(rain, (int, float)) and rain > 0.05:
            kind = "snow" if isinstance(temp, (int, float)) and temp <= 0 else "wet"
        on = self.settings.get("walk_steps_on") is not False and steps.is_dir()
        probe_dashboard.send_command(f"WALK steps {kind} {steps if on else ''}".rstrip())
        # 0.74.25.42 (the maintainer: "the door / belt sounds come after it happened - start them the moment I press F"): the
        # core plays the door when you get back in (at its [F]); getting out, the sounds start here, with the key
        cab = res.find("assets", "sounds", "cab")
        probe_dashboard.send_command(("WALK cabsnd " + (str(cab) if self.settings.get("cab_sounds_on") is not False
                                                       and cab.is_dir() else "")).rstrip())
        cmd = (f"WALK start {c.walk_eye:.2f} {c.walk_speed:.2f} {c.walk_radius:.1f} {int(c.walk_collide)} "
               f"{int(c.walk_bob)} {int(c.walk_door)} {c.walk_door_m:.1f}")
        if not probe_dashboard.send_command(cmd):
            if loud:
                self._toast(self.t("walk_no_probe"), "road", "warn", self.t("pretrip_title"), "warn")
            return
        if not getattr(self, "_cab_standing", False) and not getattr(self, "_mc_standing", False):
            self.cab_sound("belt_off", -0.3, -0.35, 0.0)
        self.cab_sound("door_open", -0.6, 0.0, 0.0, 250)
        self.cab_sound("door_close", 0.0, 0.0, -0.9, 1500)      # behind you, while the screen is black

    def _walk_enter_tick(self, want: bool):
        """Enter keeps the game's use first: 0.4 s after it, if the game logged no action (refuel, service, a menu)
        and is not paused, it is the walk key."""
        if not hasattr(self, "_walk_enter"):
            from .hotkey import KeyWatcher
            self._walk_enter, self._walk_enter_on, self._walk_enter_at = KeyWatcher(), False, []
        if want != self._walk_enter_on:
            self._walk_enter.start("enter") if want else self._walk_enter.stop()
            self._walk_enter_on = want
        if want:
            self._walk_enter_at += self._walk_enter.poll()
        now = time.time()
        due = [t for t in self._walk_enter_at if now - t >= 0.4]
        self._walk_enter_at = [t for t in self._walk_enter_at if now - t < 0.4]
        if not due or not want:
            return
        with probe_dashboard.lock:
            acted = float(probe_dashboard.state.get("game_action_at") or 0)
            paused = (probe_dashboard.state.get("data") or {}).get("game.paused")
        if acted >= due[-1] - 0.1 or paused:
            return                                     # the game used Enter
        self._walk_toggle(loud=False)

    def cab_sound(self, name: str, x: float, y: float, z: float, delay_ms: int = 0):
        """0.74.25.19: one of the cab's sounds (tools/sfx/cut_clips.py - the maintainer's recordings) through the game's sound,
        placed from the head (x right, y up, z back)."""
        if self.settings.get("cab_sounds_on") is False:
            return
        path = res.find("assets", "sounds", "cab", f"{name}.wav")
        if not path.is_file():
            return
        cmd = f"SND play {x:.2f} {y:.2f} {z:.2f} 1.00 {path}"
        if delay_ms and hasattr(self, "root"):
            self.root.after(delay_ms, lambda: probe_dashboard.send_command(cmd))
        else:
            probe_dashboard.send_command(cmd)

    def _walk_state_tick(self):
        with probe_dashboard.lock:
            ws = dict(probe_dashboard.state.get("walk_state") or {})
        at = ws.get("at")
        if not at or at == getattr(self, "_walk_seen", None):
            return
        self._walk_seen = at
        state, why = ws.get("state"), str(ws.get("reason") or "")
        was = getattr(self, "_walking", False)
        self._walking = state == "walking"
        if self._walking and not was and getattr(self, "_pt_after_out", False):
            self._pt_after_out = False
            if not self._pretrip:
                self._pretrip_start()                     # 0.74.21: out for the pre-trip - the checklist at once
        if not self._walking and state in ("in_cab", "refused"):
            self._pt_after_out = False
        self._log(f"Walk-around: {state}" + (f" - {why}" if why else "") + f" ({ws.get('walked', 0)} m walked)")
        keys = {"stop the truck first": "duty_stop_first", "set the parking brake": "walk_brake",
                "go back to the driver's door": "walk_door", "multiplayer": "walk_mp",
                "the truck moved": "walk_moved", "parking brake released": "walk_moved"}
        if state == "refused" or why in keys:
            self._toast(self.t(keys.get(why, "walk_failed"), w=why), "road", "warn", self.t("pretrip_title"), "warn")

    # -- 0.65.5: sleep anywhere ----------------------------------------------------------------------------------------
    def _sleep_key_tick(self):
        cfg = self.duty.config
        if not hasattr(self, "_sleep_key"):
            from .hotkey import HotkeyListener
            self._sleep_key, self._sleep_key_on = HotkeyListener(), False
        want = (bool(cfg.enabled and cfg.sleep_enabled) and self._sleep_addon_on() and ats_in_front()
                and probe_dashboard.world_active())   # 0.74.22.3
        if self._sleep_key_on and cfg.sleep_key != getattr(self, "_sleep_key_name", cfg.sleep_key):
            self._sleep_key.stop()
            self._sleep_key_on = False
        self._sleep_key_name = cfg.sleep_key
        if want != self._sleep_key_on:
            if want:
                self._sleep_key.start(cfg.sleep_key)
            else:
                self._sleep_key.stop()
            self._sleep_key_on = want
        if self._sleep_key.poll():
            import time
            if time.monotonic() - getattr(self, "_sleep_done_at", -1e9) < 120:
                return                  # 0.69.12: a key pressed again right after a sleep does not stack another one
            self._sleep_start()

    @staticmethod
    def _sleep_addon_on() -> bool:
        """2026-11-06: sleeping is the Sleep anywhere addon's (the dev app / tests: every module is in)."""
        from . import modules
        return modules.ACTIVE is None or "sleep" in modules.ACTIVE

    def _sleep_start(self, hours=None, from_ring: bool = False):
        """The player's rules: only standing, with the parking brake set (the engine may run). The probe moves the game
        clock (SKIP, at most 240 min per command, so a 10 h sleep is three); the tacho counts it as rest, the duty log
        as sleeper berth, the driver wakes rested. Not in multiplayer (the probe refuses every write there)."""
        cfg = self.duty.config
        if getattr(self, "_sleeping", False):
            return
        with probe_dashboard.lock:
            st = dict(probe_dashboard.state)
        d = st.get("data") or {}
        sp = d.get("truck.speed")
        why = None
        if not cfg.enabled or not cfg.sleep_enabled or not self._sleep_addon_on():
            why = "sleep_off"
        elif not st.get("connected"):
            why = "duty_no_game"
        elif not isinstance(sp, (int, float)) or abs(sp) > 0.3:
            why = "duty_stop_first"
        elif d.get("truck.brake.parking") is not True:
            why = "sleep_brake"
        elif d.get("game.paused") and not from_ring:      # 0.78.1: the ring's own pause is no reason to refuse
            why = "duty_paused"
        elif self._pretrip:
            why = "sleep_busy"
        if why:
            self._toast(self.t(why), "road", "warn", self.t("sleep_title"), "warn")
            if hasattr(self, "_web_message"):
                self._web_message(self.t(why), "bad")
            return
        place = self._sleep_where(d)                       # 0.74.17: legal or not, bunk / seat / motel room
        if hours is None and self.settings.get("sleep_menu") is not False and self._sleep_menu_open(d, cfg, place):
            return                                         # 0.74.16: the hours dial asks first; its pick sleeps
        hours = float(hours or cfg.sleep_hours)
        mins = max(15, int(round(hours * 60)))            # 0.74.23.34: the dial in 15-minute steps
        from .sleep_menu import hm
        hs = hm(mins)[:-2] if hm(mins).endswith(" h") else hm(mins).replace(" h ", ":")   # "10" / "9:30" (+ " h" in the text)
        self._sleeping = True
        from .sleep_place import night_where
        self._night = {"where": night_where(place["place"], place["bed"]), "place": place["place"]}
        if hasattr(self, "_interop_event"):
            self._interop_event("sleep_start")             # 0.73.60: for other tools (ATS-Interop)
        self.duty.set("sleeper")
        if hasattr(self, "_tacho_week_headsup"):          # 0.74.25.85: the Tachograph addon - the week left, once a day
            self._tacho_week_headsup()
        self._toast(self.t("sleep_go", h=hs), "road", "info", self.t("sleep_title"), "info")
        self._log(f"Sleep: {hm(mins)} at {place['place']} ({place['bed']}) - the clock moves in steps of up to 4 h")

        import random as _random
        # 0.73.22: somebody may knock once, a while into the sleep (where the truck stands decides who / how likely)
        knock_at = _random.randint(60, max(60, mins - 60)) if self.settings.get("knock_on") else None
        knock_place = None
        limit = place.get("limit_h")
        if knock_at is not None and limit and hours > limit:
            # 0.74.17: past a rest area's posted limit a trooper / DOT may come, some time after it
            knock_at, knock_place = min(mins - 10, limit * 60 + _random.randint(0, 45)), "rest_area"
        done = [0]

        def step(left):
            if left <= 0:
                return finish(True)
            if knock_at is not None and 0 <= knock_at <= done[0] and hasattr(self, "knock_now"):
                dd = probe_dashboard.telemetry()
                done[0] = -10 ** 9                          # once per sleep
                if self.knock_now(dd, sleeping=True, place=knock_place):     # told to move on / a ticket: it ends
                    self._log(f"Sleep cut short by a knock: {mins - left} min slept")
                    return finish(True, cut=mins - left)
            n = min(240, left)
            if knock_at is not None and 0 <= done[0] < knock_at:
                n = min(n, knock_at - done[0])            # stop at the knock
            # 0.74.25.54 / core 0.9.42 (the maintainer: "after the sleep, 3 changes of weather / time"; "on that black screen
            # put a sleep animation"): black between the steps, the moon and the Zs on it
            probe_dashboard.send_command("SLEEPFX 1")
            if left == mins and hasattr(probe_dashboard, "skip_screen"):   # 0.80.0: the text + the clock with the moon
                with probe_dashboard.lock:
                    g0 = (probe_dashboard.state.get("data") or {}).get("game.time")
                wake = ""
                if isinstance(g0, (int, float)):
                    w = int(g0 + mins) % 1440
                    wake = f"{w // 60:02d}:{w % 60:02d}"
                probe_dashboard.skip_screen("sleep", self.t("sleep_title"), self.t("skip_sleep_t", h=hm(mins), w=wake or "?"),
                                            mins)
            probe_dashboard.send_command(f"SKIPMORE {1 if left - n > 0 else 0}")
            if not probe_dashboard.send_command(f"SKIP {n}"):
                return finish(False)
            if done[0] >= 0:
                done[0] += n
            # 0.74.23.36 (the maintainer: "it slept, then a sudden crash"): the next jump only once the world settled after
            # the last one (1.5 s was two jumps on top of each other)
            self.root.after(5000, lambda: step(left - n))

        def finish(ok, cut=None):
            import time
            self._sleeping = False
            probe_dashboard.send_command("SKIPMORE 0")
            self.root.after(2500, lambda: probe_dashboard.send_command("SLEEPFX 0"))   # after the screen is back
            if hasattr(probe_dashboard, "skip_screen_off_later"):
                probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 7000)                  # 0.80.0
            self._sleep_done_at = time.monotonic()
            if hasattr(self, "_interop_event"):
                self._interop_event("sleep_end")
            if ok and getattr(self, "needs", None) is not None and hasattr(self, "needs_path"):   # the needs addon
                lvl = self.needs.level
                slept = hours if cut is None else cut / 60
                lvl["fatigue"] = 0.0 if slept >= 7 else max(0.0, lvl["fatigue"] - 12 * slept)
                self.needs.save(self.needs_path)
            if ok and cut is not None:
                # 2026-11-10 (his log: a knock at 465 min of 10 h said "Slept 10 h - rested"): the real time slept; the
                # game's rest timer restarts only after 7 h or more (as our fatigue: >= 7 h = rested)
                hc = hm(cut)[:-2] if hm(cut).endswith(" h") else hm(cut).replace(" h ", ":")
                rested = cut >= 7 * 60
                self._toast(self.t("sleep_cut_rested" if rested else "sleep_cut", h=hc), "road", "warn",
                            self.t("sleep_title"), "good" if rested else "warn")
                if rested:
                    probe_dashboard.send_command("SLEPT")
                self._log(f"Sleep cut short: {hm(cut)} of {hm(mins)}" + ("" if rested else " - the game's rest timer kept"))
            elif ok:
                self._toast(self.t("sleep_done", h=hs), "road", "check", self.t("sleep_title"), "good")
                probe_dashboard.send_command("SLEPT")        # 0.74.16: the game's own rest timer restarts too
                self._log(f"Sleep done: {hm(mins)}")
            if ok:
                usd = place.get("room_usd")
                if usd and hasattr(self, "_ow_expense"):     # 0.74.17: the motel room (Ledger, CHARGE like the others)
                    with probe_dashboard.lock:
                        gt = (probe_dashboard.state.get("data") or {}).get("game.time")
                    self._ow_expense("motel", int(usd) * 100, "Motel room, one night", gt)
                    self._toast(self.t("sleep_motel_paid", f=usd), "road", "check", self.t("sleep_title"), "info")
                    self._log(f"Motel room: ${usd}")
            else:
                self._toast(self.t("sleep_fail"), "road", "warn", self.t("sleep_title"), "bad")
                self._log("Sleep: Trucker Life Core did not take the time skip")
            self.duty.save(self.duty_path)
            self._duty_paint()
        step(mins)

    # -- 0.74.16: the sleep hours dial (sleep_menu.py, probe sleep_menu.hpp) -------------------------------------------
    def _sleep_where(self, d: dict) -> dict:
        """0.74.17: sleep_place.summary for where the truck stands now (+ "spot")."""
        from .sleep_place import motel_price, summary
        w = self.where_parked(d) if hasattr(self, "where_parked") else {"place": "off_road", "spot": None}
        cab = (getattr(self, "cab", None) or {}).get("cab")
        wh = getattr(self, "where", None)
        room = self.settings.get("sleep_motel_room") is not False
        usd = motel_price(w.get("spot"), getattr(wh, "region", None), self.settings.get("sleep_motel_usd"))             if w["place"] == "motel" and room else None
        out = summary(w["place"], cab, getattr(wh, "state", None), usd, room)
        out["spot"] = w.get("spot")
        return out

    def _sleep_menu_open(self, d: dict, cfg, place: dict | None = None) -> bool:
        from .sleep_menu import CLOCK, clock, default_hours, options
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)):
            return False
        place = place or {}
        fatigue = float((getattr(self, "needs", None) and self.needs.level.get("fatigue")) or 0)
        job_left = d.get("job.left") if d.get("job.on") else None
        opts = options(gt, fatigue, job_left, place=place, steps=CLOCK)       # 0.74.23.37: the wake-up clock, 24 h
        send = probe_dashboard.send_command
        clean = lambda v: str(v).replace("|", "/").replace(TAB, " ")          # noqa: E731
        go = f"Sleep - room ${place['room_usd']}" if place.get("room_usd") else "Sleep"
        ok = send("SLEEPM text " + TAB.join(clean(x) for x in (
            "SLEEP - HOW LONG?", "Now " + clock(gt), go, "Cancel",
            default_hours(fatigue, cfg.sleep_hours, job_left) * 60, "0" if probe_dashboard.multiplayer() else "1",
            place.get("line", ""), place.get("level", 0), 10 * 60, int(gt) % 1440)))   # the legal rest; now (the clock)
        ok = ok and send("SLEEPM opts " + TAB.join("|".join(clean(o[k]) for k in ("h", "wake", "l1", "l2", "level"))
                                                   for o in opts))
        if not ok or not send("SLEEPM open"):
            return False
        self._sleepm_open = True
        self._sleepm_seen = self._sleepm_last().get("seq")
        self._log("Sleep: the hours dial is open")
        return True

    def _sleepm_last(self) -> dict:
        return probe_dashboard.core_event("spf.sleepm")

    def _sleepm_poll(self):
        """From the key loop while the dial is open: the pick -> sleep (0 = cancelled)."""
        ev = self._sleepm_last()
        if ev.get("seq") is None or ev.get("seq") == getattr(self, "_sleepm_seen", None):
            return
        self._sleepm_seen, self._sleepm_open = ev.get("seq"), False
        m = int(ev.get("h") or 0)                         # 0.74.23.34: minutes (probe 0.8.97)
        from .sleep_menu import hm
        self._log(f"Sleep dial: {hm(m)}" if m else "Sleep dial: cancelled")
        if m:
            self._sleep_after_dial(m / 60, 0)

    def _sleep_after_dial(self, hours: float, tries: int):
        """0.74.23.36 (the maintainer: "it does not sleep"): the dial paused the game; it comes back a moment after the dial
        closes - the sleep waits for it (else "the game is paused" stopped it)."""
        with probe_dashboard.lock:
            paused = bool((probe_dashboard.state.get("data") or {}).get("game.paused"))
        if paused and tries < 20:
            self.root.after(300, lambda: self._sleep_after_dial(hours, tries + 1))
            return
        self._sleep_start(hours=hours)

    # -- the buttons ------------------------------------------------------------------------------------------------
    def _duty_set(self, status: str):
        if status == "pretrip":
            return self._pretrip_start()
        if status == "sleep":
            return self._sleep_start()
        d = probe_dashboard.telemetry()
        why = self.duty.set(status, bool(d.get("job.on")))
        if why:
            self._toast(self.t(why), None, style="warn")
            if hasattr(self, "_web_message"):
                self._web_message(self.t(why), "bad")
            return
        self._log(f"Duty status: {status}")
        self.duty.save(self.duty_path)
        self._duty_paint()

    def _duty_buttons(self, parent, bg, fg, sel_bg, sel_fg, font):
        """A row of status chips + the pre-trip chip (v5 Drive and Driver pages)."""
        box = tk.Frame(parent, bg=bg)
        row = tk.Frame(box, bg=bg)
        row.pack(fill="x")
        row2 = tk.Frame(box, bg=bg)
        row2.pack(fill="x", pady=(2, 0))
        chips = {}
        for st in BUTTONS + ("pretrip", "sleep"):
            text = self.t("duty_" + st)
            w = tk.Label(row2 if st in ("pretrip", "sleep") else row, text=text, bg=bg, fg=fg, font=(font, 9, "bold"), padx=8,
                         pady=4, cursor="hand2", highlightthickness=1, highlightbackground="#2a3340")
            w.pack(side="left", padx=(0, 6), pady=(0, 4))
            w.bind("<Button-1>", lambda e, s=st: self._duty_set(s))
            chips[st] = w
        note = tk.Label(row2, text="", bg=bg, fg=fg, font=(font, 9))
        note.pack(side="left", padx=(4, 0))
        chips["_note"] = note
        rows = getattr(self, "_duty_chip_rows", [])
        rows.append((chips, bg, fg, sel_bg, sel_fg))
        self._duty_chip_rows = rows
        return box

    def _duty_paint(self):
        now = self.duty.status_now(None, False)
        for chips, bg, fg, sel_bg, sel_fg in getattr(self, "_duty_chip_rows", []):
            note = chips.get("_note")
            if note is not None:
                try:
                    done = self.duty.pretrip_today(self.duty.last_time)
                    note.configure(text=self.t("duty_pt_today" if done else "duty_pt_not"), fg="#4cc38a" if done else "#f2ae2e")
                except tk.TclError:
                    pass
            for st, w in chips.items():
                if st == "_note":
                    continue
                on = ((st == "pretrip" and bool(self._pretrip)) or (st == "sleep" and getattr(self, "_sleeping", False))
                      or (st == now and not self._pretrip))
                try:
                    w.configure(bg=sel_bg if on else bg, fg=sel_fg if on else fg)
                except tk.TclError:
                    pass

    def _pretrip_engine_warn(self, d):
        """0.74.21 (the maintainer: "a warning when you start the engine and have NOT done the pre-trip"): the engine going on
        without a pre-trip in this duty day - once a day, on the phone; nothing is blocked."""
        eng = d.get("truck.engine.enabled")
        prev, self._eng_prev = getattr(self, "_eng_prev", None), eng
        if not (prev is False and eng is True) or self.settings.get("pretrip_warn") is False:
            return
        if not self.duty.config.pretrip_enabled or self._pretrip:
            return
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)) or self.duty.pretrip_today(gt):
            return
        day = int(gt) // 1440
        if getattr(self, "_pt_warned_day", None) == day:
            return
        self._pt_warned_day = day
        self._toast(self.t("pt_engine_warn"), "road", "warn", self.t("pretrip_title"), "warn")
        self._log("Pre-trip: the engine started without a pre-trip today")

    # -- pre-trip ---------------------------------------------------------------------------------------------------
    def _pretrip_start(self):
        if self._pretrip:
            return
        with probe_dashboard.lock:
            st = dict(probe_dashboard.state)
        d = st.get("data") or {}
        sp = d.get("truck.speed")
        why = None
        if not self.duty.config.enabled:
            why = "duty_off_cfg"
        elif not self.duty.config.pretrip_enabled:
            why = "duty_pretrip_off"
        elif not self.pretrip_available():
            why = "duty_pretrip_mech"                     # 2026-11-07: no pre-trip without the Mechanical addon
        elif not st.get("connected"):
            why = "duty_no_game"
        elif isinstance(sp, (int, float)) and abs(sp) > 0.5:
            why = "duty_stop_first"
        elif d.get("game.paused"):
            why = "duty_paused"
        if why:
            self._toast(self.t(why), "road", "warn", self.t("pretrip_title"), "warn")
            if hasattr(self, "_web_message"):
                self._web_message(self.t(why), "bad")
            return
        minutes = self.duty.pretrip_minutes()
        self._pretrip = {"started": time.time(), "mono": time.monotonic(), "minutes": minutes,
                         "game_t0": d.get("game.time"), "before": self.duty.manual, "done": False, "foot": True}
        before = self.duty.manual
        self.duty.set("on")
        if hasattr(self, "insp_start") and self.insp_start():    # the Mechanical addon's inspection book
            self._log(f"Pre-trip inspection on foot started (up to {minutes} min)")   # 0.73.68: walked round for real
            return
        self._pretrip = None                              # the core did not take the inspection: nothing started
        self.duty.manual = before
        self._toast(self.t("pretrip_abort"), "road", "warn", self.t("pretrip_title"), "warn")
        self._log("Pre-trip on foot could not start (INSPECT refused)")

    def _pretrip_watch(self, d):
        """Moving during the walk-around stops it (nothing is skipped, the status goes back)."""
        p = self._pretrip
        sp = d.get("truck.speed")
        if p and not p["done"] and isinstance(sp, (int, float)) and abs(sp) > 1.0:
            st = getattr(self, "_insp", None)
            if p.get("foot") and st and st.get("done") and hasattr(self, "_insp_partial"):
                self._insp_partial()                      # 0.74.23.14: what was checked counts, the rest unseen
                return
            self._pretrip = None
            self.duty.manual = p["before"]
            self._toast(self.t("pretrip_abort"), "road", "warn", self.t("pretrip_title"), "warn")

    def _pretrip_finish(self):
        p = self._pretrip
        p["done"] = True
        # 2026-11-08 (the maintainer: "dar asta, nu mai e ok, ca oricum pierd timpul cu mersul pe langa camion"; then "poti sari
        # timpul la pre-check (cateva minute in game) dar doar in loading screenul de la urcarea in camion"): no screen
        # here. What the walk did not take yet, a few minutes at most, passes behind the black of getting back in.
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        self.duty.pretrip_done(gt or p["game_t0"] or 0)
        walked = gt - p["game_t0"] if isinstance(gt, (int, float)) and isinstance(p["game_t0"], (int, float)) else 0
        rest = int(min(PRETRIP_SKIP_MAX, max(0, p["minutes"] - walked)))
        if rest >= 1 and getattr(self, "_walking", False) and probe_dashboard.send_command(f"WALK skipin {rest}"):
            self._log(f"Pre-trip: {rest} game min pass when you get back in")
        if self.duty.config.pretrip_stretch and getattr(self, "needs", None) is not None and hasattr(self, "needs_path"):
            self.needs.level["stretch"] = 0.0                # out of the cab, walking round the truck
            self.needs.last_time = None
            self.needs.save(self.needs_path)
        self.duty.save(self.duty_path)
        self._toast(self.t("pretrip_done"), "road", "check", self.t("pretrip_title"), "good")
        self._log("Pre-trip inspection done (the time is the walk: the clock was not moved)")
        if hasattr(self, "_maint_pretrip_note"):
            self._maint_pretrip_note()          # 2026-11-05: the Mechanical addon's service book
        if hasattr(self, "scene_pretrip_seen"):
            self.scene_pretrip_seen()                      # 0.73.19: now and then somebody saw it
        self.root.after(3500, self._pretrip_end)

    def _pretrip_end(self):
        self._pretrip = None
        self._duty_paint()

    # -- a check without a pre-trip ------------------------------------------------------------------------------------
    def _duty_defect_check(self, d):
        cfg = self.duty.config
        if not cfg.enabled:
            return
        gt = d.get("game.time")                 # 0.69.19: one look per stop - never twice within 2 game hours
        if isinstance(gt, (int, float)) and gt - getattr(self, "_defect_at", -1e9) < 120:
            return
        self._defect_at = gt if isinstance(gt, (int, float)) else -1e9
        from .ui_state import PARTS
        worst = max(((d.get(k), v) for k, v in PARTS.items() if isinstance(d.get(k), (int, float))), default=None)
        pct = round(worst[0] * 100) if worst else None
        if defect_found(random.Random(), self.duty.pretrip_today(d.get("game.time")), pct, cfg):
            self._toast(self.t("duty_defect", p=self.t(worst[1]).lower(), v=pct), "road", "warn",
                        self.t("pretrip_title"), "bad")
            self._log(f"Check without a pre-trip today: {worst[1]} {pct}% written up")

    # -- settings card (Settings > Tachograph) -------------------------------------------------------------------------


__all__ = ["DutyMixin", "MANUAL"]
