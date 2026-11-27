"""The app side of truck_wash.py: our two truck washes (2026-11-10, the maintainer: "vreau 2 tipuri de spalat").

Every poll (the wash bay once a second):
  1. the WASH BAY: in the cab, stopped with the parking brake inside a hall of the game's truck washes ("Chrome Spa",
     companion/data/truck_washes.json) -> "[F] Wash the truck - $X, N min": paid (the ledger, when Real Economy is here),
     the waiting screen with the wash icon, the clock skips, the fork cleans the rig to 0;
  2. the PRESSURE WASHER: on foot, looking at the truck or the trailer within 4 m (the core's wash_aim) -> "[hold F]
     Pressure wash"; while F is held the unit gets cleaner every second (truck_wash.PressureWash), free, no clock skip,
     until 15-20 % of its dirt is left.
Nothing happens without our Truck dirt build (its tl_caps.txt says "wash_request 3"; 2 = no trailer-only clean)."""
from __future__ import annotations

import time

from . import probe_dashboard
from . import res

PROMPT_SECS = 10
PW_TICK = 0.5                                     # seconds between pressure washer steps


class WashMixin:
    def _wash_cfg(self):
        from .release_scope import lab_value
        from .truck_wash import WashConfig
        s, d = self.settings, WashConfig()
        keys = {"wash_on": "enabled", "wash_truck_min": "truck_min", "wash_truck_max": "truck_max",
                "wash_rig_min": "rig_min", "wash_rig_max": "rig_max", "wash_truck_minutes": "truck_minutes",
                "wash_rig_minutes": "rig_minutes", "pw_on": "pw_on", "pw_secs": "pw_secs",
                "pw_floor_min": "pw_floor_min", "pw_floor_max": "pw_floor_max"}
        vals = {f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in keys.items()}
        vals["enabled"] = bool(lab_value(s, "s.wash_on", vals["enabled"]))   # LAB: off while the LAB is not shown
        return WashConfig(**vals).clean()

    def _wash_dir(self):
        from .tyre_sync import game_dir
        return game_dir() / "TruckDirt"

    def _wash_plugins(self):
        from pathlib import Path
        pdir = self.settings.get("probe_dir")
        return Path(pdir).parents[1] if pdir else None

    def _wash_ini(self, ours: bool):
        """Its own F8 wash off while ours is on (an older build of ours still reads it; once per change)."""
        if getattr(self, "_wash_ini_ours", None) is ours:
            return
        self._wash_ini_ours = ours
        from .truck_wash import DIRT_INI, OUR_WASH, THEIR_WASH
        from .tyre_sync import ini_path, ini_set
        path = ini_path(self._wash_plugins(), self._wash_dir(), DIRT_INI)
        if ini_set(path, OUR_WASH if ours else THEIR_WASH):
            self._log(f"Truck wash: Truck dirt's own wash {'off' if ours else 'back on'} in {path} (from the next game start)")

    def _wash_bays(self) -> list:
        if not hasattr(self, "_wash_bays_cache"):
            from .truck_wash import load_bays
            try:
                path = res.find("data", "truck_washes.json")
            except Exception:  # noqa: BLE001 - no data file in this build: no wash bays
                path = None
            self._wash_bays_cache = load_bays(path)
            self._log(f"Truck wash: {len(self._wash_bays_cache)} wash bays known")
        return self._wash_bays_cache

    def _wash_caps(self) -> int:
        from .tyre_sync import caps_level
        return caps_level(self._wash_dir(), "wash_request")

    def _wash_tick(self, d: dict):
        now = time.monotonic()
        self._pw_tick(d, now)
        if now - getattr(self, "_wash_at", 0.0) < 1.0:
            return
        self._wash_at = now
        cfg = self._wash_cfg()
        ready = self._wash_caps()
        self._wash_ini(True)
        if not cfg.enabled or not ready:
            if cfg.enabled and not getattr(self, "_wash_said_fork", False):
                self._wash_said_fork = True
                self._log("Truck wash: needs Trucker Life's build of Truck dirt (no tl_caps.txt wash_request) - off")
            self._wash_close()
            return
        pos = d.get("truck.world.placement") or [None, None, None]
        from .truck_wash import bay_at, bay_offer
        bay = bay_at(self._wash_bays(), pos[0], pos[2])
        off = bay_offer(cfg, not getattr(self, "_walking", False), probe_dashboard.parked(d), bay,
                        d.get("trailer.wear.wheels") is not None)
        if off is None:
            self._wash_close()
            return
        old = getattr(self, "_wash_offer", None)
        if old is None or old.get("price") != off["price"] or now - getattr(self, "_wash_prompt_at", 0.0) > PROMPT_SECS - 2:
            text = self.t("wash_prompt_rig" if off["rig"] else "wash_prompt", p=off["price"], m=off["minutes"])
            probe_dashboard.send_command(f"PROMPT F\t{text}\t{PROMPT_SECS}")
            self._wash_prompt_at = now
            if old is None:
                self._log(f"Truck wash: the bay at {off['station']} - ${off['price']}, {off['minutes']} min"
                          + (" (truck + trailer)" if off["rig"] else ""))
        self._wash_offer = off

    def _wash_close(self):
        if getattr(self, "_wash_offer", None) is not None:
            self._wash_offer = None
            probe_dashboard.send_command("PROMPT clear")

    def wash_open(self) -> bool:
        return getattr(self, "_wash_offer", None) is not None

    def wash_press(self):
        off = getattr(self, "_wash_offer", None)
        if off is None:
            return
        self._wash_offer = None
        probe_dashboard.send_command("PROMPT clear")
        from .truck_wash import request
        if not request(self._wash_dir(), "rig" if off["rig"] else "truck"):
            self._log("Truck wash: the request could not be written - nothing paid")
            return
        gt = probe_dashboard.telemetry().get("game.time")
        if hasattr(self, "_ow_expense"):
            self._ow_expense("misc", int(off["price"]) * 100, "Truck wash", gt)
        else:
            self._log("Truck wash: no Real Economy here - not charged")
        title = self.t("wash_title")
        text = self.t("wash_text_rig" if off["rig"] else "wash_text", p=off["price"], m=off["minutes"])
        if hasattr(probe_dashboard, "skip_screen"):
            probe_dashboard.skip_screen("wash", title, text, off["minutes"])
            probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 9000)
        if not probe_dashboard.send_command(f"SKIP {off['minutes']}"):
            self._log("Truck wash: the clock could not be moved (no Trucker Life Core)")
        self._toast(self.t("wash_done", p=off["price"]), "road", "money", title, "good")
        self._log(f"Truck wash: {'rig' if off['rig'] else 'truck'} at {off['station']} - ${off['price']}, {off['minutes']} min")

    # -- the pressure washer ---------------------------------------------------------------------------------------
    def _pw_aim(self) -> int:
        try:
            u = int(probe_dashboard.core_event("spf.wash_aim").get("unit") or 0)
        except (TypeError, ValueError):
            u = 0
        return u if getattr(self, "_walking", False) else 0

    def pw_open(self) -> bool:
        """[hold F] is the pressure washer's: on foot, looking at the truck or the trailer, the washer on."""
        return bool(getattr(self, "_pw_prompt_unit", 0))

    def pw_hold(self, down: bool):
        self._pw_down = bool(down)
        self._pw_core("hold", f"WASH hold {1 if down else 0}")
        if down:
            self._log(f"Pressure washer: spraying the {('truck', 'trailer')[self._pw_prompt_unit - 1] if self._pw_prompt_unit else '?'}")

    def _pw_tick(self, d: dict, now: float):
        cfg = getattr(self, "_pw_cfg", None)
        if cfg is None or now - getattr(self, "_pw_cfg_at", 0.0) > 5.0:
            cfg = self._pw_cfg = self._wash_cfg()
            self._pw_cfg_at = now
        able = bool(cfg.enabled and cfg.pw_on and self._wash_caps() >= 2)
        self._pw_pictures(able and getattr(self, "_walking", False), now)
        unit = self._pw_aim() if able else 0
        if unit == 2 and self._wash_caps() < 3:
            unit = 0                                    # an older fork build cannot clean the trailer alone
        if not getattr(self, "_walking", False):
            self._pw_session = None                     # a new wash each time out of the cab
        if unit != getattr(self, "_pw_prompt_unit", 0):
            self._pw_prompt_unit = unit
            self._pw_prompt_at = 0.0
            if not unit:
                self._pw_down = False
                self._pw_core("hold", "WASH hold 0")
                probe_dashboard.send_command("PROMPT clear")
        if not unit:
            return
        from .truck_wash import PressureWash
        if getattr(self, "_pw_session", None) is None:
            self._pw_session = PressureWash(cfg)
            self._pw_pending = {}
        pw = self._pw_session
        if getattr(self, "_pw_down", False) and now - getattr(self, "_pw_step_at", 0.0) >= PW_TICK:
            secs = min(1.0, now - getattr(self, "_pw_step_at", now - PW_TICK))
            self._pw_step_at = now
            keep = pw.step(unit, secs)
            if keep is not None:
                self._pw_pending[unit] = self._pw_pending.get(unit, 1.0) * keep
            elif pw.done(unit) and not getattr(self, "_pw_said_done", {}).get(unit):
                self._pw_said_done = {**getattr(self, "_pw_said_done", {}), unit: True}
                self._log(f"Pressure washer: the {('truck', 'trailer')[unit - 1]} is as clean as a pressure washer gets "
                          f"({int(round(pw.floor[unit] * 100))} % of its dirt left)")
        self._pw_flush()
        if now - getattr(self, "_pw_prompt_at", 0.0) >= 1.0:
            self._pw_prompt_at = now
            what = self.t("pw_truck" if unit == 1 else "pw_trailer")
            text = (self.t("pw_done", w=what) if pw.done(unit) else
                    self.t("pw_prompt", w=what, p=pw.percent_clean(unit)))
            probe_dashboard.send_command(f"PROMPT F\t{text}\t3")

    def _pw_core(self, key: str, cmd: str):
        """A WASH command to the core when it changes (the core forgets nothing until it restarts)."""
        if not probe_dashboard.state.get("connected"):
            self._pw_sent = {}                          # the core may have restarted: everything again
            return
        sent = self.__dict__.setdefault("_pw_sent", {})
        if sent.get(key) != cmd and probe_dashboard.send_command(cmd):
            sent[key] = cmd

    def _pw_pictures(self, on: bool, now: float):
        """2026-11-10 (the maintainer: "cand speli partea de sus sa treaca pe celalalt grip (v2 implicit). v1 sa fie cand
        incerci sa speli partea de jos"): the core draws the washer in the hands, its grip by the aim (washer.hpp). One of
        the three looks (a / b / c) each time out of the cab; the light on it from the game's clock, as the clipboard."""
        if on:
            if not getattr(self, "_pw_var", None):
                import random
                self._pw_var = random.choice("abc")
            if not hasattr(self, "_pw_folder"):
                try:
                    self._pw_folder = res.find("assets", "walk", "washer_high_a_skin.png").parent
                except (OSError, ValueError):
                    self._pw_folder = None
            if self._pw_folder is not None:
                self._pw_core("pic", f"WASH pic {self._pw_folder} {self._pw_var}")   # again after a core restart
        elif not getattr(self, "_walking", False):
            self._pw_var = None                         # a new look next time out
        self._pw_core("on", f"WASH on {1 if on else 0}")
        if on and now - getattr(self, "_pw_light_at", -99.0) >= 5.0:
            self._pw_light_at = now
            from .hand_light import ambient
            d = probe_dashboard.telemetry()
            a = ambient(d.get("game.time"), d.get("world.weather_bad") == 1)
            self._pw_core("light", f"INSPECT light {a:.2f}")

    def _pw_flush(self):
        """One request at a time: the fork reads the file once a second and removes it; the steps between are joined."""
        pend = getattr(self, "_pw_pending", None) or {}
        if not pend:
            return
        folder = self._wash_dir()
        if (folder / "tl_wash_request.txt").exists():
            return
        unit, keep = next(iter(pend.items()))
        from .truck_wash import UNITS, request
        if request(folder, UNITS[unit], keep):
            del pend[unit]
