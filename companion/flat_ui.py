"""0.74.25.22: flat tyres on the road - the app's side (the model: flat_tyre.py).

While driving (single player), the distance rolls the chance (Settings > FLAT TYRES). A flat:
* the core picks the wheel of that unit and lowers the simulation's own radius - a blowout at once (with the pop at that
  wheel), a slow leak over a few game minutes; the rolling thump loops at the wheel, its pitch following the speed;
* the steering pulls toward that side (FX bias, the official input SDK), more for a steer tyre;
* the driver notices: a message, and that unit's tyres want a new look in the inspection book;
* out at the truck, the walk-around maps the wheel to its point: the tyre sounds hollow there, and at that point
  "[F] Change the tyre" puts the spare on (spare_tire.py: the black fade, the clock skips, the old tyre waits for a
  service) - the radius back, the sound and the pull gone.
0.74.25.23: a hard hit can give one too (_flat_hit, flat_tyre.impact): the harder, the likelier, and the likelier it
pops at once - never every time.
The flat survives a game restart (flat_tyre.json): the radius, the loop and the pull are sent again now and then.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import random
import time
from pathlib import Path

from . import probe_dashboard
from .flat_tyre import IMPACT_GAP_S, Flat, FlatConfig, impact, roll, severity

FIX_SECS = 30
SOUNDS = res.find("assets", "sounds", "cab", "tyre")
LOOP_K = 0.0628          # pitch per m/s: 1 / (2 pi x 0.507 m x the recording's 5 thumps a second)


class FlatMixin:
    def _flat_cfg(self) -> FlatConfig:
        s, d = self.settings, FlatConfig()
        keys = {"flat_on": "enabled", "flat_per_1000km": "per_1000km", "flat_blowout_pct": "blowout_pct",
                "flat_trailer_pct": "trailer_pct", "flat_leak_min": "leak_min", "flat_leak_max": "leak_max",
                "flat_pull_pct": "pull_pct", "flat_sound": "sound", "flat_impact_on": "impact_on",
                "flat_impact_pct": "impact_pct", "flat_impact_blow_pct": "impact_blow_pct",
                "flat_drag_pct": "drag_pct", "flat_blowout_mph": "blowout_mph"}
        return FlatConfig(**{f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in keys.items()}).clean()

    def _flat_file(self) -> Path:
        return self.data_dir / "flat_tyre.json"

    def flat_state(self) -> Flat | None:
        if not hasattr(self, "_flat"):
            try:
                self._flat = Flat.from_dict(json.loads(self._flat_file().read_text(encoding="utf-8")) or {})
            except (OSError, ValueError, TypeError, AttributeError):
                self._flat = None
        return self._flat

    def _flat_save(self):
        try:
            p = self._flat_file()
            if self._flat is None:
                p.unlink(missing_ok=True)
            else:
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._flat.to_dict()), encoding="utf-8")
                tmp.replace(p)
        except OSError:
            pass

    # -- 2026-11-07 (LAB): the sync with our Tyre wear build (tyre_sync.py) - its shredded tyre on our flat's wheel ---
    def _tyre_sync_dir(self):
        from .tyre_sync import game_dir
        return game_dir() / "TireWear"

    def _tyre_sync_on(self) -> bool:
        """The LAB switch on AND our Tyre wear build there (its tl_caps.txt) - the INI follows the switch."""
        from .release_scope import lab_value
        from .tyre_sync import caps
        want = bool(lab_value(self.settings, "s.tyre_sync", self.settings.get("tyre_sync")))
        if "tyre_request" not in caps(self._tyre_sync_dir()):
            return False
        if getattr(self, "_tyre_ini_on", None) is not want:
            self._tyre_ini_on = want
            from pathlib import Path
            from .tyre_sync import SYNC_OFF, SYNC_ON, ini_path, ini_set
            pdir = self.settings.get("probe_dir")
            path = ini_path(Path(pdir).parents[1] if pdir else None, self._tyre_sync_dir())
            if ini_set(path, SYNC_ON if want else SYNC_OFF):
                self._log(f"Tyre sync: Tyre wear's own blowouts / effect {'off' if want else 'back on'} in {path}"
                          " (from the next game start)")
        return want

    def _tyre_sync_ask(self, action: str, fl):
        if fl is None or fl.wheel < 0 or not self._tyre_sync_on():
            return
        from .tyre_sync import request
        if request(self._tyre_sync_dir(), action, fl.unit, fl.wheel):
            self._log(f"Tyre sync: asked Tyre wear '{action} {fl.unit} {fl.wheel}'")

    # -- the tick (from the telemetry poll) ---------------------------------------------------------------------------
    def _flat_tick(self, d: dict):
        now = time.monotonic()
        if now - getattr(self, "_flat_at", 0.0) < 0.5:
            return
        self._flat_at = now
        cfg = self._flat_cfg()
        fl = self.flat_state()
        self._flat_results()
        sp, odo, gt = d.get("truck.speed"), d.get("truck.odometer"), d.get("game.time")
        moving = isinstance(sp, (int, float)) and abs(sp) > 8 and not d.get("game.paused")
        hit = self._flat_hit(d, cfg, sp)
        if fl is None and hit is not None:
            unit, sev, why = hit
            f = impact(random.Random(), cfg, unit, sev, gt)
            self._log(f"Flat tyre: a hit ({why}, severity {sev:.2f}) - " + (f"a {f.kind} on the {f.unit}" if f else "the tyre held"))
            if f is not None:
                self.flat_begin(f)
                return
        if fl is None:
            last, self._flat_odo = getattr(self, "_flat_odo", None), odo if isinstance(odo, (int, float)) else None
            if not cfg.enabled or not moving or last is None or self._flat_odo is None:
                return
            km = self._flat_odo - last
            if 0 < km < 3:
                if self._tyre_sync_on():                      # 2026-11-07 (LAB): worn tyres go flat more often
                    from .tyre_sync import flat_factor
                    wear = [d.get(k) for k in ("truck.wear.wheels", "trailer.wear.wheels") if isinstance(d.get(k), (int, float))]
                    km *= flat_factor(max(wear) if wear else None)
                f = roll(random.Random(), cfg, km, gt, d.get("trailer.wear.wheels") is not None)
                if f is not None:
                    self.flat_begin(f)
            return
        if fl.wheel < 0:
            if now - getattr(self, "_flat_asked", 0.0) > 10:          # the core did not answer: ask again
                self._flat_tries = getattr(self, "_flat_tries", 0) + 1
                if self._flat_tries >= 3 and fl.unit == "trailer":
                    fl.unit = "truck"                                 # no trailer the core knows: the truck's then
                self._flat_ask(fl, cfg)
            return
        fac = fl.factor(cfg, gt)
        resend = now - getattr(self, "_flat_sent_at", 0.0) > 15       # a game restart forgets it: again now and then
        if resend or abs(fac - getattr(self, "_flat_sent", 1.0)) >= 0.01:
            probe_dashboard.send_command(f"TYRE simflat {fl.unit} {fl.wheel} {fac:.3f}")
            self._flat_sent, self._flat_sent_at = fac, now
            if fac < 0.93:
                if cfg.sound:
                    probe_dashboard.send_command(f"SND tyreloopw {fl.unit} {fl.wheel} 1.3 {LOOP_K} {SOUNDS / 'flat_loop.wav'}")
                probe_dashboard.send_command(f"FX bias {fl.pull(cfg) * min(1.0, (1.0 - fac) / (1.0 - cfg.flat_factor)):.4f}")
                brake, cap = fl.drag(cfg, fac)                       # 0.74.25.37: the drag (core 0.9.32)
                probe_dashboard.send_command(f"FX drag {brake:.4f} {cap:.2f}")
        if not fl.noticed and fac < 0.92 and moving:
            fl.noticed = True
            self._flat_save()
            self._toast(self.t("flat_felt_" + fl.unit), "road", "warn", self.t("flat_title"), "bad")
            probe_dashboard.send_command(f"PROMPT !\t{self.t('flat_pull_over')}\t8")   # seen even with the toasts off
            if hasattr(self, "book_road_hit"):
                self.book_road_hit("trailer_tires" if fl.unit == "trailer" else "truck_tires", "a flat tyre")

    def _flat_hit(self, d: dict, cfg: FlatConfig, sp):
        """0.74.25.23: a hard hit on the wheels while driving -> (unit, severity, what) or None. The game's own wheel
        damage jumping (a crash, a curb) says which unit; the core's hard jolt (world.bumps_hard) is the truck's."""
        wear = {k: d.get(k) for k in ("truck.wear.wheels", "trailer.wear.wheels") if isinstance(d.get(k), (int, float))}
        hard = d.get("world.bumps_hard")
        before, self._flat_wear = getattr(self, "_flat_wear", None), wear
        hard_before = getattr(self, "_flat_hard", None)
        self._flat_hard = hard if isinstance(hard, (int, float)) else hard_before
        fast = isinstance(sp, (int, float)) and abs(sp) > 2 and not d.get("game.paused")
        if not cfg.enabled or not cfg.impact_on or not fast:
            return None
        best = None
        for key, unit in (("truck.wear.wheels", "truck"), ("trailer.wear.wheels", "trailer")):
            if before and key in wear and key in before:
                jump = wear[key] - before[key]
                if 0.005 <= jump < 0.5:                       # 0.5 and up: a new truck / a profile, not a hit
                    sev = severity(wear_jump=jump, speed_ms=sp)
                    if best is None or sev > best[1]:
                        best = (unit, sev, f"the {unit}'s wheels took {jump * 100:.1f} % damage")
        if isinstance(hard, (int, float)) and isinstance(hard_before, (int, float)) and hard > hard_before:
            jolt = d.get("world.bump_last")
            sev = severity(jolt=jolt if isinstance(jolt, (int, float)) else 6.0, speed_ms=sp)
            if best is None or sev > best[1]:
                best = ("truck", sev, f"a hard jolt {jolt:.1f} m/s2" if isinstance(jolt, (int, float)) else "a hard jolt")
        if best is None or best[1] <= 0:
            return None
        now = time.monotonic()
        if now - getattr(self, "_flat_hit_at", -1e9) < IMPACT_GAP_S:
            return None
        self._flat_hit_at = now
        return best

    def flat_begin(self, f: Flat):
        """A flat starts (the roll, or Settings > FLAT TYRES > a test)."""
        self._flat = f
        self._flat_sent, self._flat_sent_at = 1.0, 0.0
        self._flat_save()
        self._log(f"Flat tyre: {f.kind} on the {f.unit} ({f.leak_min} game min to flat)" if f.kind == "leak"
                  else f"Flat tyre: a blowout on the {f.unit}")
        self._flat_ask(f, self._flat_cfg())
        if hasattr(self, "book_road_hit"):                    # that unit's tyres want a look (the walk-around starts)
            self.book_road_hit("trailer_tires" if f.unit == "trailer" else "truck_tires", "a flat tyre")

    def _flat_ask(self, f: Flat, cfg: FlatConfig):
        self._flat_asked = time.monotonic()
        first = cfg.flat_factor if f.kind == "blowout" else 0.985
        self._flat_seen_n = len(probe_dashboard.state.get("tyre_results") or [])
        probe_dashboard.send_command(f"TYRE randflat {f.unit} {first:.3f}")

    def _flat_results(self):
        """The core's answer to randflat: which wheel, which side."""
        fl = getattr(self, "_flat", None)
        if fl is None or fl.wheel >= 0:
            return
        with probe_dashboard.lock:
            res = list(probe_dashboard.state.get("tyre_results") or [])
        for r in res[getattr(self, "_flat_seen_n", 0):]:
            if isinstance(r, dict) and r.get("randflat") == fl.unit and isinstance(r.get("wheel"), int) and r["wheel"] >= 0:
                fl.wheel, fl.side = r["wheel"], str(r.get("side") or "?")
                self._flat_save()
                self._log(f"Flat tyre: the {fl.unit}'s wheel {fl.wheel} ({fl.side})")
                # 2026-11-08 (the maintainer: "e bezna si nici macar nu stiu la ce roata e")
                side = self.t("flat_side_r" if str(fl.side).lower().startswith("r") else "flat_side_l")
                where = "flat_at_trailer" if fl.unit == "trailer" else "flat_at_steer" if fl.wheel < 2 else "flat_at_drive"
                self._toast(self.t(where, s=side), "road", "warn", self.t("flat_pull_over"), "warn")
                if fl.kind == "blowout" and self._flat_cfg().sound:
                    probe_dashboard.send_command(f"SND playw {fl.unit} {fl.wheel} 1.8 {SOUNDS / 'blowout.wav'}")
                self._tyre_sync_ask("blow", fl)                     # 2026-11-07 (LAB): the shredded tyre too
                self._flat_sent_at = 0.0                              # the radius, the loop, the pull at once
                return

    # -- out at the truck: the walk-around maps the wheel, F changes it ---------------------------------------------
    def flat_on_started(self, ev: dict):
        """The pre-trip started on foot: the flat wheel's point sounds hollow there."""
        fl = self.flat_state()
        if fl is None or fl.wheel < 0:
            return
        from .tire_wear_bridge import zone_of
        zone = zone_of(fl.unit, fl.wheel, ev.get("wmap") or [], ev.get("tmap") or [])
        if zone:
            fl.zone = zone
            self._flat_save()
            probe_dashboard.send_command(f"INSPECT bad {zone}")

    def flat_on_zone(self, zone: str):
        """That point was checked: the spare can go on, here."""
        fl = self.flat_state()
        if fl is None or not fl.zone or zone != fl.zone:
            return
        self._flat_fix_until = time.monotonic() + FIX_SECS
        probe_dashboard.send_command(f"PROMPT F\t{self.t('flat_fix')}\t{FIX_SECS}")
        self._log("Flat tyre: at its wheel - [F] Change the tyre")

    def flat_fix_open(self) -> bool:
        return self.flat_state() is not None and time.monotonic() < getattr(self, "_flat_fix_until", 0.0)

    def flat_fix_press(self):
        self._flat_fix_until = 0.0
        probe_dashboard.send_command("PROMPT clear")
        fl = self.flat_state()
        if fl is None:
            return
        if hasattr(self, "_spare_apply") and hasattr(self, "_spare_cfg"):
            self._spare_apply(self._spare_cfg(), "flat_tyre", self.t("flat_old"), 0)   # the fade, the skip, the message
        zone = fl.zone
        self.flat_end("changed")
        if zone and hasattr(self, "insp_reopen"):
            self.insp_reopen(zone, "spare on")       # 0.74.25.53: the spare is on - that wheel is open again, check it

    def flat_end(self, why: str):
        """The flat is gone (the spare, a service, a test): the radius back, the loop and the pull off."""
        if getattr(self, "_flat", None) is None:
            return
        self._tyre_sync_ask("new", self._flat)                    # 2026-11-07 (LAB): its texture back to a whole tyre
        self._flat = None
        self._stop_excused = True        # 2026-11-09: this stop was for the tyre - no parking knock / ticket for it
        self._flat_save()
        for c in ("TYRE restore", "SND tyreloop off", "FX bias 0", "FX drag 0 0", "PROMPT clear"):
            probe_dashboard.send_command(c)
        self._log(f"Flat tyre: gone ({why})")

    def flat_status(self) -> str:
        fl = self.flat_state()
        if fl is None:
            return self.t("flat_none")
        return self.t("flat_now", u=fl.unit, k=fl.kind, w=fl.wheel if fl.wheel >= 0 else "?")
