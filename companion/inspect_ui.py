"""0.73.68: the pre-trip inspection on foot (the maintainer: "where you stand against the truck, an overlay, a list of what was
done and what was found - at the right places, the wheels, the lights"). The probe (inspect.hpp) builds the zones
from the wheels and ticks a zone when you stand at it for a moment (our walk-around). The app decides what each step
finds (pretrip_findings, the catalog's zones) and keeps the list.

2026-11-07: the only pre-trip (the quick walk-through and the pretrip_foot setting are gone)."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import random
import time
from pathlib import Path

from . import probe_dashboard
from .inspect_book import step_of  # noqa: F401  (the zones' steps, for callers)

ORDER = ("front", "steer", "engine", "coupling", "drive", "trailer", "trailer_tires", "rear")
# our step -> the defect catalog's zones it can find something in
ZONES = {"front": ("lights", "cab"), "steer": ("wheels_tires",), "engine": ("engine",), "coupling": ("coupling",),
         "drive": ("wheels_tires", "brakes_air"), "trailer": ("trailer",), "trailer_tires": ("wheels_tires", "brakes_air"),
         "rear": ("lights",)}
# 0.73.94 (the maintainer: "one more sound, as if it were empty - when there is a problem"): a tire that is low / leaking
# sounds hollow under the thumps; the walk's tire zones of each step (the probe's ids)
HOLLOW = ("low", "leak", "flat", "pressure")
# 0.73.97: the driver's own words on the walk (driver_voices/elevenlabs/pt_<key>_<n>.wav)
GOOD_LINE = {"front": "pt_lights_good", "rear": "pt_lights_good", "engine": "pt_engine_good",
             "coupling": "pt_coupling_good", "trailer": "pt_trailer_good"}
TIRE_ZONES = {"steer": ("steer_l", "steer_r"), "drive": ("drive_l", "drive_r"),
              "trailer_tires": ("trailer_tires_l", "trailer_tires_r")}


class InspectMixin:
    def insp_wanted(self) -> bool:
        # 2026-11-07 (the maintainer: "Scoatem pretripul vechi"): on foot is the only pre-trip - the quick walk-through and
        # the pretrip_foot / pretrip_mode choices are gone
        return getattr(self, "duty", None) is not None    # 2026-11-05: the pre-trip is Hours & Logbook's - not here

    def insp_start(self) -> bool:
        steps = "\t".join(f"{k}|{self.t('insp_' + k)}" for k in ORDER)
        secs = float(self.settings.get("insp_secs") or 2.5)
        rad = float(self.settings.get("insp_radius") or 1.8)
        # 0.73.93: the tyre thumps (tools/sounds/make_tire_thump.py) - the probe plays them through the game's sound
        from pathlib import Path
        # 2026-11-08: the folder that has the thumps (assets/needs is split between packages: res.dirs)
        probe_dashboard.send_command(f"INSPECT sound {res.find('assets', 'needs', 'insp_thump_1.wav').parent}")
        # 0.74.23.14 (probe 0.8.89): real = an action at every point (F).
        # 0.74.23.20 (probe 0.8.90, the maintainer: "both at the same time, not selectable from the app - walk past and look
        # that way 1-2 s = easy; stop and thump = real"): "both" - the probe says per zone how it was checked
        mode = "both"
        if not probe_dashboard.send_command(f"INSPECT start {secs:.1f} {rad:.1f} {mode} {self.insp_key_label()}\t{steps}"):
            return False
        self._insp = {"seen": self._insp_event().get("seq") or 0, "steps": list(ORDER), "done": set(), "found": [],
                      "until": time.monotonic() + 3 * 3600}
        if getattr(self, "_insp_auto_started", False):
            self._insp_auto_started = False
            hint = self.t("insp_auto", k=self.insp_key_label())
        else:
            hint = self.t("insp_hint")
        self._toast(hint, "road", "check", self.t("pretrip_title"), "info")
        return True

    def insp_key(self) -> str:
        """0.74.23.14: the check key when not on our legs; our own walk always uses F. 0.74.23.15 (the maintainer: "the same
        key, F"): F by default - it is only listened to, never taken."""
        k = str(self.settings.get("insp_key") or "f").strip().lower()
        return k or "f"

    def insp_key_label(self) -> str:
        return "F" if getattr(self, "_walking", False) else self.insp_key().upper()

    def insp_key_live(self) -> bool:
        """The check key is listened to only while a real pre-trip runs off our legs."""
        return bool(getattr(self, "_insp", None)) and not getattr(self, "_walking", False)

    def insp_key_event(self, down: bool):
        if down != getattr(self, "_insp_key_down", False):
            self._insp_key_down = down
            probe_dashboard.send_command(f"INSPECT key {1 if down else 0}")

    def insp_auto_tick(self):
        """0.74.23.14 (the maintainer: "you get near the wheel, a hint, you thump it - without the pre-trip key"): out at the
        stopped truck with no pre-trip today, the pre-trip starts by itself. Once a second."""
        now = time.monotonic()
        if now - getattr(self, "_insp_auto_at", 0.0) < 1.0:
            return
        self._insp_auto_at = now
        self._tw_tick()                                   # 0.74.25: the Tire Wear plugin's blowouts
        self._insp_prompt_tick()
        if getattr(self, "_insp", None):
            self._insp_clip_tick()
        if self.settings.get("insp_auto_start") is False or getattr(self, "_pretrip", None) or getattr(self, "_insp", None):
            return
        if (not self.insp_wanted() or not hasattr(self, "_pretrip_start") or not self.duty.config.enabled
                or not self.duty.config.pretrip_enabled):       # 2026-11-05: no Hours & Logbook, no pre-trip
            return
        out = getattr(self, "_walking", False)
        if not out:
            self._insp_auto_out = False
            return
        if getattr(self, "_insp_auto_out", False):
            return                                        # once per time out (a stop / abort is not retried at once)
        self._insp_auto_out = True
        d = probe_dashboard.telemetry()
        sp = d.get("truck.speed")
        # 0.74.25: every time out - the book says what still counts (all of it: the diagram only, no pre-trip)
        if isinstance(sp, (int, float)) and abs(sp) > 0.5:
            return
        self._log("Pre-trip: out at the truck - it starts by itself (no key)")
        self._insp_auto_started = True
        self._pretrip_start()

    def _insp_last(self, name: str) -> dict:
        return probe_dashboard.core_event(f"spf.{name}")

    def _insp_clip_tick(self):
        """2026-11-09: the picture clipboard - what is on the sheet (the core's inspect_clip) printed by clip_form, the light."""
        ev = self._insp_last("inspect_clip")
        seq = ev.get("seq")
        if seq is not None and seq != getattr(self, "_clip_seq", None) and isinstance(ev.get("rows"), list):
            self._clip_seq = seq
            from . import clip_form
            rows = [{"label": r[0], "state": r[1], "note": r[2]} for r in ev["rows"] if isinstance(r, list) and len(r) == 3]
            d = probe_dashboard.telemetry()
            gt = d.get("game.time")
            when = ""
            if isinstance(gt, (int, float)):
                when = f"{('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[int(gt // 1440) % 7]} {int(gt % 1440 // 60):02d}:{int(gt % 60):02d}"
            folder = Path(self.data_dir) / "clip"
            out = folder / f"form_{seq % 4}.png"      # a few names in turn: the core may still hold the last one
            try:
                if clip_form.render(rows, out, str(d.get("truck.name") or ""), when):
                    probe_dashboard.send_command(f"INSPECT clip {res.find('assets', 'needs', 'insp_clip_skin.png').parent}")
                    probe_dashboard.send_command(f"INSPECT form {out}")
            except Exception as e:  # noqa: BLE001 - the drawn clipboard stays
                self._log(f"Clipboard picture: {type(e).__name__}: {e}")
        now = time.monotonic()
        if now - getattr(self, "_clip_light_at", -99.0) >= 5.0:
            self._clip_light_at = now
            from . import clip_form
            d = probe_dashboard.telemetry()
            a = clip_form.ambient(d.get("game.time"), d.get("world.weather_bad") == 1)
            if abs(a - getattr(self, "_clip_light", -1.0)) > 0.01:
                self._clip_light = a
                probe_dashboard.send_command(f"INSPECT light {a:.2f}")

    def pretrip_wheel_open(self) -> bool:
        return bool(getattr(self, "_insp_wheel_prompt", False))

    def pretrip_wheel_press(self):
        """2026-11-09: (F) at the left front wheel; 2026-11-10: at the truck's nose (core walk_frame.hpp)."""
        self._insp_wheel_prompt = False
        probe_dashboard.send_command("PROMPT clear")
        if hasattr(self, "_pretrip_start"):
            self._log("Pre-trip: started at the front of the truck")
            self._pretrip_start()

    def _insp_prompt_tick(self):
        """2026-11-08 (the maintainer: "de fiecare data cand cobor din camion apare clipboard chiar daca e facut chiar daca nu. vreau
        un prompt pentru a incepe actiunea de Pre-Trip"); 2026-11-09 ("un trigger cand esti langa roata stanga fata, sa avem
        prompt-ul de (F) to start precheck"): nothing opens by itself; with no pre-trip today, at that wheel: (F)."""
        if self.settings.get("insp_auto_start") is not False:
            return
        now = time.monotonic()
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        due = (getattr(self, "_walking", False) and not getattr(self, "_foot_holding", False) and not getattr(self, "_pretrip", None) and not getattr(self, "_insp", None)
               and self.insp_wanted() and hasattr(self, "_pretrip_start") and self.duty.config.enabled
               and self.duty.config.pretrip_enabled and not self.duty.pretrip_today(gt)
               and self._insp_last("pt_wheel").get("at") == 1)
        at_wheel = getattr(self, "_walking", False) and self._insp_last("pt_wheel").get("at") == 1
        if at_wheel and not due and not getattr(self, "_insp_wheel_why_logged", False):
            # 2026-11-09 (the maintainer: "nu porneste de la roata stanga fata"): at the wheel with no prompt - say why, once a walk
            self._insp_wheel_why_logged = True
            why = ("holding the nozzle" if getattr(self, "_foot_holding", False) else
                   "a pre-trip is running" if getattr(self, "_pretrip", None) or getattr(self, "_insp", None) else
                   "no Hours & Logbook / pre-trip off" if not (self.insp_wanted() and hasattr(self, "_pretrip_start")
                                                               and self.duty.config.enabled and self.duty.config.pretrip_enabled) else
                   "a pre-trip was already done in the last 14 game hours" if self.duty.pretrip_today(gt) else "unknown")
            self._log(f"Pre-trip: at the front of the truck, no prompt - {why}")
        if not getattr(self, "_walking", False):
            self._insp_wheel_why_logged = False
        if due and not getattr(self, "_insp_wheel_prompt", False):
            self._log("Pre-trip: at the front of the truck - (F) offered")
        if not due:
            if getattr(self, "_insp_wheel_prompt", False):
                self._insp_wheel_prompt = False
                probe_dashboard.send_command("PROMPT clear")
            return
        if not getattr(self, "_insp_wheel_prompt", False) or now - getattr(self, "_insp_prompt_at", -99.0) >= 8.0:
            self._insp_prompt_at, self._insp_wheel_prompt = now, True
            probe_dashboard.send_command(f"PROMPT F\t{self.t('insp_prompt')}\t10")

    def _insp_event(self) -> dict:
        return probe_dashboard.core_event("spf.inspect")

    def _insp_tick(self):
        st = getattr(self, "_insp", None)
        if not st:
            return
        ev = self._insp_event()
        seq = ev.get("seq") or 0
        if seq == st["seen"]:
            return
        st["seen"] = seq
        if "started" in ev:
            st["steps"] = [s for s in ev["started"] if s in ORDER] or st["steps"]
            st["zones"] = [str(z) for z in ev.get("zones") or []]
            st["trl"] = str(ev.get("trl") or "")
            self._log("Pre-trip on foot: " + ", ".join(st["steps"]))
            self._tw_apply(ev)                           # 0.74.25: the Tire Wear plugin's blown tyres -> red
            if hasattr(self, "flat_on_started"):
                self.flat_on_started(ev)                 # 0.74.25.22: the flat wheel sounds hollow there
            if self._book_send(st):
                return                                   # 0.74.25: everything still counts - only the diagram
            self._insp_preroll(st)
            pending = getattr(self, "data_dir", None) is not None and bool(self._spare().pending)
            self._pt_say("pt_service_reminder" if pending and random.random() < 0.5 else "pt_start")
        elif "stop" in ev:
            if st["done"] and ev.get("stop") == "moved":
                self._insp_partial()                     # 0.74.23.14: what was checked stays checked
            else:
                self._insp_abort(str(ev["stop"]))
        elif ev.get("zone"):
            zone, step = str(ev.get("zone")), str(ev.get("step"))
            if ev.get("easy"):                                           # 0.74.23.20: looked at it, walking past
                st.setdefault("easy", set()).add(step)
            n_found = len(st["found"])
            self._book_mark(st, zone, False, how="easy" if ev.get("easy") else "real")   # 0.74.25: seen, now
            if step in TIRE_ZONES:                                       # every tire, as you finish it
                # 0.74.21 / probe 0.8.70: a zone per axle ("drive_l2") - the probe says which one was the low tyre
                bad = bool(ev["bad"]) if "bad" in ev else zone in st.get("bad", set())
                if bad and ev.get("easy") and step in st.get("miss", set()):
                    bad = False                                          # a glance did not see it
                self._pt_say("pt_tire_bad" if bad else "pt_inner_good" if ev.get("dual") else "pt_tire_good")
            if ev.get("step_done"):
                missed = step in st.get("miss", set()) and step in st.get("easy", set())
                pre = None if missed else (st.get("pre") or {}).get(step)
                if step not in TIRE_ZONES:
                    self._pt_say("pt_found" if pre is not None else GOOD_LINE.get(step, ""))
                elif pre is not None and not st.get("bad", set()) & set(TIRE_ZONES[step]):
                    self._pt_say("pt_found")                             # e.g. the brakes / air at the drive axle
                self.insp_step(step, "walked")
            if len(st["found"]) > n_found:                               # found there: that point is red
                f = self._ptf()
                d = next((o for o in f.open if o.id == st["found"][-1]), None)
                self._book_mark(st, zone, True, note=d.text if d else "", how="easy" if ev.get("easy") else "real")
                if d is not None and f.on_site(d):
                    self.ptf_fix_offer(d, zone)
            elif step in TIRE_ZONES and (bool(ev.get("bad")) or zone in st.get("bad", set())) \
                    and not (ev.get("easy") and step in st.get("miss", set())):
                self._book_mark(st, zone, True, note=self.t("insp_" + step))   # the hollow tyre
            if hasattr(self, "flat_on_zone"):
                self.flat_on_zone(zone)                       # 0.74.25.22: at the flat wheel - [F] the spare on
            if ev.get("all"):
                self._insp_finish()

    # -- 0.74.25.10: a defect the driver fixes there and then - [F] at that point ------------------------------------
    FIX_SECS = 25

    def ptf_fix_offer(self, d, zone: str = ""):
        f = self._ptf()
        self._ptf_fix = (time.monotonic() + self.FIX_SECS, d.id, zone)
        probe_dashboard.send_command(f"PROMPT F\t{f.action(d)}\t{self.FIX_SECS}")
        self._log(f"Pre-trip: {d.id} can be fixed here - [F] {f.action(d)}")

    def ptf_fix_open(self) -> bool:
        fx = getattr(self, "_ptf_fix", None)
        return bool(fx) and time.monotonic() < fx[0] and any(o.id == fx[1] for o in self._ptf().open)

    def ptf_fix_press(self):
        fx, self._ptf_fix = getattr(self, "_ptf_fix", None), None
        probe_dashboard.send_command("PROMPT clear")
        if not fx:
            return
        done = self.ptf_repair([fx[1]])
        st = getattr(self, "_insp", None)
        if done and st is not None:
            st["found"] = [i for i in st["found"] if i != fx[1]]
        if done and fx[2]:
            self.insp_reopen(fx[2])                                       # fixed: that point wants a new look

    def insp_reopen(self, zone: str, why: str = "repaired"):
        """0.74.25.53 (the maintainer 2026-11-01: "I changed the flat tyre, but it stayed in the report with problems - it should
        reset on that wheel / element, and let me check it again"): repaired at a point - on the clipboard that point and
        its step are open again (the core forgets the hollow tyre and the step's verdict), what the walk had decided for
        that step is gone (it was repaired), and the book's record there no longer counts: a new look makes it green."""
        if not zone:
            return
        probe_dashboard.send_command(f"INSPECT reset {zone}")
        st = getattr(self, "_insp", None)
        if isinstance(st, dict):
            step = step_of(zone)
            st.setdefault("bad", set()).discard(zone)
            st["done"].discard(step)
            if isinstance(st.get("pre"), dict) and step in st["pre"]:
                st["pre"][step] = None
        book = self.insp_book()
        if book.void(self._book_vid(), [zone], why=why):
            try:
                book.save(self._book_path())
            except OSError as e:
                self._log(f"Inspection book: not saved ({e})")
        self._log(f"Inspection: {zone} {why} - open again, check it once more")

    # -- 0.74.25: the inspection book (inspect_book.py) - every point keeps its own check and TTL -----------------
    def insp_book(self):
        if getattr(self, "_book", None) is None:
            from .inspect_book import Book
            self._book = Book.load(self._book_path())
        return self._book

    def _book_path(self):
        from pathlib import Path
        return Path(getattr(self, "data_dir", None) or ".") / "inspect_book.json"

    def _book_vid(self) -> str:
        from .maintenance import vehicle_id
        cab = getattr(self, "cab", None) or {}
        lg = getattr(self, "ledger", None)
        plate = (getattr(self, "_fleet", None) or {}).get("player_truck")
        return vehicle_id(lg.profile if lg is not None else None, plate, cab.get("model"))

    def _book_ttl(self) -> dict:
        from .inspect_book import TTL_H
        return {g: self.settings.get("insp_ttl_" + g) or h for g, h in TTL_H.items()}

    def _book_now(self):
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        return gt if isinstance(gt, (int, float)) else None

    def _book_send(self, st: dict) -> bool:
        """What the book says of each zone, to the core's diagram; the steps that still count are not drawn again.
        True = every point still counts: no pre-trip to do, the diagram only (the duty status goes back)."""
        now = self._book_now()
        zones = st.get("zones") or []
        if now is None or not zones:
            return False
        book, vid, ttl, trl = self.insp_book(), self._book_vid(), self._book_ttl(), st.get("trl") or ""
        code = {"ok": 1, "found": 2, "void": 3}
        for z in zones:
            state, left, _r = book.state(vid, z, now, trl, ttl)
            if state in code:
                probe_dashboard.send_command(f"INSPECT have {z}\t{code[state]}\t{left:.0f}")
        st["valid"] = book.valid_steps(vid, zones, now, trl, ttl)
        open_z = [z for z in zones if book.state(vid, z, now, trl, ttl)[0] not in ("ok", "found")]
        self._log(f"Inspection book: {len(zones) - len(open_z)}/{len(zones)} points still count"
                  + (f"; to check: {', '.join(open_z)}" if open_z else ""))
        if open_z:
            return False
        p = getattr(self, "_pretrip", None)
        if p and p.get("foot") and not p.get("done"):
            self._pretrip = None                          # nothing to do: no pre-trip, no duty change
            self.duty.manual = p["before"]
        return True

    def _book_mark(self, st: dict, zone: str, found: bool, note: str = "", how: str = "real"):
        now = self._book_now()
        if now is None:
            return
        book = self.insp_book()
        book.mark(self._book_vid(), zone, now, found, note, how, st.get("trl") or "")
        try:
            book.save(self._book_path())
        except OSError as e:
            self._log(f"Inspection book: not saved ({e})")

    def book_road_hit(self, kind: str, why: str):
        """A change on the road the driver notices (the tyres' wear jumped: a hit, a blowout): those points must be
        looked at again - he does not know which tyre."""
        from .inspect_book import TIRE_PREFIX
        prefix = {"truck_tires": ("steer_", "drive_"), "trailer_tires": ("trailer_tires_",)}.get(kind, TIRE_PREFIX)
        out = self.insp_book().void(self._book_vid(), prefix=prefix, why=why)
        if out:
            self.insp_book().save(self._book_path())
            self._log(f"Inspection book: {why} - to check again: {', '.join(out)}")
        return out

    # -- 0.74.25: ETS2 & ATS Tire Wear (MIT, its own SDK plugin) - its blowouts into the book (tire_wear_bridge) ----
    def _tw_watcher(self):
        if getattr(self, "_tw", None) is None:
            from . import tire_wear_bridge as tw
            pdir = self.settings.get("probe_dir")
            plugins = Path(pdir).parents[1] if pdir else None
            if not tw.installed(plugins):
                return None
            self._tw = tw.Watcher(tw.tire_wear_dir() / "blowout_state.txt")
            self._log("Tire Wear plugin found: its blowouts go into the inspection book")
        return self._tw

    def _tw_tick(self):
        """Once a second: what blew / was repaired since (the plugin's own state file)."""
        now = time.monotonic()
        if now - getattr(self, "_tw_at", -99.0) < 5.0:
            return
        self._tw_at = now
        w = self._tw_watcher()
        if w is None:
            return
        new, gone = w.poll()
        for unit, key, wheel in new:
            self._log(f"Tire Wear: {unit} tyre blew (wheel {wheel}, {key}) - red in the inspection book at the next stop")
        if gone:
            self._log("Tire Wear: repaired - " + ", ".join(f"{u} wheel {wh}" for u, _k, wh in gone))
            from .tire_wear_bridge import zone_of
            maps = getattr(self, "_tw_maps", None)
            zones = [zone_of(u, wh, *maps) for u, _k, wh in gone] if maps else None
            out = self.insp_book().after_repair(self._book_vid(), [z for z in zones if z] if zones else None)
            if out:
                self.insp_book().save(self._book_path())

    def _tw_apply(self, ev: dict):
        """At the truck: every tyre the plugin has as blown is red in the book (the driver felt it go)."""
        w = self._tw_watcher()
        wmap, tmap = ev.get("wmap") or [], ev.get("tmap") or []
        self._tw_maps = (wmap, tmap)
        if w is None or not w.blown:
            return
        from .tire_wear_bridge import zone_of
        now = self._book_now()
        if now is None:
            return
        book, vid, changed = self.insp_book(), self._book_vid(), False
        for (unit, _key), (wheel, _wear) in w.blown.items():
            z = zone_of(unit, wheel, wmap, tmap)
            if not z:
                continue
            r = (book.trucks.get(vid) or {}).get(z) or {}
            if r.get("res") != "found":
                book.found(vid, z, now, self.t("insp_tw_blown"), str(ev.get("trl") or ""))
                changed = True
        if changed:
            book.save(self._book_path())

    def book_repaired(self, prefix: tuple = ()):
        book, vid = self.insp_book(), self._book_vid()
        zones = [z for z in (book.trucks.get(vid) or {}) if z.startswith(prefix)] if prefix else None
        out = book.after_repair(vid, zones)
        if out:
            self.insp_book().save(self._book_path())
            self._log("Inspection book: repaired - to look at again: " + ", ".join(out))

    def _insp_preroll(self, st: dict):
        """0.73.94: what each step will find is decided when the walk starts (on a copy - nothing is kept if the walk is
        given up), so a low tire already sounds hollow under the thumps; insp_step only makes it real."""
        import copy
        f, cfg = self._ptf(), self._ptf_cfg()
        dry = copy.deepcopy(f)
        n = max(1, len(st["steps"]))
        per = 100 * (1 - (1 - min(99.0, cfg.chance_pct) / 100) ** (1 / n))    # about chance_pct for the whole walk
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        rng = random.Random()
        st["pre"] = {}
        for step in st["steps"]:
            if step in st.get("valid", set()):
                st["pre"][step] = None                    # 0.74.25: seen within its TTL - nothing new drawn there
                continue
            d = dry.roll_zone(rng, cfg, ZONES.get(step, ()), per, gt, self.lang)
            st["pre"][step] = d
            # 0.74.23.14: walked past it - it slips by. 0.74.23.20: decided for every step up front, it counts only
            # if the step is then checked with a glance (the probe's "easy" zones), never with the real check
            if d is not None and rng.random() * 100 < self._insp_miss_pct():
                st.setdefault("miss", set()).add(step)
            slug = str(((f.catalog.get(d.id) or {}).get("slug") or "")) if d else ""
            if d and step in TIRE_ZONES and any(w in slug for w in HOLLOW):
                zone = rng.choice(TIRE_ZONES[step])
                if "steer" in slug and step == "steer" or "steer" not in slug:
                    probe_dashboard.send_command(f"INSPECT bad {zone}")
                    st.setdefault("bad", set()).add(zone)

    def insp_step(self, step: str, why: str):
        """One step checked (walked to its zones): what it finds, on the overlay and the list."""
        st = getattr(self, "_insp", None)
        if not st or step not in st["steps"] or step in st["done"]:
            return
        st["done"].add(step)
        f = self._ptf()
        cfg = self._ptf_cfg()
        n = max(1, len(st["steps"]))
        per = 100 * (1 - (1 - min(99.0, cfg.chance_pct) / 100) ** (1 / n))    # about chance_pct for the whole walk
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        if step in (st.get("pre") or {}):
            d = st["pre"][step]
            if d is not None and all(o.id != d.id for o in f.open):
                f.open.append(d)
            # 0.74.23.14: the easy pre-check (walked past) may miss it - on the truck, not seen
            if d is not None and why == "walked" and step in st.get("miss", set()) and step in st.get("easy", set()):
                d.hidden = True
                f.save(self._ptf_path)
                probe_dashboard.send_command(f"INSPECT note {step}\t0\t{self.t('insp_ok', s=self.t('insp_' + step))}")
                self._log(f"Pre-trip on foot: {step} - easy check MISSED {d.id} {d.text}")
                return
        else:
            d = f.roll_zone(random.Random(), cfg, ZONES.get(step, ()), per, gt, self.lang)
        if d is not None and self._spare_swap(f, d):                       # 0.73.95: the spare goes on
            probe_dashboard.send_command(f"INSPECT note {step}\t1\t{d.text.replace(chr(9), ' ')[:60]}")
            self._log(f"Pre-trip on foot: {step} found {d.id} {d.text} - the spare went on ({why})")
        elif d is None:
            probe_dashboard.send_command(f"INSPECT note {step}\t0\t{self.t('insp_ok', s=self.t('insp_' + step))}")
            self._log(f"Pre-trip on foot: {step} OK ({why})")
        else:
            f.save(self._ptf_path)
            st["found"].append(d.id)
            probe_dashboard.send_command(f"INSPECT note {step}\t1\t{d.text.replace(chr(9), ' ')[:60]}")
            self._log(f"Pre-trip on foot: {step} found {d.id} {d.text} ({why})")
        if why != "walked" and set(st["steps"]) <= st["done"]:
            self._insp_finish()

    def _insp_finish(self):
        st, self._insp = getattr(self, "_insp", None), None
        p = self._pretrip
        if not st or not p or not p.get("foot") or p.get("done"):
            return
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        t0 = p.get("game_t0")
        walked = int(gt - t0) if isinstance(gt, (int, float)) and isinstance(t0, (int, float)) else 0
        p["minutes"] = max(0, int(p["minutes"]) - max(0, walked))       # the clock moves only for what was not walked
        self.root.after(4000, lambda: probe_dashboard.send_command("INSPECT stop"))
        self._pt_say("pt_all_issues" if st["found"] or st.get("spared") else "pt_all_good")
        if hasattr(self, "_pretrip_finish"):               # the pre-trip's duty side (Hours & Logbook)
            self._pretrip_finish()
        if st["found"]:
            f = self._ptf()
            cfg = self._ptf_cfg()
            self._ptf_offer = (time.monotonic() + cfg.confirm_s, list(st["found"]))
            if hasattr(self, "_ptf_prompt"):
                self._ptf_prompt(f, [d for d in f.open if d.id in st["found"]], cfg.confirm_s)
            key = self._ptf_key()
            for d in f.open:
                if d.id in st["found"]:
                    body = d.text + " " + self.t("ptf_offer", b=f.button(d, self.lang), k=key)
                    if f.critical(d):
                        body += " " + self.t("ptf_critical")
                    self._toast(body, "road", "warn", self.t("pretrip_title"), "bad")
            self.feature_status("pt_findings", self.ptf_status())

    def _insp_miss_pct(self) -> float:
        v = self.settings.get("insp_easy_miss")
        try:
            return max(0.0, min(90.0, float(35 if v is None else v)))
        except (TypeError, ValueError):
            return 35.0

    def _insp_partial(self):
        """0.74.23.14: the truck left with some points checked: those count; the others were not looked at - what they
        had is on the truck, hidden (an inspection on the road may still find it)."""
        st = getattr(self, "_insp", None)
        if not st:
            return
        f = self._ptf()
        missed = []
        for step in st["steps"]:
            d = (st.get("pre") or {}).get(step)
            if step in st["done"] or d is None or any(o.id == d.id for o in f.open):
                continue
            d.hidden = True
            f.open.append(d)
            missed.append(f"{step}:{d.id}")
        if missed:
            f.save(self._ptf_path)
        if getattr(self, "_pretrip", None):
            self._pretrip["minutes"] = 0                  # rolling already: the clock is not moved
        n, k = len(st["steps"]), len(st["done"])
        self._log(f"Pre-trip on foot: left with {k}/{n} checked; not checked, on the truck unseen: {', '.join(missed) or '-'}")
        self._toast(self.t("insp_partial", d=k, n=n), "road", "warn", self.t("pretrip_title"), "warn")
        self._insp_finish()

    def insp_close(self):
        """0.73.76: the pre-trip key again while the list is open: the list goes, the inspection is not counted."""
        probe_dashboard.send_command("INSPECT stop")
        self._insp_abort("closed with the key")

    def _insp_abort(self, why: str):
        self._insp = None
        p = self._pretrip
        self._log(f"Pre-trip on foot stopped: {why}")
        if p and p.get("foot") and not p.get("done"):
            self._pretrip = None
            self.duty.manual = p["before"]
            self._toast(self.t("pretrip_abort"), "road", "warn", self.t("pretrip_title"), "warn")

    # -- 0.73.95: a bad tire -> the spare (spare_tire.py) -------------------------------------------------------------
    def _spare_cfg(self):
        from .spare_tire import SpareConfig
        s, d = self.settings, SpareConfig()
        keys = {"spare_on": "enabled", "spare_min": "swap_min", "spare_max": "swap_max", "spare_cost_min": "cost_min",
                "spare_cost_max": "cost_max", "spare_service_only": "service_only"}
        return SpareConfig(**{f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in keys.items()}).clean()

    def _spare(self):
        if not hasattr(self, "_spare_obj"):
            from .spare_tire import SpareBook
            self._spare_path = self.data_dir / "pending_repairs.json"
            self._spare_obj = SpareBook.load(self._spare_path)
        return self._spare_obj

    def _spare_swap(self, f, d) -> bool:
        """A tire defect found on foot: the spare goes on instead of an open defect. False = not a tire / switched off."""
        from .spare_tire import TIRE_ZONE
        cfg = self._spare_cfg()
        if not cfg.enabled or (f.catalog.get(d.id) or {}).get("zone") != TIRE_ZONE:
            return False
        f.open = [o for o in f.open if o.id != d.id]                    # the spare is on: no open defect
        f.save(self._ptf_path)
        self._spare_apply(cfg, d.id, d.text, d.cost)
        return True

    def _spare_apply(self, cfg, did: str, text: str, cost):
        """The spare goes on: the clock skips, the old tire waits for a service (also Debug > Road & grip)."""
        book = self._spare()
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        minutes, msg = book.swap(random.Random(), cfg, did, text, cost, gt)
        if not cfg.service_only:                                         # paid at once, no service needed
            for p in book.settle():
                if p.cost and hasattr(self, "_ow_expense"):
                    self._ow_expense("misc", p.cost * 100, f"Tire repair: {p.text}", gt)
        book.save(self._spare_path)
        self._pt_say("pt_spare_start")
        if isinstance(getattr(self, "_insp", None), dict):
            self._insp["spared"] = True
        try:                                                             # after the black fade of the skip
            self.root.after(3500, lambda: self._pt_say("pt_spare_done"))
        except Exception:  # noqa: BLE001 - tests without Tk
            pass
        if minutes and hasattr(probe_dashboard, "skip_screen"):            # 0.80.0: the waiting screen
            probe_dashboard.skip_screen("repair", self.t("spare_title"), msg, minutes, picture="wait_tyre")
            probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 9000)
        if minutes and not probe_dashboard.send_command(f"SKIP {minutes}"):
            self._log("Spare tire: the clock could not be moved (no Trucker Life Core)")
        self._toast(msg, "road", "warn", self.t("spare_title"), "warn")
        self._log(f"Spare tire: {did} {text} - {minutes} min, old tire pending ${book.total()}")
        if hasattr(self, "feature_status"):
            self.feature_status("spare_tire", self.spare_status())

    def _spare_tick(self, d: dict):
        """Pending tire repairs are paid when the game repairs the truck (= you were in a service)."""
        from .ui_state import PARTS
        wear = {k: d.get(k) for k in PARTS if isinstance(d.get(k), (int, float))}
        before, self._spare_wear = getattr(self, "_spare_wear", None), wear
        if before and isinstance(d.get("truck.speed"), (int, float)) and abs(d["truck.speed"]) > 2:
            # 0.74.25: the tyres' wear jumped while driving (a hit, a blowout): felt - those points want a new look
            for key, kind in (("truck.wear.wheels", "truck_tires"), ("trailer.wear.wheels", "trailer_tires")):
                if key in wear and key in before and wear[key] - before[key] >= 0.02:
                    self.book_road_hit(kind, "the tyres took a hit")
        sp = d.get("truck.speed")
        if before and isinstance(sp, (int, float)) and abs(sp) <= 0.5:
            # 0.74.25.4: the game's own repair (a service: the tyres' wear went down standing still) - a red tyre
            # there wants a new look, as after our own repair
            for key, prefix in (("truck.wear.wheels", ("steer_", "drive_")), ("trailer.wear.wheels", ("trailer_tires_",))):
                if key in wear and key in before and before[key] - wear[key] >= 0.01:
                    self.book_repaired(prefix)
                    if hasattr(self, "flat_end"):
                        self.flat_end("a service")            # 0.74.25.22: the shop fixed the flat too
        if not before or not self._spare().pending:
            return
        from .spare_tire import repaired_at_service
        if repaired_at_service(before, wear, d.get("truck.speed")):
            self.spare_settle("service")

    def spare_settle(self, why: str) -> int:
        """The old tires repaired (at a service, or the button): the money to the ledger. Returns the dollars."""
        book = self._spare()
        done = book.settle()
        if not done:
            return 0
        book.save(self._spare_path)
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        cost = sum(p.cost for p in done)
        for p in done:
            if p.cost and hasattr(self, "_ow_expense"):
                self._ow_expense("misc", p.cost * 100, f"Tire repair at a service: {p.text}", gt)
        self._toast(self.t("spare_paid", n=len(done), c=cost), "road", "check", self.t("spare_title"), "good")
        self._log(f"Spare tire: {len(done)} old tire(s) repaired ({why}) - ${cost}")
        if hasattr(self, "feature_status"):
            self.feature_status("spare_tire", self.spare_status())
        return cost

    def spare_status(self) -> str:
        book = self._spare()
        if not book.pending:
            return self.t("spare_none")
        return self.t("spare_pending", n=len(book.pending), c=book.total())

    def _pt_say(self, key: str):
        """0.73.97: one of the driver's pre-trip lines (silent until the pack has it; Settings switch pt_voice)."""
        if key and self.settings.get("pt_voice") is not False and getattr(self, "announcer", None) is not None:
            self.announcer.play([key])
