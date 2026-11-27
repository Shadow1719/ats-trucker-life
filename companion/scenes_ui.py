"""0.73.19: the police / DOT / gate scenes played in the game (scenes.Director,  lines).

Hooks (what really happened decides the scene, never a dice roll):
* a game fine for speeding -> speeding stop (your speed and the limit, mph / km/h) with a ticket; another fine with an
  officer -> roadside inspection with a ticket; open pre-trip defects written up -> the same officer goes on with
  the defect (warning or ticket by what the app charged)
* the game weighed you -> scale inspection (all legal); over your hours there -> the HOS stop
* the dock (waits_ui): the gate check-in before the wait, the check-out after it
* a pre-trip done -> now and then somebody passing says a good word (rare: a setting)
Playback: one line every 4-7 s on the phone ("Name: line"); when its recording exists (<data>/knock_audio/<line id>
.wav, voiced on the NAS by Vocalis) it plays through the game's sound from the driver's window. Everything switchable.
0.73.30: one scene at a time (the maintainer, an Alaska yard: ~15 lines from 3-4 people at once - gate in, gate out, the next
pickup and a knock all queued together). A new scene waits for the quiet: none while one is playing, none sooner than
a pause after the last line (a setting), the same scene at the same place (~500 m) not again within a while (a
setting), at most N lines a scene (greeting ... goodbye kept). An officer going on with his own scene (follow) passes.
0.73.38 (the maintainer: "an officer scolded me while I was going down a highway ramp - not ok"): a police stop is a real
stop. The siren (whoop, from behind) and "Pull over" on the phone; nobody talks until the truck stands still with the
parking brake on - then the driver says he was pulled over and the officer starts. No stop within the time (a setting):
a big fine for failing to yield (charged like the game's fines) and the driver's line about paying it. Whatever the
officer would go on with (open defects, the hours) waits for the stop too.
"""
from __future__ import annotations

import random
import time
from pathlib import Path

from . import probe_dashboard

WINDOW = (-1.3, 0.3, 0.4)      # head-relative metres: left (the driver's window), a little up, a little ahead
RIGHT = (1.3, 0.3, 0.6)        # 0.74.4 (the maintainer): the scale house is on the right - its voice from the passenger side
RIGHT_SIDE = ("scale_inspection",)
BEHIND = (-1.5, 0.6, -9.0)     # the patrol car: behind, a little left
PULLOVER = ("speeding_stop", "roadside_inspection")
# the driver's own words ( brings more; a line heard lately is avoided)
DRIVER_STOPPED = ("Alright, alright, I'm pulling over.", "Here we go. Blue lights in the mirror.",
                  "Easy now... stopping on the shoulder.", "Great. Just what my day needed.",
                  "Okay, brake set. Hands where he can see them.", "Pulled over. Let's get this over with.",
                  "Well, that's the cherries. Stopping.", "License, registration, logbook... got it all.")
DRIVER_PAID = ("That's a fat ticket for not stopping. Lesson learned.", "Paid it. Should've pulled over.",
               "Failure to yield. That one's gonna sting.", "There goes a week's fuel money. My own fault.",
               "Okay, paid. Next time I stop the first time they ask.", "Ouch. That fine hurt more than the brakes.")
PLACE_M = 500.0                # "the same place" for the per-place pause


