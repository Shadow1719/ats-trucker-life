"""0.73.22: a knock on the window (companion/knock.py,  cast) - wired to the game.

When:
* the sleep key: a while into the sleep somebody may come, by where the truck stands;
* a long stop without the sleep key: standing (parking brake, not moving) longer than a limit drawn per stop from the
  settings' range (when a patrol passes is random in real life), once per stop.
Where (where_parked -> sleep_place.classify): on the lot of a known truck stop / rest area / parking / motel = legal,
nobody comes (a rest area past its stay limit: maybe a trooper / DOT); the job's company lot (arrived, the GPS a few
hundred metres from the end) = a guard now and then, more when its gate is closed; a ramp / shoulder (a road centre
line close, even right next to a lot) = police / trooper / deputy, often, a ticket possible; anywhere else off the
road = less often.
A ticket goes into the bank like every other fine (its own switch and amounts); "move on" / a ticket / a closed lot
ends the sleep - you have to move. The lines play like the scenes (the phone, the voice from the window when Vocalis
has recorded it).
"""
from __future__ import annotations

from . import probe_dashboard



MOVE_REASONS = ("move_on", "no_parking_road", "no_parking_lot", "blocking", "closed_dock")


class KnockMixin:
    """Needs: self.settings, self.parking, self.surfaces (optional), self.t, self._log, self._toast, scenes_ui."""

    def _knocker(self):
        from .knock import KnockConfig, Knocker
        s = self.settings
        cfg = KnockConfig(
            enabled=bool(s.get("knock_on")),
            chance_road=int(s.get("knock_road") or 0), chance_off_road=int(s.get("knock_off_road") or 0),
            chance_company=int(s.get("knock_company") or 0), chance_closed_dock=int(s.get("knock_closed") or 0),
            chance_rest_over=int(s.get("knock_rest_over") or 0),
            ticket_chance=int(s.get("knock_ticket") or 0), fine_min=int(s.get("knock_fine_min") or 100),
            fine_max=int(s.get("knock_fine_max") or 300), stand_min=int(s.get("knock_stand_min") or 20),
            stand_max=int(s.get("knock_stand_max") or 45))
        if not hasattr(self, "_knock"):
            self._knock = Knocker(cfg)
        self._knock.config = cfg
        return self._knock

    def where_parked(self, d: dict) -> dict:
        """0.74.17 (sleep_place.py): {place, spot, spot_m, road_m} - the lot the truck really stands on, or the ramp /
        shoulder / pull-out it took (a full lot in the game sends the player there; the app never guesses fullness)."""
        from .sleep_place import LEGAL, classify
        pos = d.get("truck.world.placement")                  # [x, y, z] (spf_adapter)
        x, z = (pos[0], pos[2]) if isinstance(pos, (list, tuple)) and len(pos) >= 3 else (None, None)
        ok = isinstance(x, (int, float)) and isinstance(z, (int, float))
        spot, spot_m = None, None
        park = getattr(self, "parking", None)
        if park is not None and ok and park.spots:
            spot, spot_m = park.nearest(x, z, set(LEGAL))
        nav = d.get("truck.navigation.distance")
        at_company = bool(d.get("job.on")) and isinstance(nav, (int, float)) and 0 <= nav < 400
        closed = False
        if at_company:
            from . import waits
            gt = d.get("game.time")
            fac = waits.facility_of(d.get("job.cargo_id"), d.get("job.cargo"))   # 0.79.1: job.to is a city
            closed = isinstance(gt, (int, float)) and waits.minutes_until_open(fac, gt) > 0
        road_m = None
        surf = getattr(self, "surfaces", None)
        if surf is not None and ok:
            if hasattr(surf, "road_m"):
                road_m = surf.road_m(x, z)
            elif surf.at(x, z) is not None:
                road_m = 0.0
        place = classify(spot.get("type") if spot else None, spot_m, road_m, at_company, closed)
        return {"place": place, "spot": spot, "spot_m": spot_m, "road_m": road_m}

    def _knock_place(self, d: dict) -> str:
        from .sleep_place import LEGAL
        p = self.where_parked(d)["place"]
        return "legal" if p in LEGAL else p

    def knock_now(self, d: dict, sleeping: bool, force: bool = False, place: str | None = None) -> bool:
        """Maybe somebody comes now. True when the sleep must end. ``place`` (0.74.17): "rest_area" when the sleep ran
        past a rest area's stay limit. 0.74.25.56 (the maintainer 2026-11-01): he knocks first (knock_visit.py) - by how you
        are: at the wheel one knock or two and he talks; standing / eating, more knocks; asleep, insistent knocks and
        the sleep stops. He talks only when you are (or come) to the seat; otherwise a ticket, a warning or nothing."""
        import random
        import time
        from .knock_visit import Visit
        from .radar_weather import game_night
        k = self._knocker()
        if not k.config.enabled or getattr(self, "_kvisit", None):
            return False
        if not force and self.severe_weather_now():
            # 2026-11-03 (the maintainer got a parking ticket while waiting out a tornado): during a tornado / severe
            # thunderstorm warning - or our storm sky on screen - pulling over to wait it out is what drivers are told
            # to do, so nobody comes to the window for the parking
            self._log(f"Knock: nobody came - severe weather, waiting it out ({place or self._knock_place(d)})")
            return False
        if not force and self.settings.get("scenes_limit") is not False and hasattr(self, "scene_free")                 and not self.scene_free("knock"):
            return False                                      # 0.73.30: somebody is talking already
        place = place or self._knock_place(d)
        night = bool(game_night(d.get("game.time")))
        if not force and k.maybe(place, night=night) is None:
            self._log(f"Knock: nobody came ({place}{', asleep' if sleeping else ''})")
            return False
        where = "sleep" if sleeping else self._driver_where()
        role = k.role(place if place != "legal" else "off_road")
        standing = bool(getattr(self, "_cab_standing", False) or getattr(self, "_mc_standing", False))
        self._kvisit = {"visit": Visit(where, time.monotonic(), random.Random()), "place": place, "night": night,
                        "role": role, "woken": sleeping, "woken_standing": standing, "answer": False, "prompt_at": 0.0}
        self._log(f"Knock ({place}): a {role} at the window - you are {where}")
        if where != "seat" and not getattr(self, "_walking", False):
            self._knock_show_answer(role)
        if sleeping:
            probe_dashboard.send_command("SKIPMORE 0")         # the sleep stops: the screen comes back at once
            probe_dashboard.send_command("SLEEPFX 0")
            probe_dashboard.send_command("FADE in")
        return sleeping

    def severe_weather_now(self) -> bool:
        """A tornado / severe thunderstorm warning is held (sky_alert), or a storm sky is forced on screen."""
        import time
        now = time.monotonic()
        return now < max(getattr(self, "_tornado_until", 0) or 0, getattr(self, "_tstorm_until", 0) or 0) \
            or getattr(self, "_dbg_sky", None) is not None

    def _driver_where(self) -> str:
        """At the wheel ("seat"), up in the cab / out ("cab"), or asleep ("sleep")."""
        if getattr(self, "_sleeping", False):
            return "sleep"
        if getattr(self, "_cab_standing", False) or getattr(self, "_mc_standing", False) or getattr(self, "_walking", False):
            return "cab"
        return "seat"

    def _knock_visit_tick(self, d: dict):
        """Every poll while somebody is at the window: his knocks, then the talk (you at the wheel) or what he leaves."""
        import random
        import time
        kv = getattr(self, "_kvisit", None)
        if not kv:
            return
        where = self._driver_where()
        if kv["visit"].where != "seat":
            # 0.74.25.56 (the maintainer): you answer him or you do not. Standing (or woken in the bunk): the seat point says
            # "Answer the window" instead of Sit - it sits you down and he talks. Woken asleep in the seat: [F] Answer.
            where = "seat" if kv["answer"] else "cab"
            now = time.monotonic()
            if self.knock_answer_open() and now - kv["prompt_at"] > 20:
                kv["prompt_at"] = now
                probe_dashboard.send_command(f"PROMPT F\t{self.t('knock_answer')}\t20")
        seq = self._knock_dialog_seq()
        if not kv.get("answer") and seq is not None and seq != kv.get("dlg_seen"):
            kv["dlg_seen"] = seq                                # the dialogue's Answer button
            self.knock_answer_press()
            where = "seat"
        for ev in kv["visit"].tick(time.monotonic(), where):
            if ev[0] == "knock" and hasattr(self, "cab_sound"):
                self.cab_sound(ev[1], -1.05, 0.10, 0.15)       # the driver's window, left of the head
            elif ev[0] == "talk":
                self._kvisit = None
                probe_dashboard.send_command("PROMPT clear")
                self._knock_talk(d, kv, answered=ev[1])
            elif ev[0] == "gave_up":
                self._kvisit = None
                probe_dashboard.send_command("PROMPT clear")
                probe_dashboard.send_command("DIALOG hide")
                self._log(f"Knock: the {kv['role']} gave up and walked on")
                self._toast(self.t("knock_gave_up"), "road", "info", self.t("knock_title"), "info")
            elif ev[0] == "left":
                self._kvisit = None
                probe_dashboard.send_command("PROMPT clear")
                probe_dashboard.send_command("DIALOG hide")
                self._knock_left(d, kv, random.Random())

    def _knock_show_answer(self, role: str):
        """2026-11-09 (the maintainer: a knock on the couch - "nu am avut dialog, optiuni de raspuns, nimic", then a ticket): the
        knock shows on screen wherever you are in the cab, with an Answer button (and [F]) that takes you to the seat."""
        line = self.t("knock_who", r=role.replace("_", " "))
        probe_dashboard.send_command(f"DIALOG show	-	{self.t('knock_title')}	{line}	25.0	{self.t('knock_answer')}	L")
        kv = getattr(self, "_kvisit", None)
        if kv is not None:
            kv["dlg_seen"] = self._knock_dialog_seq()

    def _knock_dialog_seq(self):
        return probe_dashboard.core_event("spf.dialog").get("seq")

    def knock_answer_open(self) -> bool:
        """[F] Answer the window anywhere in the cab (2026-11-09; before: only woken asleep in the seat)."""
        kv = getattr(self, "_kvisit", None)
        return bool(kv and not kv.get("answer") and kv["visit"].where != "seat" and not getattr(self, "_walking", False))

    def knock_seat_answers(self) -> bool:
        """Standing in the cab while he knocks: the seat point is "Answer the window" (by the seat only)."""
        kv = getattr(self, "_kvisit", None)
        return bool(kv and kv["visit"].where != "seat" and not kv.get("answer") and self._standing())

    def _standing(self) -> bool:
        return bool(getattr(self, "_cab_standing", False) or getattr(self, "_mc_standing", False))

    def knock_answer_press(self):
        kv = getattr(self, "_kvisit", None)
        if kv:
            kv["answer"] = True
            probe_dashboard.send_command("PROMPT clear")
            probe_dashboard.send_command("DIALOG hide")
            self._log("Knock: [F] answered the window")
            self._knock_to_seat()

    def _knock_to_seat(self):
        """Answering from the couch / the bunk / standing: back to the seat first (he talks to the driver's window)."""
        if getattr(self, "_cab_pose", None):
            self._cab_pose = None
            probe_dashboard.send_command("CABPOSE back 1.40")
        if getattr(self, "_cab_standing", False):
            probe_dashboard.send_command("CAB sit")
        if getattr(self, "_mc_standing", False) and hasattr(self, "_mc_press"):
            self._mc_standing = False
            self._mc_press(0.06, "Sit down (answer the window)")

    def _knock_talk(self, d: dict, kv: dict, answered: bool):
        """You are at the wheel: he talks. Answering him (you came to the seat after his knocks) halves a ticket's odds."""
        k = self._knocker()
        place = kv["place"]
        sc = k.scene(place if place != "legal" else "off_road", night=kv["night"], role=kv["role"],
                     ticket_mult=0.5 if answered else 1.0)
        lines = [(ln["id"], ln["text"]) for ln in sc.lines]
        if hasattr(self, "scene_say_lines"):
            self.scene_say_lines(sc.name, sc.role, lines)
        self._log(f"Knock ({place}): {sc.name} ({sc.role}){' - you answered' if answered else ''}"
                  f"{f' - ticket ${sc.fine_dollars}' if sc.fine_dollars else ''}")
        if sc.fine_dollars:
            self._knock_ticket(d, place, sc.fine_dollars)

    def _knock_left(self, d: dict, kv: dict, rng):
        """Nobody came to the seat: no talk - a ticket on the windshield, a warning note, or he leaves you alone."""
        from .knock import POLICE
        from .knock_visit import outcome
        k = self._knocker()
        what = outcome(rng, kv["role"] in POLICE, kv["place"], k.config.ticket_chance)
        self._log(f"Knock: nobody answered the {kv['role']} - {what}")
        if what == "ticket":
            lo, hi = sorted((k.config.fine_min, k.config.fine_max))
            self._knock_ticket(d, kv["place"], rng.randint(lo, hi), left=True)
        elif what == "warning":
            self._toast(self.t("knock_warning"), "road", "warn", self.t("knock_title"), "warn")
        else:
            self._toast(self.t("knock_left_alone"), "road", "info", self.t("knock_title"), "info")

    def _knock_ticket(self, d: dict, place: str, dollars: int, left: bool = False):
        if self.settings.get("knock_fines") is False or not hasattr(self, "_ow_expense"):
            return
        self._ow_expense("fines", dollars * 100, f"Parking ticket ({place.replace('_', ' ')})", d.get("game.time"))
        self._toast(self.t("knock_ticket_left" if left else "knock_ticket", f=dollars), "road", "warn",
                    self.t("knock_title"), "bad")
        if self.settings.get("driver_reactions") is not False and hasattr(self, "announcer"):
            self.announcer.play(["react_ticket"])        # 0.74.19: the driver's word on the ticket

    def _knock_tick(self, d: dict):
        """A long stop without the sleep key: once per stop, after the drawn limit."""
        self._knock_visit_tick(d)                             # 0.74.25.56: somebody at the window now
        if not self.settings.get("knock_on") or getattr(self, "_sleeping", False):
            return
        sp, gt = d.get("truck.speed"), d.get("game.time")
        standing = isinstance(sp, (int, float)) and abs(sp) < 0.3 and d.get("truck.brake.parking") is True \
            and not d.get("game.paused")
        if not standing or not isinstance(gt, (int, float)):
            if isinstance(sp, (int, float)) and abs(sp) > 2:
                self._knock_stop = None                         # rolling again: a new stop next time
                self._stop_excused = False
            return
        st = getattr(self, "_knock_stop", None)
        if st is None:
            self._knock_stop = st = {"since": gt, "limit": self._knocker().stand_limit(), "done": False}
        if st["done"] or getattr(self, "_wait_plan", None):        # at the dock the wait is the visit
            return
        # 2026-11-09 (the maintainer: "am facut pana, am oprit sa o repar si mi-am luat amenda ca n-am voie sa opresc acolo (not
        # fair)" - the tyre change's 30 min passed the stop's limit, the police knocked): a flat on the truck, or a tyre
        # changed in this stop, is a reason to stand there - nobody knocks for parking in this stop
        flat = self.flat_state() if hasattr(self, "flat_state") else None
        if flat is not None or getattr(self, "_stop_excused", False):
            st["done"] = True
            self._log("Knock: none this stop - you stopped for a flat tyre")
            return
        if gt - st["since"] >= st["limit"]:
            st["done"] = True
            self.knock_now(d, sleeping=False)
