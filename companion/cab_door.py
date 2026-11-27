"""0.74.26 (the maintainer's Base test: "walking in the cab works only with PageUp - no prompt, and I cannot get out of the
cab"): Base's own cab points - the driver's door ("[F] Get out": our walk-around on foot; "[F] Get in" at the door
outside is the core's) and, with MotionCab's cabin walk, "[F] Get up" (look right) / "[F] Sit down" (standing,
the seat). The kitchen addon (kitchen_ui.KitchenMixin) has all of these and more; while it is in the app this does
nothing (_door_active). The walk's own numbers are the duty addon's defaults (duty.DutyConfig)."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
from pathlib import Path

from . import probe_dashboard

# the interior's space (the head = 0,0,0, x right): kind, x, y, z, how near (m) - kitchen_ui uses the same points
DOOR = ("door", -0.55, -0.15, -0.30, 1.1)
GET_UP = ("get_up", 0.75, -0.15, 0.30, 1.3)
SEAT = ("seat", 0.0, -0.30, 0.05, 0.9)
CONE = {"cb": 12, "door": 45}      # a point's own look cone, degrees
ACT_DELAY_MS = 1000                # get up / sit down wait for their sound
# 2026-11-09 (the maintainer: the mouse stopped moving the view, clicks still worked, even in the main menu; alt-tab fixed it):
# MotionCab blocks the mouse's axes while it walks back to the seat, from the key's release (0.8 s held) for about 0.9 s;
# our walk switched to the free camera 1.2 s after the press - inside that move - and once its block never came off.
# Out only after its move is over.
MC_SEAT_WAIT_MS = 3000
# the walk on foot: eye height, speed, radius, collide, head bob, back in at the door only, its distance (duty.py)
WALK = (1.75, 1.4, 75.0, 1, 1, 1, 3.0)        # 2026-11-09: 75 m with the game's ground (the core: 50 m without it)
SOUNDS = res.find("assets", "sounds")


class CabDoorMixin:
    def _door_active(self) -> bool:
        return not hasattr(self, "_kit_tick")           # the kitchen addon does all of it in the dev app

    def _door_points(self) -> list:
        pts = [DOOR]
        if self._door_mc_key():
            pts.append(SEAT if getattr(self, "_mc_standing", False) else GET_UP)
        return pts

    def _door_mc_key(self) -> str:
        """MotionCab's Stand Up / Sit Down key ("" = not installed / its cabin walk off in our settings)."""
        if self.settings.get("cam_motioncab") is False or self.settings.get("cab_walk_motioncab") is False:
            return ""
        return (self._motioncab_seat_key() if hasattr(self, "_motioncab_seat_key") else None) or ""

    def _door_tick(self):
        """From the poll: the points to the core when they change; the walk's state from the core."""
        if not self._door_active():
            return
        pts = self._door_points()
        sig = tuple(pts)
        if sig != getattr(self, "_door_sent", None) and probe_dashboard.state.get("connected"):
            label = {"door": "kit_door", "get_up": "kit_get_up", "seat": "kit_seat"}
            line = "KITCHEN points " + "\t".join(f"{k}|{self.t(label[k])}|{x:.3f}|{y:.3f}|{z:.3f}|{n:.2f}|0|{CONE.get(k, 0)}"
                                                 for k, x, y, z, n in pts)
            if probe_dashboard.send_command(line) and probe_dashboard.send_command("KITCHEN cfg F\t1\t35"):
                self._door_sent = sig
        if not probe_dashboard.state.get("connected"):
            self._door_sent = None
        self._door_walk_state()

    def _door_at(self) -> str:
        return str(probe_dashboard.core_event("spf.kitchen").get("at") or "")

    def door_key_live(self) -> bool:
        """F is ours while you look at one of these points (else the game's)."""
        return self._door_active() and self._door_at() in ("door", "get_up", "seat")

    def door_key_press(self):
        at = self._door_at()
        if at == "door":
            self._door_exit()
        elif at == "get_up" and self._door_mc_key():
            self._mc_standing = True
            self._cab_light_auto(True)                    # 0.78.0: at night the cab light comes on
            self.root.after(ACT_DELAY_MS, lambda: self._door_mc_press(0.06, "Get up"))
            probe_dashboard.send_command("CAB look wide")
            self._door_snd("cab/belt_off", -0.3, -0.35, 0.0)
        elif at == "seat" and getattr(self, "_mc_standing", False):
            self._mc_standing = False
            self._cab_light_auto(False)
            self.root.after(ACT_DELAY_MS, lambda: self._door_mc_press(0.06, "Sit down"))
            probe_dashboard.send_command("CAB look normal")
            self.root.after(ACT_DELAY_MS + 700, lambda: self._door_snd("cab/belt_on", -0.3, -0.35, 0.0))

    def _cab_dark(self) -> bool:
        """Night where the truck is: the sun under the horizon (the weather addon's sun), else 20:00-06:00."""
        d = probe_dashboard.telemetry()
        gm = d.get("game.time")
        if not isinstance(gm, (int, float)):
            return False
        try:
            from .radar_weather import map_night
        except ImportError:                              # the walk addon alone: the clock only
            return gm % 1440 < 360 or gm % 1440 >= 1200
        ll = self.truck_ll(d.get("truck.world.placement")) if hasattr(self, "truck_ll") else None
        return map_night(gm, ll[0] if ll else None)

    def _cab_light_auto(self, up: bool):
        """0.78.0 (the maintainer 2026-11-06): the cab light follows you at night - on when you get up, off again when you sit
        down or get out, and only if we turned it on (the game's control is a toggle: core CABCTL cabinlight)."""
        if self.settings.get("cab_light_auto") is False:
            return
        if up:
            if not getattr(self, "_cab_light_ours", False) and self._cab_dark():
                if probe_dashboard.send_command("CABCTL cabinlight"):
                    self._cab_light_ours = True
                    self._log("Cab: the cab light on (night)")
        elif getattr(self, "_cab_light_ours", False):
            probe_dashboard.send_command("CABCTL cabinlight")
            self._cab_light_ours = False
            self._log("Cab: the cab light off")

    def cab_light_toggle(self) -> bool:
        """2026-11-07 LAB (the maintainer: "vreau sa pot aprinde lumina din camion. Tot din radial"): the ring's Cab light - the
        game's own toggle (core CABCTL cabinlight; the game tells nobody whether it is on). Pressed by hand, the light
        is his: the night auto never switches it off behind him."""
        if not probe_dashboard.send_command("CABCTL cabinlight"):
            return False
        self._cab_light_ours = False
        self._log("Cab: the cab light switched from the ring")
        return True

    def _door_mc_press(self, hold_s: float, what: str):
        from .hotkey import send_key
        key = self._door_mc_key()
        ok = bool(key) and send_key(key, hold_s=hold_s)
        self._log(f"Cab: {what} - MotionCab's {key or '?'} " + ("pressed" if ok else "NOT pressed"))
        self._door_sent = None                           # the points again (Get up <-> Sit down)

    def _door_exit(self):
        """[F] Get out at the driver's door: stopped, parking brake on -> our walk-around."""
        d = probe_dashboard.telemetry()
        if not probe_dashboard.parked(d):
            self._toast(self.t("kit_door_stop"), "road", "warn", self.t("kit_door"), "warn")
            return
        if getattr(self, "_walking", False):
            return
        if getattr(self, "_mc_standing", False):         # MotionCab's walk: back to the wheel first, then out
            self._mc_standing = False
            self._cab_light_auto(False)
            probe_dashboard.send_command("CAB look normal")
            self._door_mc_press(0.8, "back to the wheel")
            self.root.after(MC_SEAT_WAIT_MS, self._door_walk_start)
            return
        self._door_walk_start()

    def _door_walk_start(self):
        if getattr(self, "_walking", False):
            return
        d = probe_dashboard.telemetry()
        steps = SOUNDS / "steps"
        rain, temp = d.get("world.rain"), d.get("world.temperature")
        kind = "asphalt"
        if isinstance(rain, (int, float)) and rain > 0.05:
            kind = "snow" if isinstance(temp, (int, float)) and temp <= 0 else "wet"
        on = self.settings.get("walk_steps_on") is not False and steps.is_dir()
        # 2026-11-09 (the maintainer: "trec prin masini si prin cladiri"): the game's ground and walls, as the walk card says
        phys = (self.settings.get("duty_cfg") or {}).get("walk_physics", True) is not False
        probe_dashboard.send_command(f"WALK physics {1 if phys else 0}")
        probe_dashboard.send_command(f"WALK drive {0 if self.settings.get('walk_own_keys') is False else 1}")
        probe_dashboard.send_command(f"WALK steps {kind} {steps if on else ''}".rstrip())
        cab = SOUNDS / "cab"
        probe_dashboard.send_command(("WALK cabsnd " + (str(cab) if self.settings.get("cab_sounds_on") is not False
                                                       and cab.is_dir() else "")).rstrip())
        eye, speed, radius, collide, bob, door, door_m = WALK
        if not probe_dashboard.send_command(f"WALK start {eye:.2f} {speed:.2f} {radius:.1f} {collide} {bob} {door} {door_m:.1f}"):
            self._toast(self.t("walk_no_probe"), "road", "warn", self.t("kit_door"), "warn")
            return
        self._log("Door: out of the truck (our walk-around)")
        self._door_snd("cab/belt_off", -0.3, -0.35, 0.0)
        self._door_snd("cab/door_open", -0.6, 0.0, 0.0, 250)
        self._door_snd("cab/door_close", 0.0, 0.0, -0.9, 1500)

    def _door_snd(self, name: str, x: float, y: float, z: float, delay_ms: int = 0):
        if self.settings.get("cab_sounds_on") is False:
            return
        path = SOUNDS / f"{name}.wav"
        if not path.is_file():
            return
        cmd = f"SND play {x:.2f} {y:.2f} {z:.2f} 1.00 {path}"
        if delay_ms:
            self.root.after(delay_ms, lambda: probe_dashboard.send_command(cmd))
        else:
            probe_dashboard.send_command(cmd)

    def _door_walk_state(self):
        """The core's walk state -> _walking (the app's keys follow it: W A S D, F = Get in at the door)."""
        with probe_dashboard.lock:
            ws = dict(probe_dashboard.state.get("walk_state") or {})
        at = ws.get("at")
        if not at or at == getattr(self, "_door_walk_seen", None):
            return
        self._door_walk_seen = at
        state, why = ws.get("state"), str(ws.get("reason") or "")
        self._walking = state == "walking"
        self._log(f"Walk-around: {state}" + (f" - {why}" if why else "") + f" ({ws.get('walked', 0)} m walked)")
        keys = {"set the parking brake": "walk_brake", "go back to the driver's door": "walk_door",
                "multiplayer": "walk_mp", "the truck moved": "walk_moved", "parking brake released": "walk_moved"}
        if state == "refused" or why in keys:
            self._toast(self.t(keys.get(why, "walk_failed"), w=why), "road", "warn", self.t("kit_door"), "warn")
