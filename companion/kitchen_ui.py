"""0.74.23.22: the cab kitchen - the fridge and the microwave in the cab, on foot (the maintainer 2026-10-29: "a pop-up of 2-3
options each: the microwave cooks and heats, the fridge stores and gives back what you cooked"; "visible / usable
ONLY when you look at it and stand next to it, like the pre-trip"; "inspect all the cabs - a daycab has none, some big
cabs have no microwave by default: do it right").

Where they are is the game's own: every sleeper interior was drawn from its model and the appliances found and
measured (tools/research/cab_kitchen -> data/cab_kitchen.json, the interior model's space: the driver's head = 0,0,0,
x right, y up, z back). A cab not in the file has no kitchen here - nothing is guessed. The probe (kitchen.hpp) says
which point you stand at and look at; our key there opens its pop-up.

What there is to cook: groceries (a bag from the shop, kept like the other supplies) -> 3 portions, 15 game minutes in
the microwave. Real-life rules, fixed: cooked food keeps 4 days in the fridge (USDA: 3-4 days) and 2 hours out of it
(the 2-hour rule), then it is thrown away; a portion is hot for 30 minutes after the microwave.

0.74.23.23: the CB radio the same way (the maintainer: "an on/off switch for the CB too, like the fridge - how often they talk
stays in the app, to turn it off: F > off"): its point is the game's own "toyhang" locator, where the SiSL CB radio mod
hangs the radio (every truck has one, a day cab too); our key there switches the CB off / on, seated and driving too.
The fridge goes in only where the maintainer saw one in game (set_cabinet, where its magnets go, means "cabinet").

0.74.25.25 (the maintainer 2026-10-31: "the fridge: take out / put; the microwave: cook - then 3 options: sit & eat, put it in the
fridge, throw it away if it went bad; the couch - sit and eat a meal there, not a snack like at the wheel; sleep in the
bed"; "the fridge opens an overlay like the inventory, 1-2 items in hand and its slots, the door's sound, the hum while
it is open, the door closing"; "all the trucks - day cabs can be skipped"):
* every sleeper's couch / lower bunk (the game's "l_pillow" locator) - [F]: Sit and eat, or Sleep - and its table
  ("toytable") - [F]: Sit and eat (data/cab_kitchen.json, tools/research/cab_kitchen/build_data.py);
* the fridge: [F] opens the inventory with only your two hands and the fridge's shelves (move things between them);
* the microwave: cook a bag of groceries or heat what is in your hands (else the oldest from the fridge); when it is
  done: Sit and eat / Put it in the fridge / Throw it away (only when it went bad);
* sit and eat = the black fade and the clock moves on while you eat (what is in your hands, else the microwave's);
* food that goes bad is no longer thrown away by itself: it stays, marked, until you throw it away (it cannot be eaten);
* Settings > Debug > CAB POINTS: look at a fridge / microwave / table / bunk and mark it - for the cabs nobody mapped."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import time
import wave
from pathlib import Path

from .cab_storage import KINDS
from .ui_util import atomic_write_json
from . import probe_dashboard

DATA = res.find("data", "cab_kitchen.json")
COOK_MIN = 15                 # game minutes in the microwave
PORTIONS = 3                  # one bag of groceries
HOT_MIN = 30                  # a portion stays hot this long
FRIDGE_DAYS_MIN = 4 * 1440    # cooked food in the fridge (USDA 3-4 days)
OUT_MIN = 120                 # cooked food out of the fridge (the 2-hour rule)
COLD = ("fridge", "coolbox")
GROCERY_CENTS = 1800          # a bag of groceries for 3 meals (2026 US average, ~$6 a meal cooked at home)


def load_data(path: Path = DATA) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


POINTS = ("microwave", "fridge", "cb", "bunk", "couch")
HEAT_MIN = 3                  # 0.74.25.25: game minutes to heat a portion
# 2026-11-09 (the maintainer in game: "a durat o vesnicie"; "trebuie sa se opreasca atunci cand s-a terminat sunetul. la beep e
# gata"): the microwave runs in real time, one cycle of its own sound - the start, the run once (half of it to heat) -
# then the beeps. COOK_MIN / HEAT_MIN stay only for older saved states.
_now = time.time


def _wav_secs(name: str, default: float) -> float:
    try:
        with wave.open(str(SOUNDS / f"{name}.wav")) as w:
            return w.getnframes() / float(w.getframerate())
    except (OSError, wave.Error, EOFError, ZeroDivisionError):
        return default


def mw_secs(heat: bool = False) -> float:
    return _wav_secs("microwave_start", 6.0) + _wav_secs("microwave_run", 12.0) * (0.5 if heat else 1.0)
EAT_MIN = 20                  # sitting down to a meal: the clock moves on
SNACK_MIN = 5                 # 0.74.25.39: no meal left - a snack at the table
SOUNDS = res.find("assets", "sounds", "cab", "kitchen")
MARK_AHEAD = 0.7              # a mark: the point this far along the look (the eye stood about that far from it)
MARK_KINDS = ("fridge", "microwave", "couch", "bunk")
DRIVING = ("cb",)             # usable while the truck moves too (the kitchen only when stopped)
STAND_ONLY = ("microwave", "fridge")   # 2026-11-10: on your feet only, not from a seat / the couch / the bunk
# 0.74.23.36: the driver's door, the same in every cab near enough (the interior's space: the head = 0,0,0, x right) -
# our "[F] Exit": F there = out of the truck, our walk-around
from .cab_door import DOOR, GET_UP, SEAT  # noqa: E402 - Base's own points (cab_door.py), the same in the kitchen
# 0.74.25.8 (the maintainer: "from the bunk I can get out, from the seat not - it should be the other way"): with the closed
# window's head stop the head never turns 90 degrees left in the seat - the point is the door's front half (its handle),
# about 50 degrees to the left of the seat, and its cone wider
# 0.74.25 (the maintainer: "look at the passenger door / the cab: [F] Get up"): seated, to the right; standing, the seat below
# 0.74.25.22 (the maintainer: "a trigger - only a trigger for now - when you look at the bed, it opens the sleep menu"): the
# bunk behind the seats, low (a sleeper's; refined per cab later)
BUNK = ("bunk", 0.45, -0.55, 1.55, 2.0)
CAB_DY, CAB_SPEED = 0.35, 0.9          # standing up (m above the seated eye), walking in the cab (m/s)
CONE = {"cb": 12, "door": 45}  # its own look cone, degrees: seated, the right mirror is 10-15 degrees from the CB radio


def model_for(data: dict, cabin_key: str | None, interior_def: str | None = None) -> str | None:
    """The interior model of this cab (None = not in the file: a mod's cab, nobody looked)."""
    return (data.get("interiors") or {}).get(interior_def or "") or (data.get("cabins") or {}).get(cabin_key or "")


def spoiled(it, gt: float) -> bool:
    """Cooked food gone bad: marked so, 4 days after cooking, or 2 hours out of the cold."""
    if getattr(it, "spoiled", False):
        return True
    if not it.made or gt <= 0:
        return False
    return gt - it.made > FRIDGE_DAYS_MIN or bool(it.out_since and gt - it.out_since > OUT_MIN)


def points_for(data: dict, cabin_key: str | None, interior_def: str | None = None, accessories=()) -> list:
    """[(id, x, y, z, near)] of this cab's points (the kitchen's, the CB's); [] = none (or not inspected).
    A point fitted only as an option ("needs": the accessory, e.g. the LoneStar's fridge cabinet) or only in some
    interior trims ("variants") is there only when this truck has it."""
    model = model_for(data, cabin_key, interior_def)
    variant = (data.get("variants") or {}).get(interior_def or "")
    m = (data.get("models") or {}).get(model or "") or {}
    out = []
    for kind in POINTS:
        a = m.get(kind)
        if not (isinstance(a, dict) and isinstance(a.get("at"), list) and len(a["at"]) == 3):
            continue
        if a.get("needs") and a["needs"] not in accessories:
            continue
        if a.get("variants") and variant and variant not in a["variants"]:
            continue
        out.append((kind, *[float(v) for v in a["at"]], float(a.get("near") or 1.0)))
    return out


ACT_DELAY_MS = 1000           # 0.74.25.55: get up / sit down wait for their sound


class KitchenMixin:
    def _kit_data(self) -> dict:
        if getattr(self, "_kit_cache", None) is None:
            self._kit_cache = load_data()
        return self._kit_cache

    def _kit_interior_def(self) -> str | None:
        cab = getattr(self, "cab", None) or {}
        stem = (cab.get("parts") or {}).get("interior")
        return f"/def/vehicle/truck/{cab.get('model')}/interior/{stem}.sii" if stem and cab.get("model") else None

    def _kit_points(self) -> list:
        # 0.74.25: the door is ours (our walk-around)
        door = [DOOR] if self.settings.get("door_exit_on") is not False else []
        if self.settings.get("cab_stand_on") is not False:
            standing = getattr(self, "_cab_standing", False) or getattr(self, "_mc_standing", False)
            door += [SEAT] if standing else [GET_UP]
        bunk_on = self.settings.get("bunk_point_on") is not False
        if self.settings.get("cab_points_on") is False:    # 0.74.24: in the lab (release_scope)
            return door + ([BUNK] if bunk_on else [])
        cab = getattr(self, "cab", None) or {}
        data = self._kit_data()
        pts = points_for(data, cab.get("key"), self._kit_interior_def(), cab.get("accessories") or ())
        model = model_for(data, cab.get("key"), self._kit_interior_def())
        marks = self._kit_marks().get(model or self._kit_mark_key(), {})   # 0.74.25.25: the maintainer's own marks win
        if marks:
            pts = [p for p in pts if p[0] not in marks] + [
                (k, *[float(v) for v in m["at"]], float(m.get("near") or 1.3)) for k, m in marks.items()
                if isinstance(m, dict) and isinstance(m.get("at"), list) and len(m["at"]) == 3]
        # 0.74.25.25: the bunk where the game's model has it; the guess only for a cab nobody looked at (a day cab: none)
        if not any(p[0] == "bunk" for p in pts) and model is None:
            pts.append(BUNK)
        if not bunk_on:
            pts = [p for p in pts if p[0] != "bunk"]
        if self.settings.get("kitchen_on") is False:
            pts = [p for p in pts if p[0] not in ("microwave", "fridge", "couch")]
        return door + pts

    def _kit_point(self, kind: str):
        """(x, y, z) of this cab's point of that kind (the interior's space), None = none."""
        return next((p[1:4] for p in self._kit_points() if p[0] == kind), None)

    def _kit_snd(self, name: str, kind: str, vol: float = 1.0):
        """One of the kitchen's sounds at that point (SND's axes: z forward - the interior's z is back)."""
        at = self._kit_point(kind)
        path = SOUNDS / f"{name}.wav"
        if at is None or not path.is_file() or self.settings.get("cab_sounds_on") is False:
            return
        if getattr(self, "_walking", False):          # 2026-11-09 (the maintainer: "se aude si de afara"): a closed cab, you are outside
            return
        x, y, z = at
        probe_dashboard.send_command(f"SND play {x:.2f} {y:.2f} {-z:.2f} {vol:.2f} {path}")

    def _kit_hum(self, name: str, kind: str, on: bool, vol: float = 0.8):
        at = self._kit_point(kind)
        path = SOUNDS / f"{name}.wav"
        if not on or at is None or not path.is_file() or self.settings.get("cab_sounds_on") is False:
            probe_dashboard.send_command(f"SND hum {kind} off")
            return
        x, y, z = at
        probe_dashboard.send_command(f"SND hum {kind} {x:.2f} {y:.2f} {-z:.2f} {vol:.2f} {path}")

    def _kit_gt(self) -> float:
        return float(getattr(self.needs, "last_time", None) or 0.0)

    # -- the probe: points, what you look at, our key -------------------------------------------------------------
    def _kit_tick(self):
        """From the poll: this cab's points to the probe (when they change), spoiled food, the cooking."""
        pts = self._kit_points()
        if not self._kit_on_feet():                       # 2026-11-10 (the maintainer: "trebuie sa fii in picioare sa le poti accesa")
            pts = [p for p in pts if p[0] not in STAND_ONLY]
        # 0.74.25.56 (the maintainer: "Answer must be there also when you are not in the seat - it replaces Sit while you stand:
        # it sits you down and the talk starts; you must be by the seat"): somebody knocking -> the seat point answers
        answer = bool(hasattr(self, "knock_seat_answers") and self.knock_seat_answers())
        sig = tuple(pts) + (("answer",) if answer else ())
        if not probe_dashboard.state.get("connected"):
            # 0.78.1 (the maintainer: "I cannot get up from the seat nor get out - no prompts", after the game crashed and came
            # back with the app still open): a new game = a new core without our points - send them again (as cab_door)
            self._kit_sent = None
        if sig != getattr(self, "_kit_sent", None) and probe_dashboard.state.get("connected"):
            label = lambda k: self.t("knock_answer") if answer and k == "seat" else self.t("kit_" + k)
            line = "KITCHEN points" + ("" if not pts else " " + "\t".join(
                f"{k}|{label(k)}|{x:.3f}|{y:.3f}|{z:.3f}|{n:.2f}|{1 if k in DRIVING else 0}|{CONE.get(k, 0)}"
                for k, x, y, z, n in pts))
            key = str(self.settings.get("kitchen_key") or "f").upper()
            if probe_dashboard.send_command(line) and probe_dashboard.send_command(
                    f"KITCHEN cfg {key}\t{-1 if self.settings.get('kitchen_yaw_flip') else 1}\t35"):
                self._kit_sent = sig
                self._log("Kitchen: " + (", ".join(p[0] for p in pts) if pts else "none in this cab"))
        self._cab_state_tick()
        self._kit_food_tick()
        got = self.kit_mark_tick()
        if got and hasattr(self, "feature_status"):
            self.feature_status("dbg_cabpts", self.t("dcab_marked", k=self.t("dcab_k_" + got[0]), m=got[1],
                                                     at=", ".join(f"{v:.2f}" for v in got[2])))
        mw = self._mw_state()
        if mw.get("state") == "running" and (_now() >= float(mw["until_real"]) if mw.get("until_real")
                                              else self._kit_gt() >= float(mw.get("until") or 0)):
            self._mw_done()

    def _kit_on_feet(self) -> bool:
        """Standing in the cab (ours or MotionCab's cabin walk) and not sat on the couch / the bunk. Without the stand-up
        switch nobody can stand, so everything stays reachable as before."""
        if self.settings.get("cab_stand_on") is False:
            return True
        standing = getattr(self, "_cab_standing", False) or getattr(self, "_mc_standing", False)
        return bool(standing) and not getattr(self, "_cab_pose", None)

    def kitchen_at(self) -> str:
        """What the probe says you stand at and look at ("" = nothing)."""
        return str(probe_dashboard.core_event("spf.kitchen").get("at") or "")

    def kitchen_key_live(self) -> bool:
        at = self.kitchen_at()
        return bool(at) and (at in DRIVING or at in ("door", "get_up", "seat", "bunk") or self.settings.get("kitchen_on") is not False)

    def kitchen_key(self) -> str:
        return str(self.settings.get("kitchen_key") or "f").lower()

    def kitchen_key_press(self):
        """Our key while you look at an appliance: its pop-up (again = closed)."""
        if getattr(self, "_kit_menu", None):
            probe_dashboard.send_command("KITCHEN close")
            self._kit_menu = None
            return
        if getattr(self, "_inv_only", None):                 # 0.74.25.25: the fridge is open - F closes it
            if hasattr(self, "_inv_close"):
                self._inv_close()
            return
        at = self.kitchen_at()
        if at == "door":
            return self._kit_door_exit()
        if at == "get_up":
            return self.cab_stand()
        if at in ("bunk", "couch"):                          # 0.74.25.37: Sit > Eat / Use the laptop (the bed: Sleep too)
            dev = self._kit_device()
            posed = getattr(self, "_cab_pose", None)
            # 0.74.25.58 (the maintainer: "click sit - he sits on the couch; click sleep - he climbs into the top bunk"): the
            # camera goes there (core CABPOSE, cab_poses.py); once there, Get up takes you back to the seat
            opts = [] if posed else [("sit", self.t("kit_sit_here"), True)]
            opts += [("eat", self.t("kit_eat"), self._kit_food() is not None),
                     ("use", self.t("kit_use_" + dev) if dev else self.t("kit_use_none"),
                      bool(dev) and hasattr(self, "_screen_open"))]
            if at == "bunk":
                opts.append(("sleep", self.t("kit_sleep"), hasattr(self, "_sleep_start")))
            if posed:
                opts.append(("stand", self.t("kit_get_up"), True))
            self._kit_show(at, self.t("kit_sit_title"), self.t("kit_sit_line_bunk" if at == "bunk" else "kit_sit_line"), opts)
            return
        if at == "seat":
            if hasattr(self, "knock_seat_answers") and hasattr(self, "knock_answer_press") and self.knock_seat_answers():
                self.knock_answer_press()                     # 0.74.25.56: Answer the window - sat down, he talks
            # 0.74.25.55 (the maintainer: "and sitting down" - ~1 s): down after a moment, then the belt on
            if hasattr(self, "root"):
                self.root.after(ACT_DELAY_MS, self._cab_sit_now)
            else:
                self._cab_sit_now()
            return
        if at == "microwave":
            self._kit_menu_microwave()
        elif at == "fridge":
            self.fridge_open()
        elif at == "cb":
            self._kit_cb_switch()

    def _cab_pose_go(self, at: str) -> float:
        """The camera to the couch / the bunk (cab_poses.py). Returns how long the move takes (0 = not possible)."""
        from .cab_poses import bunk, command, couch
        pt = self._kit_point("bunk" if at == "bunk" else "couch") or self._kit_point(at)
        if pt is None:
            return 0.0
        cab = getattr(self, "cab", None) or {}
        model = model_for(self._kit_data(), cab.get("key"), self._kit_interior_def())
        if at == "bunk":
            keys, top = bunk(pt, model)
            secs = 3.2 if top else 2.4
        else:
            keys, secs = couch(pt), 2.0
        delay = 0
        if getattr(self, "_mc_standing", False):               # MotionCab's walk first back to the seat, then ours
            self._mc_standing = False
            self._mc_press(0.06, "Sit down (before a pose)")
            # 2026-11-09 (the maintainer: the walk to the bunk "e all over the place iar end point e pe scaunul soferului"): our
            # pose started 1.2 s after MotionCab's sit-down, inside its move back to the seat - both moved the eye, and
            # its move ended last, on the seat. The pose starts once that move is over.
            from .cab_door import MC_SEAT_WAIT_MS
            delay = MC_SEAT_WAIT_MS
        line = command(keys, secs)
        if delay and hasattr(self, "root"):
            self.root.after(delay, lambda: probe_dashboard.send_command(line))
        else:
            probe_dashboard.send_command(line)
        self._cab_pose = "bunk" if at == "bunk" else "couch"
        self._log(f"Cab: pose - {self._cab_pose}{' (the top bunk)' if at == 'bunk' and secs > 3 else ''}")
        return secs + delay / 1000.0

    def _cab_sit_now(self):
        if getattr(self, "_mc_standing", False):              # 0.74.25.11: MotionCab's own walk - its key sits down
            self._mc_standing = False
            self._mc_press(0.06, "Sit down")
            probe_dashboard.send_command("CAB look normal")
        else:
            probe_dashboard.send_command("CAB sit")
        if hasattr(self, "cab_sound") and hasattr(self, "root"):
            self.root.after(700, lambda: self.cab_sound("belt_on", -0.3, -0.35, 0.0))

    def _kit_door_exit(self):
        """Our [F] Exit at the driver's door: stopped with the parking brake on -> out of the truck, on foot."""
        d = probe_dashboard.telemetry()
        if not probe_dashboard.parked(d):
            self._toast(self.t("kit_door_stop"), "road", "warn", self.t("kit_door"), "warn")
            return
        if getattr(self, "_cab_standing", False):
            probe_dashboard.send_command("CAB sit")    # the seat back first, then out
        if getattr(self, "_mc_standing", False):           # MotionCab's walk: held = back to the wheel, then out
            self._mc_standing = False
            probe_dashboard.send_command("CAB look normal")
            self._mc_press(0.8, "back to the wheel")
            if hasattr(self, "root"):
                from .cab_door import MC_SEAT_WAIT_MS        # 2026-11-09: after MotionCab's move to the seat (the mouse)
                self.root.after(MC_SEAT_WAIT_MS, lambda: None if getattr(self, "_walking", False) else self._kit_walk_out())
                self._log("Door: out of the truck (our walk-around, after MotionCab's seat)")
            return
        if not getattr(self, "_walking", False):
            self._kit_walk_out()
            self._log("Door: out of the truck (our walk-around)")

    def _kit_walk_out(self):
        """ S06: out through Hours & Logbook's walk-around when it is here, else the walk addon's own."""
        if hasattr(self, "_walk_toggle"):
            self._walk_toggle(loud=True)
        elif hasattr(self, "_door_walk_start"):
            self._door_walk_start()

    # -- 0.74.25: standing / walking in the cab (the core's CAB, the interior seat moved) ------------------------
    def cab_stand(self):
        """[F] Get up: the floor box from the seat - to the passenger side, and back as far as this cab's sleeper
        points go (a day cab: half a metre)."""
        d = probe_dashboard.telemetry()
        if not probe_dashboard.parked(d):
            self._toast(self.t("kit_door_stop"), "road", "warn", self.t("kit_get_up"), "warn")
            self._log("Get up: not now - stop and set the parking brake")
            return
        if hasattr(self, "cab_sound"):
            self.cab_sound("belt_off", -0.3, -0.35, 0.0)     # 0.74.25.19: the belt off as you get up
        # 0.74.25.55 (the maintainer 2026-11-01: "getting up, getting in and sitting down must wait ~1 s, so the sounds play
        # in full"): the belt first, then up
        if hasattr(self, "root"):
            self.root.after(ACT_DELAY_MS, self._cab_stand_now)
        else:
            self._cab_stand_now()

    def _cab_stand_now(self):
        if self._mc_walk_key():                            # 0.74.25.11 (the maintainer: "why not MotionCab's camera? it
            self._mc_standing = True                       # worked well"): its own cabin walk, our [F] presses its key
            self._mc_press(0.06, "Get up")
            probe_dashboard.send_command("CAB look wide")   # 0.74.25.22: turn round both ways while standing
            return
        cab = getattr(self, "cab", None) or {}
        pts = points_for(self._kit_data(), cab.get("key"), self._kit_interior_def(), cab.get("accessories") or ())
        back = max([0.5] + [float(p[3]) + 0.3 for p in pts if p[0] in ("microwave", "fridge", "couch")]
                   + [float(p[3]) - 0.5 for p in pts if p[0] == "bunk"])
        am = self._cab_auto_move()                     # 0.74.25.8: the game's head movement off while standing
        probe_dashboard.send_command(f"CAB stand -0.35 1.50 -0.25 {min(2.4, back):.2f} {CAB_DY:.2f} {CAB_SPEED:.2f}"
                                     + (f" {am:g}" if am is not None else ""))

    # -- 0.74.25.11: MotionCab's cabin walk (GPL-3.0, its own DLL, unmodified - we only press its key) --------------
    def _mc_walk_key(self) -> str:
        """MotionCab's Stand Up / Sit Down key when MotionCab is in and its cabin walk is on; "" = ours instead."""
        if self.settings.get("cam_motioncab") is False or self.settings.get("cab_walk_motioncab") is False:
            return ""
        key = self._motioncab_seat_key() if hasattr(self, "_motioncab_seat_key") else None
        return key or ""

    def _mc_press(self, hold_s: float, what: str):
        from .hotkey import send_key
        key = self._mc_walk_key()
        ok = bool(key) and send_key(key, hold_s=hold_s)
        self._log(f"Cab: {what} - MotionCab's {key or '?'} " + ("pressed" if ok else "NOT pressed"))
        self._kit_sent = None                              # the points again (Get up <-> Sit down)

    def _cab_auto_move(self):
        """g_cam_auto_move_interior_mult of the game's profiles (the most common value; the game's default 1)."""
        try:
            from . import quiet_game
            vals = []
            for cfg in quiet_game.local_configs(self.api.ats_dir):
                v = quiet_game.read_values(cfg.read_text(encoding="utf-8", errors="replace")).get("g_cam_auto_move_interior_mult")
                if v is not None:
                    vals.append(float(str(v).strip('"')))
            return max(set(vals), key=vals.count) if vals else 1.0
        except Exception:  # noqa: BLE001 - not readable: left alone
            return None

    def _cab_state_tick(self):
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            ev = dict(session.last_events.get("spf.cab_state") or {})
        sig = (ev.get("state"), ev.get("reason"), id(session.last_events.get("spf.cab_state")))
        if not ev or sig == getattr(self, "_cab_seen", None):
            return
        self._cab_seen = sig
        state, why = str(ev.get("state") or ""), str(ev.get("reason") or "")
        self._cab_standing = state == "standing"
        if state in ("seated", "refused", "standing"):
            self._cab_pose = None                              # 0.74.25.58: a pose ended (or never started)
        self._log(f"Cab: {state}" + (f" - {why}" if why else ""))
        if state == "refused":
            self._toast(self.t("kit_get_up_no", w=why), "road", "warn", self.t("kit_get_up"), "warn")

    def _kit_cb_switch(self):
        """Our key at the CB radio: off / on (the app's CB switch, the same setting; how often they talk stays there)."""
        on = not bool(self.settings.get("cb_enabled"))
        self.settings.set("cb_enabled", on)
        self._toast(self.t("kit_cb_on" if on else "kit_cb_off", btn=self.kitchen_key().upper()), "cb", "cb",
                    self.t("kit_cb"), "good" if on else "info")
        self._log("CB radio switched " + ("on" if on else "off") + " in the cab")

    # -- the food in the storage ------------------------------------------------------------------------------------
    def _kit_portions(self, cold: bool | None = None) -> list:
        st = self.needs.storage
        if st is None:
            return []
        return [i for i in st.items if i.kind == "home_meal" and (cold is None or (i.space in COLD) == cold)]

    def _kit_food_tick(self):
        """Out of the fridge since when; food gone bad (4 days in the fridge, 2 hours out of it) is marked - 0.74.25.25:
        it stays until you throw it away (the inventory's Throw away, the microwave's), and cannot be eaten."""
        st = self.needs.storage
        gt = self._kit_gt()
        if st is None or gt <= 0:
            return
        went = 0
        for it in list(self._kit_portions()):
            if it.space in COLD:
                it.out_since = 0.0
            elif not it.out_since:
                it.out_since = gt
            if not it.spoiled and spoiled(it, gt):
                it.spoiled = True
                went += 1
        mw = self._mw_state()
        if mw.get("state") == "done" and not mw.get("spoiled") and gt - float(mw.get("done_at") or gt) > OUT_MIN:
            mw["spoiled"] = True                                           # left in the microwave: the 2-hour rule
            self._mw_save()
            went += 1
        if went:
            self.needs.save(self.needs_path)
            self._toast(self.t("kit_spoiled", n=went), "needs", "warning", self.t("kit_fridge"), "warn")
            self._log(f"Kitchen: {went} portion(s) went bad - to throw away")

    # -- the pop-ups ------------------------------------------------------------------------------------------------
    def _kit_device(self) -> str | None:
        """0.74.25.37: the laptop / tablet this truck has (the Cabin Accessories in the save: "toytable/notebook",
        "toybed/tablet"...) - what "Use" opens the app on; None = neither (the actions ring's Laptop still works)."""
        names = {str(a).split("/")[-1] for a in ((getattr(self, "cab", None) or {}).get("accessories") or ())}
        return "notebook" if "notebook" in names else "tablet" if "tablet" in names else None

    def _kit_show(self, kind: str, title: str, line: str, opts: list):
        mp = probe_dashboard.multiplayer()
        pause = self.settings.get("inv_pause") is not False and not mp
        self._kit_menu = {"kind": kind, "opts": [o[0] for o in opts], "seen": self._kit_pick_seq()}
        clean = lambda s: str(s).replace("\t", " ").replace("|", "/")    # noqa: E731
        probe_dashboard.send_command(f"KITCHEN menu {clean(title)}\t{clean(line)}\t{1 if pause else 0}\t"
                                     + "\t".join(f"{clean(label)}|{1 if on else 0}" for _, label, on in opts))

    # -- 0.74.25.25: what there is to eat; 0.74.25.39: taken by itself from the whole cab (no hands) -----------------
    def _kit_meals(self) -> list:
        """The meals in the cab that can be eaten: the fridge's (the cold ones) first, the oldest first."""
        st, gt = self.needs.storage, self._kit_gt()
        if st is None:
            return []
        ok = [i for i in st.items if i.kind in ("home_meal", "meal") and not (i.kind == "home_meal" and spoiled(i, gt))]
        return sorted(ok, key=lambda i: (i.space not in COLD, i.made or 0, i.uid))

    def _kit_food(self):
        """What sitting down eats (the maintainer: "it takes the meal from the fridge by itself; no meal - a snack"): what is
        ready in the microwave (hot), else a meal from the fridge (else elsewhere in the cab), else a snack;
        None = nothing (Eat greyed)."""
        mw = self._mw_state()
        if mw.get("state") == "done" and int(mw.get("n") or 0) > 0 and not mw.get("spoiled"):
            return "microwave"
        meals = self._kit_meals()
        if meals:
            return meals[0]
        st = self.needs.storage
        snacks = [i for i in st.items if KINDS[i.kind].stock == "snacks" and i.units > 0] if st is not None else []
        return min(snacks, key=lambda i: (i.units, i.uid)) if snacks else None    # an opened packet first

    def kit_sit_eat(self):
        """Sit down at the table / on the couch and eat: the black fade, the clock moves on while you eat."""
        food = self._kit_food()
        if food is None:
            bad = any(spoiled(i, self._kit_gt()) for i in self._kit_portions())
            self._toast(self.t("kit_gone_off" if bad else "kit_nothing_to_eat"), "needs", "info", self.t("kit_sit_eat"), "info")
            return False
        nd, gt = self.needs, self._kit_gt()
        minutes = EAT_MIN
        if food == "microwave":
            mw = self._mw_state()
            mw["n"] = int(mw.get("n") or 0) - 1
            nd.relieve("meal", 1.0 if gt - float(mw.get("done_at") or gt) <= HOT_MIN else 0.6)
            if mw["n"] <= 0:
                self._mw_clear()
            else:
                self._mw_save()
            what = "from the microwave"
        elif KINDS[food.kind].stock == "snacks":
            nd.use_item(food.uid)                                          # no meal left: a snack, the needs' own way
            what, minutes = "a snack", SNACK_MIN
        elif food.kind == "meal":
            nd.use_item(food.uid)                                          # a ready meal: the needs' own way
            what = "a ready meal"
        else:
            hot = gt < (food.hot_until or 0)
            nd.storage.remove(food)
            nd.relieve("meal", 1.0 if hot else 0.6)
            what = "a portion " + ("hot" if hot else "cold")
        nd._grid_mirror()                                                  # noqa: SLF001
        nd.save(self.needs_path)
        self._kit_sound(["act_meal"])
        self._toast(self.t("kit_ate", m=minutes), "needs", "coffee", self.t("kit_sit_eat"), "good")
        self._log(f"Kitchen: sat down and ate {what} ({minutes} game min)")
        def skip():                                                        # the fade, the clock on
            if hasattr(probe_dashboard, "skip_screen"):                   # 0.80.0: the waiting screen
                probe_dashboard.skip_screen("cook", self.t("kit_sit_eat"), self.t("skip_meal_t", m=minutes), minutes)
                probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 9000)
            return probe_dashboard.send_command(f"SKIP {minutes}")
        if hasattr(self, "_after_unpause"):
            self._after_unpause(skip)
        else:
            skip()
        return True

    # -- the microwave: cook / heat, then sit and eat, the fridge, or the bin ----------------------------------------
    def _mw_file(self):
        d = getattr(self, "data_dir", None)
        return Path(d) / "microwave.json" if d else None

    def _mw_state(self) -> dict:
        if getattr(self, "_mw", None) is None:
            self._mw = {}
            f = self._mw_file()
            try:
                if f is not None and f.is_file():
                    self._mw = dict(json.loads(f.read_text(encoding="utf-8")) or {})
            except (OSError, ValueError, TypeError):
                self._mw = {}
        return self._mw

    def _mw_save(self):
        f = self._mw_file()
        if f is None:
            return
        try:
            atomic_write_json(f, self._mw)
        except OSError:
            pass

    def _mw_clear(self):
        self._mw = {}
        self._mw_save()

    def _kit_groceries(self) -> list:
        st = self.needs.storage
        if st is None:
            return []
        return [i for i in st.items if i.kind == "groceries"]           # 0.74.25.39: from anywhere in the cab

    def _mw_heatable(self):
        """What heating takes by itself: the oldest portion from the fridge, else one left out, else a ready meal."""
        portions = sorted(self._kit_portions(), key=lambda i: (i.space not in COLD, i.made or 0))
        if portions:
            return portions[0]
        st = self.needs.storage
        meals = [i for i in st.items if i.kind == "meal"] if st is not None else []
        return meals[0] if meals else None

    def _kit_menu_microwave(self):
        mw = self._mw_state()
        if mw.get("state") == "running":
            left = max(1, int(round(float(mw.get("until_real") or 0) - _now())))
            self._kit_show("microwave", self.t("kit_microwave"), self.t("kit_cooking_left", m=left),
                           [("noop", self.t("kit_cooking"), False)])
            return
        if mw.get("state") == "done":
            n, bad = int(mw.get("n") or 0), bool(mw.get("spoiled"))
            has_fridge = self.needs.storage is not None and "fridge" in self.needs.storage.spaces
            self._kit_show("microwave", self.t("kit_microwave"),
                           self.t("kit_mw_bad") if bad else self.t("kit_mw_done", n=n), [
                               ("eat", self.t("kit_sit_eat"), not bad),
                               ("mw_fridge", self.t("kit_mw_fridge" if has_fridge else "kit_mw_take", n=n), not bad),
                               ("mw_throw", self.t("kit_mw_throw"), bad)])
            return
        g, h = len(self._kit_groceries()), self._mw_heatable()
        self._kit_show("microwave", self.t("kit_microwave"), self.t("kit_mw_line", g=g, p=len(self._kit_portions())), [
            ("cook", self.t("kit_cook", n=PORTIONS), bool(g)),
            ("heat", self.t("kit_heat") if h is not None else self.t("kit_heat_none"), h is not None)])

    def _mw_start(self, what: str, secs: float, n: int, kind: str, bad: bool = False):
        self._mw = {"state": "running", "what": what, "until_real": _now() + secs, "n": n, "kind": kind,
                    "spoiled": bad}
        self._mw_save()
        self._kit_snd("microwave_start", "microwave")
        self._kit_hum("microwave_run", "microwave", True, 0.7)
        self._toast(self.t("kit_cook_started"), "needs", "coffee", self.t("kit_microwave"), "info")
        self._log(f"Kitchen: microwave - {what} ({secs:.0f} s, done at the beep)")

    def _mw_done(self):
        mw = self._mw_state()
        mw.update(state="done", done_at=self._kit_gt())
        self._mw_save()
        self._kit_hum("microwave_run", "microwave", False)
        self._kit_snd("microwave_end", "microwave")
        # 2026-11-09 (the maintainer: "ajunge la beeps, si continua"; "se aude si de afara"): no act_microwave here - that old
        # recording (hum + beeps) played again after our beeps, through Windows, so it was heard outside the cab too
        self._toast(self.t("kit_mw_ready", n=int(mw.get("n") or 0)), "needs", "coffee", self.t("kit_microwave"), "good")
        self._log(f"Kitchen: microwave done - {mw.get('n')} portion(s)" + (" (gone bad)" if mw.get("spoiled") else ""))

    def _kit_do(self, what: str):
        nd, st, gt = self.needs, self.needs.storage, self._kit_gt()
        if what == "sleep":
            if hasattr(self, "_sleep_start"):
                self._log("Bunk: [F] Sleep - the sleep dial")
                go = lambda: (self._after_unpause if hasattr(self, "_after_unpause") else (lambda f: f()))(self._sleep_start)  # noqa: E731
                secs = 0.0 if getattr(self, "_cab_pose", None) == "bunk" else self._cab_pose_go("bunk")
                if secs and hasattr(self, "root"):
                    self.root.after(int(secs * 1000) + 400, go)      # 0.74.25.58: up into the bunk first
                else:
                    go()
            return
        if what == "sit":
            self._cab_pose_go(self.kitchen_at() or "couch")
            return
        if what == "stand":
            probe_dashboard.send_command("CABPOSE back 1.40")
            return
        if what == "eat":
            self.kit_sit_eat()
            return
        if what == "use":                                                  # 0.74.25.37: the app on the laptop
            if hasattr(self, "_screen_open"):
                self._log(f"Cab: sit and use the {self._kit_device() or 'laptop'}")
                (self._after_unpause if hasattr(self, "_after_unpause") else (lambda f: f()))(self._screen_open)
            return
        if what == "cook":
            bags = self._kit_groceries()
            if not bags or self._mw_state().get("state"):
                return
            st.remove(bags[0])
            self._mw_start("cooking", mw_secs(), PORTIONS, "home_meal")
        elif what == "heat":
            it = self._mw_heatable()
            if it is None or self._mw_state().get("state"):
                return
            bad = it.kind == "home_meal" and spoiled(it, gt)
            st.remove(it)
            self._mw_start("heating", mw_secs(heat=True), 1, it.kind, bad)
        elif what == "mw_fridge":                                          # into the fridge (no fridge: the cab)
            mw = self._mw_state()
            n, kind, put = int(mw.get("n") or 0), str(mw.get("kind") or "home_meal"), 0
            for _ in range(n):
                spot = st.find_spot(kind, only=COLD) or st.find_spot(kind)
                if spot is None:
                    break
                it = st._new(kind, *spot, 1)                               # noqa: SLF001
                if kind == "home_meal":
                    it.made = float(mw.get("made") or mw.get("done_at") or gt)
                    it.hot_until = float(mw.get("done_at") or gt) + HOT_MIN
                    it.out_since = 0.0 if it.space in COLD else gt
                put += 1
            mw["n"] = n - put
            if mw["n"] <= 0:
                self._mw_clear()
            else:
                self._mw_save()
                self._toast(self.t("kit_fridge_full"), "needs", "info", self.t("kit_microwave"), "info")
            self._log(f"Kitchen: {put} portion(s) from the microwave put away")
        elif what == "mw_throw":
            self._mw_clear()
            self._log("Kitchen: the microwave's food thrown away (gone bad)")
        else:
            return
        nd._grid_mirror()                                                  # noqa: SLF001
        nd.save(self.needs_path)
        if getattr(self, "_inv_open", False) and hasattr(self, "_inv_state"):
            self._inv_state(force=True)

    # -- the fridge: the inventory with only your hands and its shelves ----------------------------------------------
    def fridge_open(self):
        st = self.needs.storage
        if st is None or not hasattr(self, "_inv_show"):
            return
        if "fridge" not in st.spaces:                    # this cab has a fridge (its point) - the shelves too
            st.spaces.append("fridge")
        self.needs.extra_spaces = ("fridge",)
        self._inv_only = tuple(st.spaces)               # 0.74.25.39: the fridge's shelves and the rest of the cab
        self._inv_show()
        if not getattr(self, "_inv_open", False):
            self._inv_only = None
            return
        self._kit_snd("fridge_open", "fridge")
        self._kit_hum("fridge_hum", "fridge", True, 0.8)
        self._log("Fridge: open")

    def fridge_closed(self):
        """From the inventory's close (F, its button, the inventory key)."""
        if not getattr(self, "_inv_only", None):
            return
        self._inv_only = None
        self._kit_hum("fridge_hum", "fridge", False)
        self._kit_snd("fridge_close", "fridge")
        self._log("Fridge: closed")

    # -- 0.74.25.25: Settings > Debug > CAB POINTS - the maintainer marks a point by looking at it ----------------------------
    def _kit_marks_file(self):
        d = getattr(self, "data_dir", None)
        return Path(d) / "cab_marks.json" if d else None

    def _kit_marks(self) -> dict:
        if getattr(self, "_kit_marks_cache", None) is None:
            self._kit_marks_cache = {}
            f = self._kit_marks_file()
            try:
                if f is not None and f.is_file():
                    self._kit_marks_cache = dict((json.loads(f.read_text(encoding="utf-8")) or {}).get("models") or {})
            except (OSError, ValueError, TypeError):
                self._kit_marks_cache = {}
        return self._kit_marks_cache

    def _kit_mark_key(self) -> str:
        """The model this cab's marks belong to (a cab not in the file: its own key)."""
        cab = getattr(self, "cab", None) or {}
        return model_for(self._kit_data(), cab.get("key"), self._kit_interior_def()) or f"cab:{cab.get('key') or '?'}"

    def kit_mark_ask(self, kind: str) -> bool:
        if kind not in MARK_KINDS:
            return False
        self._kit_mark_kind = kind
        return probe_dashboard.send_command("KITCHEN mark")

    def kit_mark_tick(self):
        """The core's answer to KITCHEN mark: the eye and the look -> the point, saved for this cab's model."""
        session = probe_dashboard.session
        kind = getattr(self, "_kit_mark_kind", None)
        if session is None or not kind:
            return None
        with session._lock:  # noqa: SLF001
            ev = session.last_events.get("spf.kitchen_mark")
        if not ev or ev is getattr(self, "_kit_mark_seen", None):
            return None
        self._kit_mark_seen, self._kit_mark_kind = ev, None
        try:
            eye, look = [float(v) for v in ev["eye"]], [float(v) for v in ev["look"]]
        except (KeyError, TypeError, ValueError):
            return None
        at = [round(e + MARK_AHEAD * g, 3) for e, g in zip(eye, look)]
        key = self._kit_mark_key()
        marks = self._kit_marks()
        marks.setdefault(key, {})[kind] = {"at": at, "near": 1.4, "eye": [round(v, 3) for v in eye],
                                           "look": [round(v, 4) for v in look]}
        f = self._kit_marks_file()
        if f is not None:
            try:
                atomic_write_json(f, {"models": marks})
            except OSError:
                pass
        self._kit_sent = None                                              # the points again
        self._log(f"Cab points: {kind} marked for {key} at {at} (eye {eye}, look {look})")
        return kind, key, at

    def kit_marks_forget(self) -> int:
        key = self._kit_mark_key()
        n = len(self._kit_marks().pop(key, {}) or {})
        f = self._kit_marks_file()
        if f is not None:
            try:
                atomic_write_json(f, {"models": self._kit_marks()})
            except OSError:
                pass
        self._kit_sent = None
        return n

    def _kit_pick_seq(self) -> int:
        session = probe_dashboard.session
        if session is None:
            return 0
        with session._lock:  # noqa: SLF001
            return int((session.last_events.get("spf.kitchen_pick") or {}).get("seq") or 0)

    def _kit_pick_tick(self):
        """From the 50 ms key loop while a pop-up is open: what was picked."""
        menu = getattr(self, "_kit_menu", None)
        if not menu:
            return
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            ev = dict(session.last_events.get("spf.kitchen_pick") or {})
        if int(ev.get("seq") or 0) <= menu["seen"]:
            return
        self._kit_menu = None
        i = int(ev.get("i", -1))
        if 0 <= i < len(menu["opts"]):
            self._kit_do(menu["opts"][i])

    def _kit_sound(self, acts: list):
        if self.needs.config.action_sounds and hasattr(self, "announcer"):
            self.announcer.play(acts)

    # -- the inventory: eating a portion cold, a bag of groceries ---------------------------------------------------
    def kit_use_own(self, it, n: int = 1):
        """None = not a kitchen item. A portion from the inventory: hot within 30 min of the microwave, else cold."""
        if it.kind == "groceries":
            self._toast(self.t("kit_groceries_hint"), "needs", "info", self.t("kit_microwave"), "info")
            return False
        if it.kind != "home_meal":
            return None
        if spoiled(it, self._kit_gt()):                                   # 0.74.25.25: gone bad - only the bin
            self._toast(self.t("kit_gone_off"), "needs", "warning", self.t("kit_fridge"), "warn")
            return False
        hot = self._kit_gt() < (it.hot_until or 0)
        self.needs.storage.remove(it)
        self.needs.relieve("meal", 1.0 if hot else 0.6)
        self.needs._grid_mirror()                                          # noqa: SLF001
        self._kit_sound(["act_meal"])
        self._log("Kitchen: a portion eaten " + ("hot" if hot else "cold"))
        return True

    # -- the shop: groceries when the cab has a microwave -----------------------------------------------------------
    def _kit_after_shop(self, game_time):
        if self.settings.get("kitchen_on") is False or not any(p[0] == "microwave" for p in self._kit_points()):
            return
        keep = int(self.settings.get("kitchen_groceries") or 0)
        st = self.needs.storage
        if st is None or keep <= 0:
            return
        bought = 0
        while len(self._kit_groceries()) < keep and st.add("groceries", prefer_reach=False) is not None:
            bought += 1
        if bought and hasattr(self, "_ow_expense"):
            self._ow_expense("food", bought * GROCERY_CENTS, "Groceries", game_time)
            self.needs._grid_mirror()                                      # noqa: SLF001
            self.needs.save(self.needs_path)
            self._log(f"Kitchen: {bought} bag(s) of groceries bought (${bought * GROCERY_CENTS / 100:.2f})")
