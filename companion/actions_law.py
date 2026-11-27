"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Law & Road (paid addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import probe_dashboard
from .ui_util import dollars
from pathlib import Path
import math

from . import settings_store
from dataclasses import asdict


class LawActionsMixin:
    ACTION_HANDLERS = ((1014, '_act_law_1014'), (1044, '_act_law_1044'), (1046, '_act_law_1046'), (1048, '_act_law_1048'),)

    APPLY = {"traffic": "_apply_traffic"}

    def _apply_traffic(self, f, key, v):
        if hasattr(self, "traffic"):
            self._traffic_reset()
        if self.settings.get("traffic_mod") and hasattr(self, "_traffic_mod_sync"):   # the Game mods addon
            self._traffic_mod_sync()

    def _act_law_1014(self, fid, action, arg):
        if not (action == "po_lights_test"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        status(self.t("po_lights_sent") if self._po_lights(10) else self.t("sky_no_probe"))
        return True

    def _act_law_1044(self, fid, action, arg):
        if not (action == "test_traffic"):
            return False
        self.test_traffic()
        return True

    def _act_law_1046(self, fid, action, arg):
        if not (action == "test_insp"):
            return False
        self.test_inspection()
        return True

    def _traffic_shape_built(self) -> str:
        """0.74.23.41 (an audit): the hours live in the traffic mod only when the bundle the game loads really
        holds our shaped spawn rules - a ticked switch with no file (or a build that never ran) is the game's own
        shape. Read once per bundle file change. 2026-11-10: "flat" = the flat build (the app owns the hours),
        "stepped" = one built before it (its car rules still hold the hours, until the app rebuilds it), "" = none."""
        from . import mod_bundle as mb
        from .game_files import MODS
        from .traffic_mod import FLAT_MARK, SPAWN
        out = Path(MODS) / mb.BUNDLE
        try:
            stamp = out.stat().st_mtime
        except OSError:
            return ""
        got = getattr(self, "_traffic_shape_seen", None)
        if got and got[0] == stamp:
            return got[1]
        import zipfile
        try:
            with zipfile.ZipFile(out) as z:
                text = z.read(SPAWN).decode("utf-8", "replace") if SPAWN in z.namelist() else ""
            ok = "flat" if FLAT_MARK in text else "stepped" if "(ATS Trucker Life)" in text else ""
        except (OSError, zipfile.BadZipFile, KeyError):
            ok = ""
        self._traffic_shape_seen = (stamp, ok)
        if not ok and self.settings.get("traffic_mod"):
            self._log("Traffic: the bundle holds no shaped hours yet (Generate with ATS closed) - the game's own shape counts")
        return ok

    def _traffic_reset(self):
        """0.74.23.41 (an audit): both controllers forget what they sent, so the next tick sends the value again
        (after off / on, a reconnect, a settings change). The real-curve one used to keep its old value and stay quiet."""
        if hasattr(self, "traffic"):
            self.traffic.reset()
        if hasattr(self, "_real_traffic"):
            self._real_traffic.reset()

    def _traffic_tick(self, d):
        """Rush hour: send the probe the new g_traffic value when the game hour changes."""
        if not hasattr(self, "traffic"):
            from .traffic import TrafficSchedule
            self.traffic = TrafficSchedule()
            self._traffic_on = None
        on = bool(self.settings.get("traffic_enabled"))
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            self._traffic_reset()                       # resend after a reconnect
            return
        if not on:
            if self._traffic_on:                       # switched off: back to the game's own density
                if probe_dashboard.send_command("TRAFFIC 1"):
                    self._log("Traffic: back to the game's normal density.")
                self._traffic_reset()
            self._traffic_on = False
            return
        self._traffic_on = True
        shape = (self.settings.get("traffic_mod") and self.settings.get("traffic_shape") is not False
                 and self._traffic_shape_built()) or ""      # 0.74.23.41 (an audit): the mod, not the tick
        if self.settings.get("traffic_real") is not False:          # 0.73.17: real curves
            self._traffic_real_tick(d, shape or False)
            return
        # 0.64: with the stepped traffic mod the hours live in the mod (by road type); the app adds only the weekday.
        # The flat one (2026-11-10) has no hours: the app's own day curve, as with the game's
        value = self.traffic.due(d.get("game.time"), self.settings.get("traffic_strength") or "normal",
                                 flat=shape == "stepped")
        if value is not None and probe_dashboard.send_command(f"TRAFFIC {value}"):
            self._log(f"Traffic: g_traffic {value}")
            self.feature_status("traffic", self.t("traffic_now", v=value))

    def _traffic_real_tick(self, d, shaped):
        """0.73.17: g_traffic = the real demand for the road kind, the day, the hour and the weather in the game, over
        the shape the game already has (our flat mod, an older stepped one, or the game's own; traffic.target).
        Smooth: <= 0.1 every 30 s - but a jump of the game clock sends the new value at once."""
        from .traffic import RealTraffic, target, weather_kind
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)) or gt <= 0:
            return
        if not hasattr(self, "_real_traffic"):
            self._real_traffic = RealTraffic()
        last, self._traffic_gt = getattr(self, "_traffic_gt", None), gt
        if last is not None and abs(gt - last) > 30:   # 2026-11-10: a sleep, a time skip, a save loaded: no ramp of
            self._real_traffic.reset()                 # 50-100 game minutes at the old hour's density
        lim = d.get("truck.navigation.speed.limit")
        kind = "urban" if isinstance(lim, (int, float)) and 0 < lim < 22.4 else "road"     # under 50 mph: a town
        fs = getattr(self, "_fusion_state", None)
        at = getattr(self, "_wx_at", None) or {}
        if fs is not None and hasattr(self, "_wx_source") and self._wx_source() == "live":   # Live weather addon
            wk = weather_kind(fs.kind if fs.wet else "", fs.cls, fs.fog)
        else:
            falling = at.get("falling") or ""
            wk = weather_kind(falling, at.get("level") or "", at.get("fog_level") or "")
        if self.settings.get("traffic_weather") is False:
            wk = "dry"
        want = target(gt, kind, wk, shaped)
        value = self._real_traffic.due(want)
        if value is None:
            return
        if not probe_dashboard.send_command(f"TRAFFIC {value}"):
            self._real_traffic.reset()                 # T02: not sent = not applied; try again next tick
            return
        self._log(f"Traffic: g_traffic {value} (target {want}, {kind}, {wk})")
        self.feature_status("traffic", self.t("traffic_now", v=value))

    def _fine_react(self, offence: str):
        """0.74.19 (the maintainer: "many fines and crashes, the driver said nothing"): the driver's own word on a game fine -
        react_ticket (ElevenLabs, recorded since 0.41 and silent since 0.74.17), a crash -> react_crash (silent until recorded). A moment later, so the game's own fine sound comes first."""
        if self.settings.get("driver_reactions") is False:
            return
        import time as _time
        if offence == "crash":
            self._crash_said = _time.monotonic()
            name = "react_crash"
        else:
            name = "react_ticket"
        if self.announcer._find(name) is None:  # noqa: SLF001 - not recorded yet: say so in the log, stay silent
            self._log(f"Driver: no recorded {name} yet")
            return
        self.root.after(2500, lambda: self.announcer.play([name]))

    def _crash_check(self, d):
        """0.74.19: a hit without a fine (a wall, a guard rail, an AI car the game did not fine): the cab / chassis /
        trailer wear jumps at once (normal wear creeps by thousandths per hour). The driver reacts (react_crash)."""
        import time as _time
        keys = ("truck.wear.cabin", "truck.wear.chassis", "trailer.wear.body", "trailer.wear.chassis")
        vals = [d.get(k) for k in keys]
        total = sum(v for v in vals if isinstance(v, (int, float)))
        last = getattr(self, "_wear_last", None)
        self._wear_last = total
        if last is None or d.get("game.paused") or total - last < 0.003:
            return
        now = _time.monotonic()
        if now - getattr(self, "_crash_said", -99.0) < 20:
            return
        self._crash_said = now
        self._log(f"Crash: wear +{(total - last) * 100:.1f} % at once")
        if self.settings.get("driver_reactions") is not False and self.announcer._find("react_crash") is not None:  # noqa: SLF001
            self.announcer.play(["react_crash"])

    def _inspection_tick(self, d, st):
        """Over your hours and checked: siren, the driver's reaction, the fine (rule inspection-hos)."""
        if not hasattr(self, "inspections"):
            from .inspection import Inspections
            self.inspections = Inspections()
            self._insp_fines = None          # the game's fine count at the start (None = not read yet)
            if int(self.settings.get("insp_v") or 0) < 1:      # 0.69.19 (the player): a fine only with police there -
                if self.settings.get("insp_roadside_per_hour") in (6, 6.0):   # random roadside checks off (old default)
                    self.settings.set("insp_roadside_per_hour", 0)
                self.settings.set("insp_v", 1)
        cfg = self.inspections.config
        cfg.enabled = bool(self.settings.get("inspections"))
        cfg.roadside_per_hour = float(self.settings.get("insp_roadside_per_hour") or 0)
        cfg.police_check = float(self.settings.get("insp_police_check") or 0)
        session = probe_dashboard.session
        offence = None
        if session is not None:
            with session._lock:  # noqa: SLF001
                n = session.event_counts.get("player.fined", 0)
                ev = dict(session.last_events.get("player.fined") or {})
            # 0.69.19: a NEW game fine only (the old "-1" start made 0 > -1 true every second: a police stop and a
            # pre-trip check each second - the fine in the first minute over, 1000 pre-trip notes; the player)
            if self._insp_fines is not None and n > self._insp_fines:
                offence = str(ev.get("fine.offence") or "generic")
                self._fine_react(offence)
            self._insp_fines = n
        self._crash_check(d)
        over = max(0.0, -float((st or {}).get("drive_left_signed", 0) or 0)) if (st or {}).get("known") else 0.0
        sp = d.get("truck.speed")
        if getattr(self, "_weigh_check", False):        # the game weighed you at a scale: they see your logbook
            self._weigh_check = False
            offence = offence or "weigh_station"
        from .inspection import NO_OFFICER
        if offence and offence not in NO_OFFICER:          # 0.57: somebody looks at the truck - a pre-trip today?
            self.scene_fine(offence, d)                    # 0.73.19: the officer talks
            if hasattr(self, "_duty_defect_check"):
                self._duty_defect_check(d)                 # a pre-trip today? (Hours & Logbook)
            if hasattr(self, "ptf_police"):
                self.ptf_police()                          # 0.70: open pre-trip defects may be written up
        hit = self.inspections.tick(d.get("game.time"), over, isinstance(sp, (int, float)) and abs(sp) > 1,
                                    bool(d.get("game.paused")), offence)
        if not hit:
            return
        from .inspection import fine_units
        from .tachograph import hm
        if offence == "weigh_station" and hit["kind"] == "police":
            hit["kind"] = "scale"
        self.scene_play("hos_violation", "result_ticket", follow=bool(offence))
        if hit["kind"] == "roadside":
            self.announcer.play(["act_police", "react_police"])
        else:
            self.announcer.play(["react_police"])
        self._toast(self.t("insp_caught", h=hm(hit["over"])), "road", "warn", self.t("ph_insp"), "bad")
        self._log(f"Inspection ({hit['kind']}): {hm(hit['over'])} over the hours-of-service limit.")
        if session is not None:
            session.run_trigger("inspection", {"hos.over_minutes": round(hit["over"]),
                                               "hos.fine_units": fine_units(hit["over"]), "inspection.kind": hit["kind"]},
                                {"over_minutes": round(hit["over"]), "kind": hit["kind"]})
        if hasattr(self, "load_pending"):
            self.load_pending()                            # the ledger (Real Economy)

    def test_inspection(self):
        self.announcer.play(["act_police", "react_police"], force=True)
        self._toast("TEST - " + self.t("insp_caught", h="0:45"))

    def test_traffic(self):
        if probe_dashboard.send_command("TRAFFIC 3"):
            self._log("Test: g_traffic 3 for 2 minutes")
            def back():
                if hasattr(self, "traffic"):
                    self._traffic_reset()                       # the schedule sends its value again
                elif not self.settings.get("traffic_enabled"):
                    probe_dashboard.send_command("TRAFFIC 1")
                if not self.settings.get("traffic_enabled"):
                    probe_dashboard.send_command("TRAFFIC 1")
            self.root.after(120000, back)

    def _overweight_tick(self, d):
        """At the start of a job: weigh it on paper (cargo + estimated truck and trailer) against 80,000 lb and the
        bridge formula for your axles. The = key at a truck stop: a scale by choice (fee, the real weight, never a
        ticket). A state scale (the game's weigh check) when really heavy: likely a ticket. Delivery of an openly heavy
        load: the receiver's bonus (CREDIT)."""
        from . import overweight as ow
        cfg = self.ow_cfg
        session = probe_dashboard.session
        if not cfg.enabled or session is None:
            return
        gt = d.get("game.time")
        if d.get("job.on") and isinstance(d.get("job.mass"), (int, float)) and d.get("job.mass") > 0:
            key = f"{d.get('job.cargo_id')}|{d.get('job.to')}|{d.get('job.income')}|{int(d.get('job.mass'))}"
            if self._ow_load is None or self._ow_load.key != key:
                axles = ow.combination_axles(d.get("axles.truck"), d.get("axles.trailer"), d.get("axles.truck_hook"),
                                             d.get("axles.trailer_hook"))
                self._ow_load = ow.assess(key, d["job.mass"], d.get("trailer.body_type"), axles,
                                          int(d.get("axles.trailers") or 1), cfg)
                self._ow_income = d.get("job.income")
                L = self._ow_load
                self._log(f"Load: {L.paper_lb:,} lb on paper, limit {L.limit_lb:,} lb ({L.axles} axles)"
                          + (" - OPENLY HEAVY" if L.openly_heavy else "") + (" [papers light]" if L.misweighed else ""))
                if L.openly_heavy:
                    self._toast(self.t("ow_heavy", w=f"{L.paper_lb:,}", l=f"{L.limit_lb:,}", a=L.axles), "job", "warn",
                                self.t("ow_title"), "bad")
                elif hasattr(self, "_phone_note"):                # the phone addon
                    self._phone_note("job", "scale", self.t("ow_title"),
                                     self.t("ow_paper", w=f"{L.paper_lb:,}", l=f"{L.limit_lb:,}"), "info", 6)
        with session._lock:  # noqa: SLF001
            counts = dict(session.event_counts)
            act = str((session.last_events.get("spf.game_action") or {}).get("action") or "")
        prev, self._ow_counts = getattr(self, "_ow_counts", None), counts
        if prev is None:
            return
        new = {k for k, v in counts.items() if v > prev.get(k, 0)}
        L = self._ow_load
        if "spf.weigh" in new:                                  # the = key: weigh by choice
            pos = d.get("truck.world.placement") or [None, None, None]

            def nearest(x, z):
                loy = getattr(self, "loyalty", None)              # the stations' list is Real Economy's
                s = loy.station_near(x, z, 3000) if loy is not None else None
                return (s, math.hypot(s["x"] - x, s["y"] - z)) if s else None
            why, dist = ow.scale_check(d.get("truck.speed"), pos, nearest, cfg.scale_radius_m)
            self._log(f"Scale key: {why}" + (f", nearest truck stop {dist:.0f} m (limit {cfg.scale_radius_m} m)"
                                              if dist is not None else "") + f", speed {d.get('truck.speed')}")
            if why != "ok":
                self._toast(self.t("ow_no_scale_" + why, d=f"{dist:.0f}" if dist is not None else "?"),
                            "job", "scale", self.t("ow_title"), "info")
            elif L is None:
                self._toast(self.t("ow_no_load"), "job", "scale", self.t("ow_title"), "info")
            else:
                self._ow_expense("misc", cfg.scale_fee_cents, "Truck stop scale (CAT)", gt)
                L.weighed = True
                txt = self.t("ow_scale_over" if L.really_heavy else "ow_scale_ok", w=f"{L.real_lb:,}", l=f"{L.limit_lb:,}",
                             o=f"{L.over_lb:,}")
                self._toast(txt, "job", "scale", self.t("ow_title"), "bad" if L.really_heavy else "good")
                self._log(f"Scale by choice: {L.real_lb:,} lb (papers {L.paper_lb:,}), limit {L.limit_lb:,}")
        if "spf.game_action" in new and act.lower().startswith("weigh check") and L is not None:
            import random as _r
            cents = ow.ticket_at_state_scale(L, cfg, _r.random())
            if cents:
                self._ow_expense("fines", cents, f"Overweight ticket ({L.over_lb:,} lb over)", gt)
                self._toast(self.t("ow_ticket", o=f"{L.over_lb:,}", a=dollars(cents)), "money", "warn",
                            self.t("ow_title"), "bad")
                self._log(f"Overweight ticket at the state scale: {L.over_lb:,} lb over, {dollars(cents)}")
            elif L.really_heavy:
                self._log("State scale: heavy, but waved through this time")
        if "job.delivered" in new and L is not None:
            cents = ow.bonus_cents(L, float(self._ow_income or 0), cfg)
            if cents >= 100:
                self._ow_credits.append({"id": f"owbonus:{abs(hash(L.key)) % 10**9}:{int(gt or 0)}",
                                         "dollars": cents // 100, "tries": 0})
                self._log(f"Receiver's bonus for a heavy load: {dollars(cents)} (queued)")
            self._ow_load = None
        if "job.cancelled" in new:
            self._ow_load = None

    # --  S10: the longer traffic lights mod is this addon's (its Lights card) -------------------------------
    def _act_law_1048(self, fid, action, arg):
        if not (action == "lights_apply"):
            return False
        s = self.settings

        def job():
            from . import updater
            if updater.ats_running():
                raise RuntimeError(self.t("web_ats_running"))
            from . import lights_mod as lm
            return lm.apply(float(s.get("lights_factor") or lm.DEFAULT_FACTOR) if s.get("lights_mod") else 1.0)

        def done(res, exc):
            if exc:
                self.feature_status(fid, self.t("phys_fail", e=exc))
                return
            out, rep = res
            if out is None:
                text = self.t("web_removed")
            else:
                if rep.get("signature"):
                    s.set("lights_game_sig", rep["signature"])
                text = self.t("lights_done", p=out, f=f"{rep['factor']:g}", n=rep["stretched"], k=sum(rep["left"].values()),
                              c=len(rep["files"]))
            self.feature_status(fid, text)
            self._log(f"Settings: lights -> {out or 'removed'}")
        self.feature_status(fid, self.t("econ_working"))
        self._run(job, done)
        return True

    def _lights_check(self):
        """0.73.66: the longer traffic lights are copies of the game's profiles - after a game update (or a new DLC /
        map mod) they are rebuilt from the new files, ATS closed (switch lights_auto)."""
        from . import game_files as em                                  # not economy_mod: Base has no Real Economy
        from . import lights_mod as lm
        s = self.settings
        if not s.get("lights_mod") or s.get("lights_auto") is False or not lm._part(em.MODS).is_file():
            return

        def work():
            from . import updater
            if updater.ats_running():
                return "running"
            if em.game_signature() == s.get("lights_game_sig"):
                return None
            return lm.apply(float(s.get("lights_factor") or lm.DEFAULT_FACTOR))[1]

        def done(rep, exc):
            if rep == "running":
                self.root.after(300000, self._lights_check)
            elif exc:
                self._log(f"Traffic lights mod not rebuilt ({exc})")
            elif rep:
                s.set("lights_game_sig", rep.get("signature"))
                self._log(f"Traffic lights mod rebuilt for the new game files ({rep.get('stretched', 0)} profiles)")
        self._run(work, done)

    # -- 0.49: heavy loads ----------------------------------------------------------
    def _ow_expense(self, category, cents, reason, game_time, tx_id=None):
        """An expense the app adds itself (scale fee, ticket): pending, then charged like the others. tx_id = a stable
        id (the same charge asked again is kept once: the store skips a known id)."""
        session = probe_dashboard.session
        if session is None or cents <= 0:
            return False
        if getattr(session, "store", None) is None:           #  S05: the ledger is Real Economy's
            self._log(f"Not charged (no expense ledger - Real Economy): {reason} ${cents / 100:,.2f}")
            return False
        from .expense_engine import ExpenseCategory, ExpenseTransaction
        import time as _time
        # 0.74.23.26 (an audit): two in the same millisecond had one id - the second was dropped
        self._ow_seq = getattr(self, "_ow_seq", 0) + 1
        tx = ExpenseTransaction(tx_id or f"ow:{int(_time.time() * 1000)}:{self._ow_seq}:{category}",
                                ExpenseCategory(category), int(cents), int(game_time or 0), reason)
        session.store.add(tx, {"source": "overweight"})
        return True

    def _ow_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .overweight import OverweightConfig                      # 0.49: heavy loads, scales, the receiver's bonus
        self.ow_cfg = OverweightConfig.from_dict(self.settings.get("overweight_cfg"))
        self._ow_load, self._ow_credits = None, []


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings store ("ow." overweight and the scales)
def _ow_fresh():
    from .overweight import OverweightConfig
    return OverweightConfig()


settings_store.obj_store("ow", lambda a: a.ow_cfg, _ow_fresh, lambda a, obj: a.settings.set("overweight_cfg", asdict(obj)))


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N
    from . import lights_mod as lm
    return [
        (51, # 0.73.22: a knock on the window (knock.py) - sleeping / standing where you should not
        Feature("knock", "hours", "knock_title", "knock_hint", on="s.knock_on",
                fields=(N("s.knock_road", "knock_n_road", 0, 100, 5, "%"), N("s.knock_off_road", "knock_n_off", 0, 100, 5, "%"),
                        N("s.knock_company", "knock_n_company", 0, 100, 5, "%"), N("s.knock_closed", "knock_n_closed", 0, 100, 5, "%"),
                        N("s.knock_rest_over", "knock_n_rest_over", 0, 100, 5, "%"),
                        N("s.knock_ticket", "knock_n_ticket", 0, 100, 5, "%"), B("s.knock_fines", "knock_c_fines"),
                        N("s.knock_fine_min", "knock_n_fine_min", 0, 1000, 10, "$"), N("s.knock_fine_max", "knock_n_fine_max", 0, 1000, 10, "$"),
                        N("s.knock_stand_min", "knock_n_stand_min", 5, 240, 5, "min"), N("s.knock_stand_max", "knock_n_stand_max", 5, 240, 5, "min")),
                tags=("knock", "sleep", "parking", "ticket", "police", "guard"))),
        (62, Feature("overweight", "money", "ow_card", "ow_hint", on="ow.enabled",
                fields=(B("ow.misweigh", "ow_misweigh"), N("ow.misweigh_chance", "ow_misweigh_chance", 0, 100),
                        N("ow.ticket_chance", "ow_ticket_chance", 0, 100), N("ow.scale_radius_m", "ow_scale_radius_m", 100, 1500, unit="m")),
                apply="overweight")),
        (63, Feature("traffic", "roads", "traffic_card", "traffic_hint", on="s.traffic_enabled",
                fields=(B("s.traffic_real", "traffic_c_real"), B("s.traffic_weather", "traffic_c_weather"),
                        C("s.traffic_strength", "traffic_strength", ("mild", "normal", "strong"), "ts_")),
                actions=(("test_traffic", "test_traffic"),), apply="traffic", status=True)),
        (65, Feature("inspections", "roads", "insp_card", "insp_hint_hos", on="s.inspections",
                fields=(N("s.insp_roadside_per_hour", "nf_insp_roadside", 0, 100), N("s.insp_police_check", "nf_insp_police", 0, 100)),
                actions=(("test_insp", "test_insp"),))),
        (67, Feature("lights", "roads", "lights_title", "lights_hint", on="s.lights_mod",
                fields=(N("s.lights_factor", "lights_factor", lm.FACTOR_LIMITS[0], lm.FACTOR_LIMITS[1], 0.05, "x"),
                        B("s.lights_auto", "lights_c_auto")),
                actions=(("lights_apply", "seat_apply"),), mod=True, status=True)),
    ]
