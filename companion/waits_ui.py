"""0.73.18: waiting at the shipper and the receiver, for real (companion/waits.py).

When a load starts with the truck standing (the trailer coupled at the shipper) or a load is delivered, the app draws
the visit from the facility type (grocery DC, port, plant...): first the gate (closed until it opens), then loading /
unloading. A pickup never makes the load late: the wait fits in the time left minus the GPS time, the breaks the
hours rules will need and 30 minutes. The game clock then moves on in 50-minute steps (under the 60-minute jump the
tachograph and the duty log read as a sleep), with the status On duty - in real life the dock is on-duty time.
Detention: after 2 free hours at the dock it is logged with its pay ( $28 / $50 an hour); the money itself is
not added to the game (no CREDIT write for it without the maintainer's OK).
Only standing, single player (the probe refuses SKIP otherwise); everything switchable.
"""
from __future__ import annotations

import time

from . import probe_dashboard

STEP_MIN = 50            # under tachograph.SLEEP_JUMP (60): the dock counts as on duty, not as a sleep
STEP_GAP_S = 1.5         # real seconds between two clock steps (the telemetry catches up)


def _hm(minutes: int) -> str:
    h, m = divmod(max(0, int(minutes)), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


class WaitsMixin:
    """Needs: self.settings, self.duty, self.t, self._log, self._toast, self._phone_note."""

    def _waits_tick(self, d: dict):
        s = self.settings
        if not s.get("waits_on"):
            self._wait_plan = None
            return
        on = d.get("job.on")
        if not isinstance(on, bool):
            return
        self._waits_job_on = on
        gt = d.get("game.time")
        # 0.80.0 (the maintainer 2026-11-07: "activate it by the LOAD or UNLOAD trigger - that's it"; a save loaded with a job
        # started an 8 h "loading" on the highway): LOAD = the same job's cargo turning loaded in this session (the
        # cargo market at the shipper; the core's job "loaded"); a job taken or a save loaded already loaded = no wait
        loaded = d.get("job.loaded")
        jid = f"{d.get('job.cargo_id')}|{d.get('job.from')}|{d.get('job.to')}|{d.get('job.income')}" if on else None
        prev = getattr(self, "_waits_loaded", None)
        self._waits_loaded = (jid, loaded) if on and isinstance(loaded, bool) else None
        if on and loaded is True and prev == (jid, False) and s.get("waits_pickup") is not False \
                and isinstance(gt, (int, float)):
            self._wait_start(d, pickup=True)
        session = probe_dashboard.session
        if session is not None:
            with session._lock:  # noqa: SLF001
                n = session.event_counts.get("job.delivered", 0)
            seen = getattr(self, "_waits_delivered", None)
            self._waits_delivered = n
            if seen is not None and n > seen and s.get("waits_delivery") is not False:
                self._wait_start(d, pickup=False)
        self._wait_step(d)

    def _wait_start(self, d: dict, pickup: bool):
        from . import waits
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)):
            return
        names = (d.get("job.cargo_id"), d.get("job.cargo"))   # 0.79.1: job.from / job.to are CITIES (Portland)
        fac = waits.facility_of(*names)
        key = f"{d.get('job.from')}|{d.get('job.to')}|{d.get('job.cargo_id')}|{'p' if pickup else 'd'}|{int(gt // 1440)}"
        gps = d.get("truck.navigation.time")
        gps_min = gps / 60 if isinstance(gps, (int, float)) and gps > 0 else None
        left = d.get("job.left")
        breaks = 0.0
        if gps_min:                                           # what the hours rules will ask on the way (FMCSA)
            if gps_min > 8 * 60:
                breaks += 30
            breaks += 600 * int(gps_min // (11 * 60))
        v = waits.visit(fac, key, gt, self.settings.get("waits_preset") or "real", pickup,
                        left if isinstance(left, (int, float)) else None, gps_min, breaks)
        total = int(round(v.total_h * 60))
        if total < 5:
            return
        self._wait_plan = {"left": total, "next": 0.0, "pickup": pickup, "fac": fac, "visit": v, "done": 0,
                           "key": key, "text": ""}
        if hasattr(self, "scene_play") and fac != "drop_hook":
            self.scene_play("gate_checkin")                # 0.73.19: the guard at the gate
            self._wait_plan["next"] = time.monotonic() + 22.0   # let the check-in be said before the clock runs
        what = self.t("wait_load" if pickup else "wait_unload")
        dur = _hm(total)
        # 0.79.2 (the maintainer: "explain what happened, the way you did"): why, until when, how long each part, in all
        gate_min = int(round(v.wait_open_h * 60))
        if gate_min > 0:
            opens = int(gt + gate_min) % 1440
            text = self.t("wait_why_gate", w=what, f=self.t("fac_" + fac), o=f"{opens // 60:02d}:{opens % 60:02d}",
                          g=_hm(gate_min), x=what.lower(), l=_hm(int(round(v.dwell_h * 60))), d=dur)
        else:
            text = self.t("wait_why", w=what, f=self.t("fac_" + fac), d=dur)
        if v.capped:
            text += f" {self.t('wait_capped')}"
        self._wait_plan["text"] = text                  # 0.80.0: the waiting screen says it too
        self._log(f"Dock: {what} at a {fac} - {dur} (gate {v.wait_open_h:.2f} h, dwell {v.dwell_h:.2f} h"
                  f"{', capped by the deadline' if v.capped else ''})")
        if hasattr(self, "_phone_note"):
            self._phone_note("job", "clock", self.t("wait_title"), text, "info", 20)   # 0.79.2: 20 s to read it
        if hasattr(self, "_toast"):
            self._toast(text, "road", "clock", self.t("wait_title"), "warn")
        if self.duty.manual not in ("on",):
            self.duty.set("on")

    def waits_no_loads(self):
        """0.73.22: "No loads - wait for one": no job, standing, parking brake. Today's market decides (one
        draw per game day: Mon-Thu 5 %, Fri 10 %, weekend 25 % of days have nothing worth taking - then 12-24 h);
        on a normal day dispatch finds something in 0.5-3 h. Off duty (the tachograph counts it as rest)."""
        from . import waits
        d = probe_dashboard.telemetry()
        sp, gt = d.get("truck.speed"), d.get("game.time")
        why = None
        if d.get("job.on"):
            why = "noload_job"
        elif not isinstance(sp, (int, float)) or abs(sp) > 0.3 or d.get("truck.brake.parking") is not True:
            why = "sleep_brake"
        elif not isinstance(gt, (int, float)):
            why = "duty_no_game"
        if why:
            self._toast(self.t(why), "road", "warn", self.t("noload_title"), "warn")
            return
        import random as _random
        day = int(gt // 1440)
        h = waits.no_load_today(day, str(self.settings.get("profile_id") or "trucker"),
                                self.settings.get("waits_preset") or "real")
        if h <= 0:
            h = _random.uniform(0.5, 3.0)                     # loads exist today: dispatch calls back
        cap = float(self.settings.get("waits_noload_max") or 24)
        minutes = int(round(min(h, cap) * 60))
        self.duty.set("off")
        self._log(f"No loads: waiting {minutes} min for dispatch ({'a dead day' if h > 3 else 'loads today'})")
        self._toast(self.t("noload_go", m=f"{minutes // 60} h {minutes % 60:02d} min"), "road", "clock",
                    self.t("noload_title"), "info")

        if hasattr(probe_dashboard, "skip_screen"):                       # 0.80.0: the waiting screen
            probe_dashboard.skip_screen("wait", self.t("noload_title"),
                                        self.t("noload_go", m=f"{minutes // 60} h {minutes % 60:02d} min"), minutes)

        def step(left):
            if left <= 0:
                if hasattr(self, "needs"):
                    self.needs.last_time = None
                self._toast(self.t("noload_done"), "road", "truck", self.t("noload_title"), "good")
                if hasattr(probe_dashboard, "skip_screen_off_later"):
                    probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 7000)
                return
            n = min(240, left)
            probe_dashboard.send_command(f"SKIPMORE {1 if left - n > 0 else 0}")
            if probe_dashboard.send_command(f"SKIP {n}"):
                self.root.after(1500, lambda: step(left - n))
        step(minutes)

    def _wait_step(self, d: dict):
        plan = getattr(self, "_wait_plan", None)
        if not plan:
            return
        now = time.monotonic()
        if now < plan["next"]:
            return
        sp = d.get("truck.speed")
        if d.get("game.paused") or not isinstance(sp, (int, float)) or abs(sp) > 0.5:
            if isinstance(sp, (int, float)) and abs(sp) > 2.0:          # he drove off: the wait is over
                self._log(f"Dock: the wait ended early ({plan['done']} min waited)")
                self._wait_plan = None
            return
        n = min(STEP_MIN, plan["left"])
        if plan["done"] == 0 and hasattr(probe_dashboard, "skip_screen"):   # 0.80.0: the waiting screen
            probe_dashboard.skip_screen("load" if plan["pickup"] else "unload", self.t("wait_title"), plan.get("text"),
                                        plan["left"])
        probe_dashboard.send_command(f"SKIPMORE {1 if plan['left'] - n > 0 else 0}")
        if not probe_dashboard.send_command(f"SKIP {n}"):
            self._log("Dock: the clock cannot move (no Trucker Life Core / multiplayer) - the wait is skipped")
            self._wait_plan = None
            return
        plan["left"] -= n
        plan["done"] += n
        plan["next"] = now + STEP_GAP_S
        if hasattr(self, "needs"):
            self.needs.last_time = None                   # the needs do not jump with the clock
        if plan["left"] <= 0:
            v = plan["visit"]
            if v.detention_h > 0:
                from .waits import detention_pay
                pay = detention_pay(v, "owner" if self.settings.get("waits_owner") is not False else "company",
                                    self.settings.get("waits_rate"))
                self._log(f"Dock: detention {v.detention_h:.1f} h past the 2 free hours - ${pay:,.0f} by contract")
                dollars = int(round(pay))
                # 0.73.22: paid into the game's bank (CREDIT, single player, the bank confirmed) when switched on
                import random as _random
                paid = _random.random() * 100 < float(self.settings.get("waits_pay_pct") or 0)   # not every claim pays
                if not paid:
                    self._log("Dock: the detention claim was not paid this time")
                if self.settings.get("waits_pay") is not False and paid and dollars > 0 and hasattr(self, "_ow_credits"):
                    self._ow_credits.append({"id": f"detention:{abs(hash(plan.get('key', ''))) % 10**9}:{plan['done']}",
                                             "dollars": dollars, "tries": 0, "sent": False,
                                             "label": self.t("wait_detention"),
                                             "why": self.t("wait_detention_why", a=f"{dollars:,}",       # 0.79.2
                                                           h=_hm(int(round(v.detention_h * 60))),
                                                           r=f"{pay / v.detention_h:,.0f}")})
                if hasattr(self, "_phone_note"):
                    self._phone_note("money", "clock", self.t("wait_detention"),
                                     self.t("wait_detention_t", h=f"{v.detention_h:.1f}", p=f"{pay:,.0f}"), "info", 8)
            if hasattr(probe_dashboard, "skip_screen_off_later"):
                probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 7000)    # 0.80.0: once the picture is back
            if hasattr(self, "scene_play") and plan["fac"] != "drop_hook":
                self.scene_play("gate_checkout")
            self._toast(self.t("wait_done_long", w=self.t("wait_load" if plan["pickup"] else "wait_unload"),
                               d=_hm(plan["done"])), "road", "clock", self.t("wait_title"), "info")   # 0.79.2
            self._wait_plan = None