class ScenesMixin:
    """Needs: self.settings, self.data_dir, self.where, self.t, self._log, self._phone_note."""

    def _scene_dir(self):
        if not hasattr(self, "_scenes"):
            from .scenes import Director
            self._scenes, self._scene_queue = Director(), []
        return self._scenes

    def _scene_ctx(self) -> tuple[bool, bool]:
        from .radar_weather import game_night
        from .weather import CANADA
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        st = str(getattr(getattr(self, "where", None), "state", None) or "")
        canada = st.lower() in CANADA or st.upper() in {"AB", "BC", "MB", "NB", "NL", "NS", "ON", "PE", "QC", "SK"}
        return canada, bool(game_night(gt))

    def _scene_place(self) -> str:
        with probe_dashboard.lock:
            pos = (probe_dashboard.state.get("data") or {}).get("truck.world.placement")
        if isinstance(pos, (list, tuple)) and len(pos) >= 3 and all(isinstance(v, (int, float)) for v in pos[:3]):
            return f"{int(pos[0] // PLACE_M)}:{int(pos[2] // PLACE_M)}"
        return "?"

    def scene_free(self, reason: str, follow: bool = False) -> bool:
        """0.73.30: may a new scene start now? (one at a time, a pause between, not the same one at the same place)"""
        now = time.monotonic()
        q = getattr(self, "_scene_queue", None) or []
        if follow and (q or now < getattr(self, "_scene_quiet_until", 0.0)):
            return True                                       # the officer goes on with his own scene
        if q:
            why = "another scene is playing"
        elif now < getattr(self, "_scene_quiet_until", 0.0):
            why = "too soon after the last one"
        else:
            last = getattr(self, "_scene_places", {}).get(f"{reason}|{self._scene_place()}")
            mins = float(self.settings.get("scenes_place_min") or 0)
            if last is not None and now - last < mins * 60:
                why = "heard here a moment ago"
            else:
                return True
        self._log(f"Scene: {reason} skipped - {why}")
        return False

    def _scene_book(self, reason: str, end: float):
        gap = float(self.settings.get("scenes_gap_s") or 0)
        self._scene_quiet_until = max(getattr(self, "_scene_quiet_until", 0.0), end + gap)
        if not hasattr(self, "_scene_places"):
            self._scene_places = {}
        self._scene_places[f"{reason}|{self._scene_place()}"] = time.monotonic()

    @staticmethod
    def _scene_trim(lines: list, n: int) -> list:
        """At most n lines: the first ones and the goodbye."""
        if n <= 0 or len(lines) <= n:
            return lines
        return lines[:n - 1] + lines[-1:] if n > 1 else lines[:1]

    def scene_play(self, reason: str, result: str | None = None, follow: bool = False, **kw) -> bool:
        """Queue a scene. follow = it continues the scene now playing (same speaker, no new greeting)."""
        if not self.settings.get("scenes_on"):
            return False
        now_flag = kw.pop("_now", False)
        officer = kw.pop("_officer", None)                   # 0.74.4: the one who spoke on the loudspeaker
        po = getattr(self, "_pullover", None)
        if po is not None and not now_flag:
            po["after"].append((reason, result, follow, kw))     # 0.73.38: waits for the truck to stop
            return True
        if reason in PULLOVER and not now_flag and self.settings.get("scenes_pullover") is not False:
            return self._pullover_start(reason, result, kw)
        # 0.74.23.32 (the maintainer: "she talks while I drive off - at the scale or stopped, a check must tell you to wait
        # first; never triggered after you left"): a talk at the window only with the truck standing - moving, it
        # does not happen at all (the police stop has its own chase)
        if not now_flag and self._scene_moving():
            self._log(f"Scene: {reason} dropped - the truck is moving (a talk at the window needs you stopped)")
            return False
        # the stop's own officer (after the loudspeaker) is the stop going on, not a new scene: no limit for it
        if self.settings.get("scenes_limit") is not False and not officer and not self.scene_free(reason, follow):
            return False
        d = self._scene_dir()
        canada, night = self._scene_ctx()
        prefer = self._scene_queue[-1][1].char if follow and self._scene_queue else getattr(self, "_scene_last", None)
        sc = d.build(reason, result=result, canada=canada, night=night, prefer=officer or (prefer if follow else None), **kw)
        if sc is None:
            return False
        lines = sc.lines
        if follow:                                           # the officer goes on: no second hello
            lines = [ln for ln in lines if ln.step not in ("greet", "ask")]
        if self.settings.get("scenes_limit") is not False:
            lines = self._scene_trim(lines, int(self.settings.get("scenes_max_lines") or 0))
        t = max([q[0] for q in self._scene_queue], default=time.monotonic()) + (1.0 if self._scene_queue else 0.5)
        side = "right" if reason in RIGHT_SIDE else "left"
        sides = self.__dict__.setdefault("_scene_side", {})
        for ln in lines:
            self._scene_queue.append((t, ln))
            if ln.line_id:
                sides[ln.line_id] = side
                # 0.74.22: the portrait's expression for the dialogue overlay - a ticket stern, all fine friendly
                self.__dict__.setdefault("_scene_expr", {})[ln.line_id] = (
                    "stern" if result in ("result_ticket", "result_warning") else
                    "friendly" if result in ("result_ok",) else "neutral")
            t += random.uniform(4.0, 7.0)
        self._scene_book(reason, t)
        self._scene_last = sc.char
        if lines and reason not in PULLOVER and not officer:   # 0.74.23.32: the sign - stay where you are (on line 1)
            self.__dict__.setdefault("_scene_first", set()).add(id(lines[0]))
        self._scene_fetch([ln.line_id for ln in lines])
        self._log(f"Scene: {reason} ({result or '-'}) - {sc.name}, {len(lines)} lines")
        return True

    def scene_say_lines(self, name: str, role: str, lines):
        """0.73.22: play ready lines [(line id, text)] the same way (the window knock, knock.py)."""
        from .scenes import SceneLine
        if not hasattr(self, "_scene_queue"):
            self._scene_dir()
        t = max([q[0] for q in self._scene_queue], default=time.monotonic()) + (1.0 if self._scene_queue else 0.5)
        for lid, text in lines:
            self._scene_queue.append((t, SceneLine("", name, role, text, lid, "")))
            t += random.uniform(3.0, 5.0)
        self._scene_book("knock", t)
        self._scene_fetch([lid for lid, _ in lines if lid])

    # -- 0.73.38: the police stop ------------------------------------------------------------------------------------
    def _pullover_start(self, reason, result, kw) -> bool:
        now = time.monotonic()
        try:
            limit = max(15.0, min(600.0, float(self.settings.get("scenes_pullover_s") or 90)))
        except (TypeError, ValueError):
            limit = 90.0
        # 0.74.4: who will come to the window speaks first on the loudspeaker (the maintainer: "no 'stop the vehicle' voice")
        officer = None
        try:
            d = self._scene_dir()
            canada, night = self._scene_ctx()
            has_pa = {ln["char"] for ln in d.lines if ln.get("step") == "pullover"}
            for _ in range(8):                                 # one who pulls drivers over (a DOT inspector has no PA)
                sc = d.build(reason, result=result, canada=canada, night=night, **kw)
                officer = sc.char if sc else None
                if officer is None or officer in has_pa:
                    break
            self._scene_fetch([ln["id"] for ln in d.lines if ln.get("char") == officer and ln.get("step") == "pullover"])
        except Exception as e:  # noqa: BLE001 - no loudspeaker, the stop goes on
            self._log(f"Police stop: no loudspeaker ({e})")
        self._pullover = {"reason": reason, "result": result, "kw": kw, "deadline": now + limit, "siren_at": 0.0,
                          "after": [], "officer": officer, "pa_at": now + 2.5, "pa_n": 0, "pa_said": []}
        self._po_lights(limit + 5)
        self._log(f"Police stop: {reason} - siren, waiting for the truck to stop with the parking brake ({limit:.0f} s)")
        if hasattr(self, "_phone_note"):
            self._phone_note("road", "warn", self.t("po_title"), self.t("po_text", s=int(limit)), "bad", 8)
        return True

    def _po_car_gone(self):
        """2026-11-08 (the maintainer: "masina de politie e inca acolo ... dupa amenda/cand se termina interactiunea sa dispara. pana
        gasesti o solutie, poti reseta traficul"): no way yet to remove only that car - the traffic is emptied for a moment
        (g_traffic 0), then the traffic controllers send their value again. Only after a stop that spawned one."""
        if not getattr(self, "_po_spawned", False):
            return
        self._po_spawned = False
        if not probe_dashboard.send_command("TRAFFIC 0"):
            return
        self._log("Police stop: the patrol car goes (the traffic reset)")

        def back():
            if not probe_dashboard.send_command("TRAFFIC 1"):
                return
            if hasattr(self, "_traffic_reset"):
                self._traffic_reset()
        root = getattr(self, "root", None)
        if root is not None:
            root.after(3000, back)
        else:
            back()

    def _po_lights(self, seconds: float) -> bool:
        """0.73.52: the patrol car's light bar as light on the screen edges (probe 0.8.28 LIGHTS); 0 = off."""
        s = self.settings
        if seconds <= 0 or s.get("po_lights") is False:
            return probe_dashboard.send_command("LIGHTS off")
        try:
            a = max(0.05, min(1.5, float(s.get("po_lights_pct") or 60) / 100))
        except (TypeError, ValueError):
            a = 0.6
        if s.get("po_lights_night") is not False:
            with probe_dashboard.lock:
                gt = (probe_dashboard.state.get("data") or {}).get("game.time")
            if isinstance(gt, (int, float)) and gt > 0:
                h = (gt % 1440) / 60
                dark = 1.0 if (h >= 20.5 or h < 5.5) else 0.0 if 7.5 <= h < 18.5 else                     (h - 18.5) / 2 if h >= 18.5 else (7.5 - h) / 2           # dusk / dawn in between
                a *= 0.45 + 0.55 * dark                                       # by day the sun drowns it
        style = 1 if s.get("po_lights_style") == "flash" else 0
        streaks = 0 if s.get("po_lights_streaks") is False else 1        # 0.74.19 / probe 0.8.67: anamorphic streaks
        return probe_dashboard.send_command(f"LIGHTS on {int(seconds)} {a:.2f} {style} {streaks}")

    def _siren(self):
        """A short yelp, from behind (written once to <data>/knock_audio, played through the game's sound)."""
        f = Path(self.data_dir) / "knock_audio" / "pullover_yelp.wav"
        if not f.is_file():
            import math
            import struct
            import wave
            f.parent.mkdir(parents=True, exist_ok=True)
            rate, frames = 22050, bytearray()
            phase = 0.0
            for i in range(int(rate * 1.6)):
                t = i / rate
                hz = 750 + 650 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 0.32))      # the "whoop-whoop" yelp
                phase += 2 * math.pi * hz / rate
                env = min(1.0, t / 0.05, (1.6 - t) / 0.1)
                v = 0.6 * env * (math.sin(phase) + 0.25 * math.sin(3 * phase))
                frames += struct.pack("<h", int(max(-1, min(1, v)) * 30000))
            with wave.open(str(f.with_suffix(".tmp")), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(bytes(frames))
            f.with_suffix(".tmp").replace(f)
        if self.settings.get("scenes_voice") is not False:
            self._outside_play(f, "behind")                    # 0.74.4: through the glass too

    def _driver_says(self, lines):
        last = getattr(self, "_driver_recent", [])
        pool = [x for x in lines if x not in last] or list(lines)
        line = random.choice(pool)
        self._driver_recent = (last + [line])[-4:]
        name = str(self.settings.get("cb_driver_name") or "") or self.t("po_driver")
        self.scene_say_lines(name, "driver", [("", line)])

    def _pullover_tick(self):
        po = getattr(self, "_pullover", None)
        if po is None:
            return
        now = time.monotonic()
        d = probe_dashboard.telemetry()
        # 0.74.19 (the maintainer: "you get the fine for not stopping even with the game paused"): the clock to stop runs only
        # while the game does - a pause (or the probe gone) moves the deadline on by the time it lasted
        last = po.get("ticked", now)
        po["ticked"] = now
        if d.get("game.paused") or not d:
            po["deadline"] += now - last
            return
        sp, brake = d.get("truck.speed"), d.get("truck.brake.parking")
        if isinstance(sp, (int, float)) and abs(sp) < 0.3 and brake is True:
            self._pullover = None
            self._log("Police stop: the truck stands, parking brake on - the officer comes to the window")
            self._po_lights(60)                                       # on while he talks, then they go
            self._po_spawn(d)
            self._driver_says(DRIVER_STOPPED)
            extra = int(po.get("fine_extra") or 0)
            if extra and self.settings.get("knock_fines") is not False and hasattr(self, "_ow_expense"):
                self._ow_expense("fines", extra * 100, "Drove off during a police stop", d.get("game.time"))
                self._log(f"Police stop: stopped again - ${extra:,} for driving off")
            kw = dict(po["kw"], _now=True, _officer=po.get("officer"))
            self.scene_play(po["reason"], "result_ticket" if extra else po["result"], **kw)
            for reason, result, follow, kw2 in po["after"]:
                self.scene_play(reason, result, follow=follow, _now=True, _officer=po.get("officer"), **kw2)
            q = getattr(self, "_scene_queue", None) or []
            self._po_talk = {"po": po, "until": max([x[0] for x in q], default=now) + 3.0, "ticked": now,
                             "ticket": bool(extra) or po["result"] == "result_ticket",
                             "seen": self._dialog_last().get("seq")}      # 0.74.22: a click before this one is old
            return
        if now >= po["deadline"]:
            self._pullover = None
            fine = int(self.settings.get("scenes_flee_fine") or 1500) + int(po.get("fine_extra") or 0)
            self._log(f"Police stop: no stop - failure to yield, ${fine:,}"
                      + (" (drove off during the stop)" if po.get("fine_extra") else ""))
            self._po_lights(0)
            if fine > 0 and self.settings.get("knock_fines") is not False and hasattr(self, "_ow_expense"):
                self._ow_expense("fines", fine * 100, "Failure to yield to police" +
                                 (" (drove off during the stop)" if po.get("fine_extra") else ""), d.get("game.time"))
            if hasattr(self, "_phone_note"):
                self._phone_note("money", "warn", self.t("po_title"), self.t("po_fined", f=f"{fine:,}"), "bad", 10)
            self._driver_says(DRIVER_PAID)
            if self.settings.get("driver_reactions") is not False and hasattr(self, "announcer"):
                self.announcer.play(["react_ticket"])        # 0.74.19: his own voice too (ElevenLabs takes)
            return
        if now >= po["siren_at"] and now >= po.get("quiet_until", 0) and not d.get("game.paused"):
            po["siren_at"] = now + 7.0                        # the yelp again every few seconds until you stop
            self._siren()
        if po.get("officer") and now >= po["pa_at"] and po["pa_n"] < 3 and not d.get("game.paused"):
            po["pa_at"] = now + random.uniform(14.0, 20.0)    # 0.74.4: the loudspeaker, a few times while you do not stop
            po["pa_n"] += 1
            po["quiet_until"] = now + 6.0                     # 0.74.18: no yelp over the officer's words
            self._pa_say(po)

    def _po_spawn(self, d: dict):
        """0.74.19 (the maintainer: "a police car should spawn behind you once you have stopped - we know how"): the game's
        console "spawn vehicle police" (probe SPAWN, single player only) puts the state's own patrol car on the first
        free spot of the lane from the truck - behind, or ahead when behind is taken (tested 2026-10-27); AI traffic
        that has no room stays (hazards on). Where it landed goes to the log, the truck's position next to it."""
        if self.settings.get("po_spawn") is False:
            return
        with probe_dashboard.lock:
            probe_dashboard.state["spawn_lines"] = []
        self._po_spawned = True
        if not probe_dashboard.send_command("SPAWN vehicle police"):
            return
        pos = d.get("truck.world.placement")

        def report():
            with probe_dashboard.lock:
                lines = list(probe_dashboard.state.get("spawn_lines") or [])
            got = next((x for x in lines if "spawned" in x or "Unable" in x or "refused" in x), None)
            where = f" (truck at {pos[0]:.1f};{pos[2]:.1f})" if isinstance(pos, (list, tuple)) and len(pos) >= 3 else ""
            self._log(f"Police stop: patrol car - {got or 'no answer from the game'}{where}")
        try:
            self.root.after(5000, report)
        except Exception:  # noqa: BLE001 - no Tk (tests): the log line is optional
            pass

    def _pa_say(self, po):
        """The officer on the patrol car's loudspeaker: the line on the phone and, recorded, from behind through a
        megaphone (band-limited, driven, compressed - made once next to the dry recording)."""
        ln = self._scene_dir().pa_line(po["officer"], po["pa_said"])
        if ln is None:
            return
        po["pa_said"].append(ln.line_id)
        if hasattr(self, "_phone_note"):
            self._phone_note("road", "warn", f"{ln.name} ({self.t('po_pa')})", ln.text, "bad", 6)
        self._log(f"  {ln.name} (loudspeaker): {ln.text}")
        if self.settings.get("scenes_voice") is False:
            return
        dry = Path(self.data_dir) / "knock_audio" / f"{ln.line_id}.wav"
        pa = dry.with_name(f"{ln.line_id}_pa.wav")
        if dry.is_file() and not pa.is_file():
            try:
                from . import radio_fx as fx
                import math
                x = fx._band(fx._read(dry))                                      # noqa: SLF001 - our own module
                x = fx._compress([math.tanh(2.4 * v) for v in x], 0.6)           # noqa: SLF001
                pa.with_suffix(".tmp").write_bytes(fx.to_wav(x, 0.9))
                pa.with_suffix(".tmp").replace(pa)
            except Exception as e:  # noqa: BLE001 - the dry voice then
                self._log(f"Police loudspeaker: {e}")
        f = pa if pa.is_file() else dry
        if f.is_file():
            self._outside_play(f, "behind", loud=True)

    def _po_talk_tick(self):
        """0.74.19 (the maintainer: "you stopped, the talk began - you can drive off and the police still talk at the window.
        Driving off must start the chase again, with a much shorter timer, plus a bonus on the fine"): while the officer
        is at the window, moving off (parking brake off, rolling) cuts the talk, the siren comes back and you have
        scenes_leave_s to stop again; stopping then costs scenes_leave_fine, not stopping the failure-to-yield fine
        plus it."""
        talk = getattr(self, "_po_talk", None)
        if talk is None:
            return
        now = time.monotonic()
        d = probe_dashboard.telemetry()
        last, talk["ticked"] = talk["ticked"], now
        if d.get("game.paused") or not d:
            talk["until"] += now - last
            return
        if self._dialog_last().get("seq") not in (None, talk.get("seen")):
            return self._po_skip(talk)
        if now >= talk["until"]:
            self._po_talk = None                               # the officer is done: you may go
            probe_dashboard.send_command("DIALOG hide")
            self._po_car_gone()
            return
        sp = d.get("truck.speed")
        if not (isinstance(sp, (int, float)) and abs(sp) > 2.0 and d.get("truck.brake.parking") is not True):
            return
        self._po_talk = None
        old = talk["po"]
        self._scene_queue = [x for x in (getattr(self, "_scene_queue", None) or []) if x[0] < now]   # he stops talking
        probe_dashboard.send_command("DIALOG hide")
        try:
            secs = max(5.0, min(120.0, float(self.settings.get("scenes_leave_s") or 20)))
        except (TypeError, ValueError):
            secs = 20.0
        extra = int(self.settings.get("scenes_leave_fine") or 0) + int(old.get("fine_extra") or 0)
        self._pullover = {"reason": old["reason"], "result": old["result"], "kw": old["kw"], "deadline": now + secs,
                          "siren_at": 0.0, "after": [], "officer": old.get("officer"), "pa_at": now + 1.0, "pa_n": 0,
                          "pa_said": list(old.get("pa_said") or []), "fine_extra": extra, "ticked": now}
        self._po_lights(secs + 5)
        self._log(f"Police stop: drove off during the talk - the chase again, {secs:.0f} s to stop (+${extra:,})")
        if hasattr(self, "_phone_note"):
            self._phone_note("road", "warn", self.t("po_title"), self.t("po_left", s=int(secs), f=f"{extra:,}"), "bad", 8)

    def _dialog_last(self) -> dict:
        return probe_dashboard.core_event("spf.dialog")

    def _po_skip(self, talk):
        """0.74.22 (the maintainer: "a pay & skip button in the overlay - no waiting through the whole talk"): the officer's
        talk ends now - the rest of his lines dropped, the box and the lights gone, you may drive off. The ticket was
        the game's (or the drive-off one, charged when you stopped), so nothing more is charged: you took it."""
        self._po_talk = None
        self._scene_queue = []
        probe_dashboard.send_command("DIALOG hide")
        self._po_lights(0)
        self._po_car_gone()
        self._log("Police stop: " + ("paid & skipped" if talk.get("ticket") else "skipped") + " - the talk cut short")
        if hasattr(self, "_phone_note"):
            self._phone_note("road", "user", self.t("po_title"), self.t("po_skipped"), "info", 5)

    def _scene_moving(self) -> bool:
        d = probe_dashboard.telemetry()
        sp = d.get("truck.speed")
        return isinstance(sp, (int, float)) and abs(sp) > 2.0 and d.get("truck.brake.parking") is not True

    def _scenes_tick(self):
        self._po_talk_tick()
        self._pullover_tick()
        now = time.monotonic()
        wait = getattr(self, "_scene_wait", None)
        if wait and not self._scene_moving():                  # 0.74.23.32: the truck stands - the waiting talk now
            self._scene_wait = []
            for until, reason, result, follow, kw in wait:
                if until > now:
                    self.scene_play(reason, result, follow, _now=True, **kw)
        elif wait:
            self._scene_wait = [w for w in wait if w[0] > now]
        q = getattr(self, "_scene_queue", None)
        if not q:
            return
        outside = [x for x in q if getattr(x[1], "line_id", "")]          # the driver's own lines (no id) stay
        if outside and getattr(self, "_po_talk", None) is None and self._scene_moving():
            # 0.74.23.32: driven off during a talk at the window - the speaker stops (the police stop has its own chase)
            self._scene_queue = [x for x in q if not getattr(x[1], "line_id", "")]
            probe_dashboard.send_command("DIALOG hide")
            self._log("Scene: drove off - the talk ended")
            if hasattr(self, "_phone_note"):
                self._phone_note("road", "warn", self.t("scene_left_t"), self.t("scene_left"), "warn", 6)
            return
        while q and q[0][0] <= now:
            _, ln = q.pop(0)
            secs = self._scene_say(ln)
            # 0.74.20 (the maintainer: "the officer's lines overlap a little"): the next line waits for this one's recording to
            # end, plus a breath - the planned 4-7 s gaps were shorter than some long lines
            if secs and q:
                earliest = now + secs + random.uniform(0.6, 1.2)
                if q[0][0] < earliest:
                    shift = earliest - q[0][0]
                    q[:] = [(t + shift, x) for t, x in q]
                break

    def _scene_say(self, ln):
        first = id(ln) in getattr(self, "_scene_first", set())
        if first:
            self._scene_first.discard(id(ln))
        if hasattr(self, "_phone_note"):
            self._phone_note("road", "user", ln.name, ln.text + (" - " + self.t("scene_stay_short") if first else ""),
                             "info", 6)
        self._log(f"  {ln.name}: {ln.text}")
        secs = None
        f = Path(self.data_dir) / "knock_audio" / f"{ln.line_id}.wav"
        side = getattr(self, "_scene_side", {}).pop(ln.line_id, "left") if ln.line_id else "left"
        if self.settings.get("scenes_voice") is not False and ln.line_id and f.is_file():
            self._outside_play(f, side)
            try:                                                   # how long it speaks (the next line waits)
                import wave
                with wave.open(str(f), "rb") as w:
                    secs = w.getnframes() / float(w.getframerate() or 1)
            except (OSError, EOFError, wave.Error):
                secs = None
        self._dialog_show(ln, secs, side)
        return secs

    def _dialog_show(self, ln, secs, side: str = "left"):
        """0.74.22 (the maintainer: "an overlay with the officer - a man or a woman by the voice"): the line in a box at the
        bottom of the game screen, the speaker's portrait on its right (<data>/portraits/<KNOCK_nnn>_
        <neutral|stern|friendly>.png, a data pack). Probe 0.8.75 DIALOG; the driver's own lines without a portrait."""
        if self.settings.get("scenes_dialog") is False:
            return
        lid = str(getattr(ln, "line_id", "") or "")
        who = lid.split("_L")[0] if lid.startswith("KNOCK_") else ""
        expr = getattr(self, "_scene_expr", {}).pop(lid, "neutral") if lid else "neutral"
        pic = "-"
        if who:
            p = Path(self.data_dir) / "portraits" / f"{who}_{expr}.png"
            if not p.is_file():
                p = p.with_name(f"{who}_neutral.png")
            if p.is_file():
                pic = str(p)
        hold = (secs or max(2.5, len(str(ln.text)) / 14.0)) + 1.2
        # 0.74.22 (the maintainer: "a pay & skip button"; "the cursor while the police overlay shows"): while the officer is at
        # the window the box stays between his lines (hidden when the talk ends) and carries the button
        talk = getattr(self, "_po_talk", None)
        btn = "-"
        if talk is not None and self.settings.get("scenes_skip_button") is not False:
            btn = self.t("po_pay_skip" if talk.get("ticket") else "po_skip")
            hold = 30.0
        clean = lambda t: str(t).replace("\t", " ").replace("\n", " ")   # noqa: E731
        # 0.74.25.56: + the side he talks from (the dialogue's Window button opens that window - the scale: right)
        probe_dashboard.send_command(f"DIALOG show\t{pic}\t{clean(ln.name)}\t{clean(ln.text)}\t{hold:.1f}\t{btn}"
                                     f"\t{'R' if side == 'right' else 'L'}")

    def _outside_play(self, f: Path, side: str, loud: bool = False):
        """0.74.4 (the maintainer: "voices from outside louder with the window open, muffled with it closed"; "the scale's
        voice from the right"): every voice from outside goes through here - its side, and the game's own sound
        parameters for that window (probe 0.8.57: wnd_left / wnd_right 0 shut .. 1 down, cabin_out = the camera
        outside). Shut: a muffled copy (through glass and the door), quieter; down: the dry voice, a little louder.
        An older probe (no parameters): as before.
        loud (0.74.18, the maintainer: "lights behind, a fine, but no voice"): the patrol car's loudspeaker - made to be heard
        through a shut cab: louder, and the glass takes only the top of it (the 700 Hz copy was a mumble under the
        yelp, 9 m back)."""
        vol = max(0.0, min(3.0, float(self.settings.get("scenes_volume") or 160) / 100))
        x, y, z = {"right": RIGHT, "behind": BEHIND}.get(side, WINDOW)
        d = probe_dashboard.telemetry()
        wl, wr, out = d.get("cab.window_left"), d.get("cab.window_right"), d.get("cab.camera_out")
        if self.settings.get("scenes_glass") is not False and all(isinstance(v, (int, float)) for v in (wl, wr, out)):
            opening = 1.0 if out > 0.5 else {"left": wl, "right": wr}.get(side, max(wl, wr))
            if opening < 0.25:
                f = self._muffled(f, 2200.0 if loud else 700.0)
                vol *= 1.0 if loud else 0.7
            else:
                vol *= 1.0 + 0.3 * min(1.0, opening)
        if loud:
            vol *= 1.8
        probe_dashboard.send_command(f"SND play {x} {y} {z} {min(3.0, vol):.2f} {f}")

    def _muffled(self, f: Path, cutoff: float = 700.0) -> Path:
        """The voice through a shut window: the highs gone (two low-pass stages at ``cutoff``), made once next to it."""
        m = f.with_name(f.stem + ("_muf.wav" if cutoff == 700.0 else f"_muf{int(cutoff)}.wav"))
        if m.is_file():
            return m
        try:
            from . import radio_fx as fx
            x = fx._read(f)                                                    # noqa: SLF001 - our own module
            x = fx._onepole(fx._onepole(x, cutoff, False), cutoff, False)     # noqa: SLF001
            peak = max((abs(v) for v in x), default=0) or 1.0
            m.with_suffix(".tmp").write_bytes(fx.to_wav([v / peak * 0.8 for v in x], 1.0))
            m.with_suffix(".tmp").replace(m)
            return m
        except Exception as e:  # noqa: BLE001 - the dry voice then
            self._log(f"Muffled voice: {e}")
            return f

    def _scene_fetch(self, ids):
        """Copy the scene's recordings from Vocalis' output (the NAS, out/raw: the dry voice) to <data>/knock_audio,
        in the background, before their turn comes. Missing ones simply stay text."""
        src = str(self.settings.get("scenes_audio_src") or "").strip()
        if not src or self.settings.get("scenes_voice") is False:
            return
        import shutil
        import threading
        dst = Path(self.data_dir) / "knock_audio"

        def work():
            try:
                dst.mkdir(parents=True, exist_ok=True)
                for i in ids:
                    f = dst / f"{i}.wav"
                    if f.is_file():
                        continue
                    g = Path(src) / f"{i}.wav"
                    if g.is_file():
                        shutil.copyfile(g, f.with_suffix(".tmp"))
                        f.with_suffix(".tmp").replace(f)
            except OSError:
                pass                                          # the NAS is not there: text only
        threading.Thread(target=work, daemon=True).start()

    # -- the hooks ------------------------------------------------------------------------------------------------
    def scene_fine(self, offence: str, d: dict):
        """A game fine with an officer there.
        0.74.19 (the maintainer: "a chance - 75 % that the police stop you, not every time"): a roll per fine decides whether a
        patrol car pulls you over; otherwise the game's ticket is all there is. The scale (weigh station) always."""
        if offence != "weigh_station":
            try:
                v = self.settings.get("scenes_police_pct")
                pct = max(0.0, min(100.0, float(75 if v is None else v)))
            except (TypeError, ValueError):
                pct = 75.0
            if random.random() * 100 >= pct:
                self._log(f"Police stop: none this time for {offence} ({pct:.0f} % chance) - the game's ticket only")
                return
        if offence == "speeding" or "speed" in offence:
            us = not self._scene_ctx()[0]
            sp, lim = d.get("truck.speed"), d.get("truck.navigation.speed.limit")
            k = 2.23694 if us else 3.6
            speed = abs(sp) * k if isinstance(sp, (int, float)) and abs(sp) > 1 else None
            limit = lim * k if isinstance(lim, (int, float)) and lim > 0 else None
            if limit and speed and speed <= limit:
                speed = None                                  # the reading is gone already: say it without numbers
            self.scene_play("speeding_stop", "result_ticket", speed=speed, limit=limit)
        elif offence == "weigh_station":
            self.scene_play("scale_inspection", "result_ok")
        else:
            self.scene_play("roadside_inspection", "result_ticket")

    def scene_defect(self, name: str, fined: bool):
        self.scene_play("defect_writeup", "result_ticket" if fined else "result_warning", follow=True, defect=name)

    def scene_pretrip_seen(self):
        if random.random() * 100 < float(self.settings.get("scenes_pretrip_pct") or 0):
            self.scene_play("pretrip_seen")
