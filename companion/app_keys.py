"""0.73.34: the app's keys come first (the maintainer: "if a key is both in the game and in the app, the APP wins").

SPF's own "consume: always" did not keep 3-7 (CB) from switching the game's camera too - the game reads its camera
keys on another path. So the app watches all its keys itself with one low-level keyboard hook (hotkey.KeyPad, the
one that already kept R from the game's radio), only while ATS is in front and the probe is connected:
* the probe's actions (Settings > Keys, SPF's settings.json: CB reports, shop, scale, phone) - swallowed, then sent
  to the probe as ``KEY <Group>.<action>``, which runs the same callback the SPF key did;
* the radio's keys (radio_ui) - swallowed while the radio plays; a held R also while it is off.
A key both actions want (= : scale and radio volume up): the radio while it plays, else the probe's action.
Switch ``app_keys_first`` (on): off = SPF handles its keys as before.
"""
from __future__ import annotations

import time

from . import probe_dashboard


def spf_to_key(spf: str) -> str | None:
    """KEY_4 -> '4', KEY_TAB -> 'tab', KEY_EQUAL -> '=', KEY_NUMPAD4 -> 'numpad4', KEY_F5 -> 'f5'."""
    from .keybinds import _SPECIAL
    if not spf or not spf.startswith("KEY_"):
        return None                                           # wheel / mouse buttons stay SPF's
    if spf in _SPECIAL:
        return _SPECIAL[spf].lower()
    return spf[4:].lower()


# FW-02 / FW-03 (audit 2026-11-03): in the Framework (any edition but dev) a key is hooked - and so taken from the game -
# only when what it drives is in this run. The core's key groups by the addon mixin that owns them; a group not listed
# (Scale) belongs to no Framework addon. The App.* keys by the method their press calls.
SPF_KEY_OWNER = {"Phone": "_phone_tick", "CB": "_cb_tick"}   # 2026-11-10: the Shop key retired
APP_KEY_OWNER = {"App.inventory": "_inv_toggle", "App.sleep_spot": "_sleep_start", "App.fleet": "_fleet_toggle",
                 "App.radial": "_radial_key", "App.radial_x": "_radial_key", "App.radial_mods": "_mods_menu_rows"}


HOLD_OFF = "HOLD 0 0.55 0"


def hold_line(settings) -> str:
    """0.73.69 (probe 0.8.38): the truck holds still while you are out of the seat - on / off, the distance, the button."""
    try:
        dist = max(0.3, min(2.0, float(settings.get("hold_dist") or 0.55)))
    except (TypeError, ValueError):
        dist = 0.55
    return f"HOLD {0 if settings.get('hold_on') is False else 1} {dist:.2f} {1 if settings.get('hold_btn') == 'embrake' else 0}"


def key_here(app, act: str, edition: str) -> bool:
    """Is the feature behind this key action in this run? The dev app holds every module: always."""
    if edition == "dev":
        return True
    group = act.split(".", 1)[0]
    if group == "App":
        owner = APP_KEY_OWNER.get(act)
        if owner is None:
            return True                                    # the cab points, the fixes, ...: added only when live
        if not hasattr(app, owner):
            return False
        if act == "App.radial":                            # the needs ring: the needs addon's supplies
            return getattr(app, "needs", None) is not None
        if act == "App.radial_x":                          # the actions ring: only with something in it
            from .modules import radial_of
            return bool(radial_of(edition))
        return True
    owner = SPF_KEY_OWNER.get(group)
    return owner is not None and hasattr(app, owner)


# 0.73.71: our walk-around's keys (taken from the game only while walking): name -> the WALK keys bit.
# 0.73.92: F = the pre-trip's action (thump a tyre, hold to look / lean in) - the probe's inspect zones
WALK_KEYS = {"w": 1, "s": 2, "a": 4, "d": 8, "0xa0": 16, "f": 32}


class AppKeysMixin:
    def _tacho_hotkey_start(self, key: str | None = None) -> bool:
        """FW-04 (audit 2026-11-03): the "what is left today" key is the Tachograph addon's (_announce_today).
        RegisterHotKey takes it from every program (the ATS console's ` too), so without the addon it is not taken."""
        if not hasattr(self, "_announce_today"):
            return False
        return self.hotkey.start(key or self.tacho.config.hotkey)

    def _hold_sync(self, connected: bool) -> None:
        """FW-05 (audit 2026-11-03): the core's HOLD belongs to the walk addon (card "hold", module walk), so it is sent
        when the walk addon (cab_door.CabDoorMixin) is in this run - with or without the phone, which used to send it.
        In the Framework without the walk addon the core hears HOLD 0 instead (nothing of ours walks, nothing holds).
        Once per connection and again on a change."""
        from . import modules
        if not connected:
            self._hold_sent = None
            return
        if hasattr(self, "_door_tick"):
            line = hold_line(self.settings)
        elif modules.ACTIVE is not None:
            line = HOLD_OFF
        else:
            return
        if line != getattr(self, "_hold_sent", None) and probe_dashboard.send_command(line):
            self._hold_sent = line

    def _app_key_actions(self) -> dict[str, str]:
        """{key text: "Group.action"} from SPF's settings.json, re-read every 20 s (the SPF menu may change it)."""
        now = time.monotonic()
        if now - getattr(self, "_app_keys_read_at", -99.0) < 20.0:
            return self._app_keys_map
        self._app_keys_read_at = now
        from . import keybinds
        from .autostart import find_probe_dir
        try:
            path = keybinds.settings_path(find_probe_dir(remembered=self.settings.get("probe_dir")))
            keys = keybinds.read(path)
        except Exception:  # noqa: BLE001 - no probe folder: the defaults
            path, keys = None, {(g, a): k for g, a, k, _ in keybinds.ACTIONS}
        if keys.get(("Scale", "weigh")) == "KEY_EQUAL":   # 0.73.34: = became the radio volume, the scale moves to backslash
            keys[("Scale", "weigh")] = "KEY_BACKSLASH"
            from .updater import ats_running
            if path is not None and not ats_running():
                try:
                    keybinds.write(path, {("Scale", "weigh"): "KEY_BACKSLASH"})
                    self._log("Keys: the scale moved from = to backslash (= is the radio volume)")
                except OSError:
                    pass
        out = {}
        for (g, a), spf in keys.items():
            k = spf_to_key(spf)
            if k:
                out.setdefault(k, f"{g}.{a}")
        self._app_keys_map = out
        return out

    def _app_keys_tick(self):
        """Every 50 ms: (re)hook the keys, hand out what was pressed."""
        try:
            self.root.after(50, self._app_keys_tick)
        except Exception:  # noqa: BLE001 - tests run without Tk
            pass
        from .ui_util import ats_in_front
        from .hotkey import KeyPad
        s = self.settings
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        self._hold_sync(connected)
        if not hasattr(self, "_app_pad"):
            self._app_pad, self._app_pad_keys = KeyPad(), None
        pad = self._app_pad
        first = s.get("app_keys_first") is not False
        actions = dict(self._app_key_actions()) if first else {}
        # 0.73.44 (the maintainer: Tab could no longer be bound in SPF's menu - the app caught it first): the phone's keys are
        # the app's own settings now (Settings > Phone), the same for every phone; nothing to bind in SPF.
        for name in ("toggle", "next", "prev"):
            k = str(s.get(f"phone_key_{name}") or "").strip().lower()
            if k:
                for old in [o for o, act in actions.items() if act == f"Phone.{name}"]:
                    del actions[old]                       # SPF's own binding of it: one key per action
                actions[k] = f"Phone.{name}"
        inv = str(s.get("inv_key") or "").strip().lower()
        if inv and s.get("inv_on") is not False:
            actions[inv] = "App.inventory"                 # 0.73.48: the inventory (inventory_ui.py)
        if self._at_sleep_spot():
            actions["enter"] = "App.sleep_spot"          # 0.74.16: the game's sleep trigger is off for trucks - ours
        flt = str(s.get("fleet_key") or "").strip().lower()
        if flt and s.get("fleet_overlay") is not False:
            actions[flt] = "App.fleet"                     # 0.74.11: Fleet in game (fleet_ui.py, probe fleet.hpp)
        rad = str(s.get("radial_key") or "").strip().lower()
        if rad and s.get("radial_on") is not False:
            actions[rad] = "App.radial"                    # 0.73.53: the radial menu, held (radial_ui.py)
        radx = str(s.get("radial_x_key") or "").strip().lower()
        if radx and s.get("radial_x_on") is not False:
            actions[radx] = "App.radial_x"                 # 0.73.54: the actions ring (CB, scale, sleep...)
        mmk = str(s.get("mods_menu_key") or "").strip().lower()
        if mmk and s.get("mods_menu_on") is not False:
            actions[mmk] = "App.radial_mods"               # 0.74.23.18: the Mods menu (mods_menu.py)
        def key(name, default):                             # 0.74.20: "" = deleted (no key), None = the default
            v = s.get(name)
            return str(default if v is None else v).strip().lower()
        radio = {"next": key("radio_key", "r"), "down": key("radio_vol_down_key", "-"), "up": key("radio_vol_up_key", "="),
                 # 0.73.88: next / previous station up / down the dial
                 "seek_up": key("radio_seek_up_key", "]"), "seek_down": key("radio_seek_down_key", "[")}
        radio = {n: k for n, k in radio.items() if k and hasattr(self, "_radio_key_event")}   # FW-03: the radio addon's
        from .edition import edition
        ed = edition()
        actions = {k: a for k, a in actions.items() if key_here(self, a, ed)}                # FW-02
        radio_on = bool(s.get("radio_on"))
        # 0.74.23.14: the pre-trip's check key - taken only while a real pre-trip runs, held / let go -> the probe
        # (INSPECT key)
        insp_live = bool(hasattr(self, "insp_key_live") and self.insp_key_live())
        if insp_live and hasattr(self, "insp_key"):
            actions[self.insp_key()] = "App.insp_check"
        # 0.74.23.22: the cab kitchen's key - ours only while you stand at the fridge / microwave and look at it (or its
        # pop-up is open), so the game keeps F everywhere else
        if (hasattr(self, "kitchen_key_live") and self.kitchen_key_live()) or getattr(self, "_kit_menu", None)                 or getattr(self, "_inv_only", None):                 # 0.74.25.25: F closes the fridge again
            actions[self.kitchen_key()] = "App.kitchen"
        elif hasattr(self, "door_key_live") and self.door_key_live():
            actions[str(self.settings.get("kitchen_key") or "f").lower()] = "App.door"   # 0.74.26: Base's cab points (cab_door.py)
        if hasattr(self, "ptf_fix_open") and self.ptf_fix_open():
            actions["f"] = "App.ptf_fix"                   # 0.74.25.10: a pre-trip defect fixed on the spot
        if hasattr(self, "flat_fix_open") and self.flat_fix_open():
            actions["f"] = "App.flat_fix"                  # 0.74.25.22: the flat tyre's wheel - the spare on
        elif hasattr(self, "wash_open") and self.wash_open():
            actions["f"] = "App.wash"                      # 2026-11-10 (LAB): the wash bay, in the cab, paid
        elif hasattr(self, "pw_open") and self.pw_open():
            actions["f"] = "App.wash_hold"                 # 2026-11-10 (LAB): the pressure washer, on foot, hold F
        elif hasattr(self, "pretrip_wheel_open") and self.pretrip_wheel_open():
            actions["f"] = "App.pt_start"                  # 2026-11-09: (F) at the left front wheel
        elif hasattr(self, "adr_open") and self.adr_open():
            actions["f"] = "App.adr"                       # dev 2026-11-07 (LAB): the ADR course at an agency
        if hasattr(self, "knock_answer_open") and self.knock_answer_open():
            actions["f"] = "App.knock_answer"              # 0.74.25.56: woken by a knock - answer the window
        # 0.73.71: our legs (W A S D while our walk-around is out, or while walking in the cab)
        cab_up = bool(getattr(self, "_cab_standing", False))   # 0.74.25: walking in the cab (ours)
        ours_out = bool(getattr(self, "_walking", False)) or cab_up
        walk_here = ed == "dev" or hasattr(self, "_door_tick")      # FW-02: the walk addon's legs (cab_door.py)
        walk_keys = dict(WALK_KEYS) if walk_here and s.get("walk_own_keys") is not False else {}
        if getattr(self, "_walking", False) and walk_keys:
            actions.setdefault("space", "App.noop")       # 0.74.25.12 (the maintainer: "Space puts you back in the cab") -
            # the game's parking brake, released from outside ended the walk: out of the cab it is not the game's
        if cab_up:
            walk_keys.pop("f", None)                      # F in the cab is the points' key (Sit down, Get out, the fridge)
        keys = sorted(set(actions) | set(radio.values()) | set(walk_keys))
        # 0.73.91 (the maintainer: "I can't use the app's keys even in the menu - typing in the Mod Manager opened the X ring"):
        # our keys only while driving - not in the game's menus nor on its pause. Our own inventory / ring pause the
        # game themselves, so while one of them is open its keys stay ours (to pick and to close it).
        # 0.74.20 (the maintainer: "the app's keys still work in the main menu"): the main menu is not a pause - the probe's
        # world_unloaded / world_ready say whether a world (the truck) is there. 0.74.22.3: the main menu right after
        # the start counts too (no world yet: no game state) - probe_dashboard.world_active.
        paused = not probe_dashboard.world_active()
        ours_open = bool(getattr(self, "_inv_open", False) or getattr(self, "_radial_open", False)
                         or getattr(self, "_fleet_open", False) or getattr(self, "_sleepm_open", False))
        in_game = connected and (not paused or ours_open)
        want = in_game and bool(keys) and (time.monotonic() - getattr(self, "_app_front_at", -99.0) < 0.6
                                           or self._app_front(ats_in_front))
        if want and keys != self._app_pad_keys:
            pad.start({k: k for k in keys})
            self._app_pad_keys = keys
        elif not want and self._app_pad_keys is not None:
            pad.stop()
            self._app_pad_keys = None
        block_radio = s.get("radio_block_game") is not False
        by_key = {v: n for n, v in radio.items()}
        walking = (bool(getattr(self, "_walking", False)) or cab_up) and bool(walk_keys)
        # 0.74.23.15: the pre-trip's check key is only listened to (F stays the game's too)
        pad.swallow = {k: (k in actions and actions[k] not in ("App.sleep_spot", "App.insp_check")) or (k in by_key and radio_on and block_radio) or (walking and k in walk_keys)
                       for k in keys}
        pad.updown = {k for k, act in actions.items() if act in ("App.radial", "App.radial_x", "App.radial_mods", "App.insp_check", "App.wash_hold")} | set(walk_keys)
        try:
            pad.hold_s = max(0.3, min(3.0, float(s.get("radio_hold_ms") or 800) / 1000))
        except (TypeError, ValueError):
            pad.hold_s = 0.8
        bits = getattr(self, "_walk_bits", 0)
        polled = pad.poll()
        for k, kind in (polled if in_game else []):     # 0.73.91: a key caught just before a menu / pause is dropped
            if k in walk_keys:
                if actions.get(k) in ("App.ptf_fix", "App.flat_fix", "App.knock_answer", "App.wash", "App.wash_hold"):
                    pass                                   # the fix takes this F - not the walk's / the check's
                elif kind in ("down", "up"):
                    bits = (bits | walk_keys[k]) if kind == "down" else (bits & ~walk_keys[k])
                if k not in actions:                       # 0.74.25.5: F is the walk's Get in AND Get up / the check
                    continue
            name = by_key.get(k)
            if name and hasattr(self, "_radio_key_event") and (radio_on or (name == "next" and kind == "long")):
                self._radio_key_event(name, kind)
                radio_on = bool(s.get("radio_on"))
                continue
            act = actions.get(k)
            if act == "App.inventory":
                if kind == "short" and hasattr(self, "_inv_toggle"):
                    self._inv_toggle()
                continue
            if act == "App.sleep_spot":
                if kind == "short" and hasattr(self, "_sleep_start"):
                    self._sleep_start()
                continue
            if act == "App.fleet":
                if kind == "short" and hasattr(self, "_fleet_toggle"):
                    self._fleet_toggle()
                continue
            if act == "App.knock_answer":
                if kind == "short" and hasattr(self, "knock_answer_press"):
                    self.knock_answer_press()
                continue
            if act == "App.flat_fix":
                if kind == "short" and hasattr(self, "flat_fix_press"):
                    self._log(f"Key {k}: change the flat tyre")
                    self.flat_fix_press()
                continue
            if act == "App.wash_hold":
                if kind in ("down", "up") and hasattr(self, "pw_hold"):
                    self.pw_hold(kind == "down")
                continue
            if act == "App.wash":
                if kind == "short" and hasattr(self, "wash_press"):
                    self._log(f"Key {k}: wash the truck")
                    self.wash_press()
                continue
            if act == "App.pt_start":
                if kind == "short" and hasattr(self, "pretrip_wheel_press"):
                    self._log(f"Key {k}: start the pre-trip")
                    self.pretrip_wheel_press()
                continue
            if act == "App.adr":
                if kind == "short" and hasattr(self, "adr_press"):
                    self._log(f"Key {k}: ADR courses")
                    self.adr_press()
                continue
            if act == "App.noop":
                continue
            if act == "App.ptf_fix":
                if kind == "short" and hasattr(self, "ptf_fix_press"):
                    self._log(f"Key {k}: fix the pre-trip defect here")
                    self.ptf_fix_press()
                continue
            if act == "App.kitchen":
                if kind == "short" and hasattr(self, "kitchen_key_press"):
                    self._log(f"Key {k}: the cab point ({self.kitchen_at() or '-'})")
                    self.kitchen_key_press()
                continue
            if act == "App.door":
                if kind == "short" and hasattr(self, "door_key_press"):
                    self._log(f"Key {k}: the cab point ({self._door_at() or '-'})")
                    self.door_key_press()
                continue
            if act == "App.insp_check":
                if kind in ("down", "up") and hasattr(self, "insp_key_event"):
                    self.insp_key_event(kind == "down")
                continue
            if act in ("App.radial", "App.radial_x", "App.radial_mods"):
                if kind in ("down", "up") and hasattr(self, "_radial_key"):
                    self._radial_key(kind == "down", {"App.radial": "needs", "App.radial_mods": "mods"}.get(act, "actions"))
                continue
            if act and kind in ("short", "long"):
                probe_dashboard.send_command(f"KEY {act}")
                self._log(f"Key {k}: {act}")
        if not insp_live and getattr(self, "_insp_key_down", False):
            self.insp_key_event(False)                     # the pre-trip ended with the key held
        if not walking:
            bits = 0
        if bits != getattr(self, "_walk_bits", 0):
            self._walk_bits = bits
            probe_dashboard.send_command(f"WALK keys {bits}")
        pad.swallow = {k: (k in actions and actions[k] not in ("App.sleep_spot", "App.insp_check")) or (k in by_key and radio_on and block_radio) or (walking and k in walk_keys)
                       for k in keys}   # R held
        if hasattr(self, "_pump_tick"):
            try:
                self._pump_tick()
                if hasattr(self, "_insp_tick"):
                    self._insp_tick()
                if hasattr(self, "insp_auto_tick") and connected:
                    self.insp_auto_tick()                  # 0.74.23.14: out at the truck = the pre-trip, no key
            except Exception as e:  # noqa: BLE001 - never stop the key loop for the pump terminal
                self._log(f"Pump terminal: {e}")
        if hasattr(self, "_radial_tick"):
            try:
                self._radial_tick()
            except Exception as e:  # noqa: BLE001 - never stop the key loop for the radial
                self._log(f"Radial: {e}")
        if getattr(self, "_sleepm_open", False) and hasattr(self, "_sleepm_poll"):
            try:
                self._sleepm_poll()
            except Exception as e:  # noqa: BLE001
                self._log(f"Sleep dial: {e}")
        if getattr(self, "_fleet_open", False) and hasattr(self, "_fleet_poll"):
            try:
                self._fleet_poll()
            except Exception as e:  # noqa: BLE001
                self._log(f"Fleet: {e}")
        if hasattr(self, "_inv_tick"):
            try:
                self._inv_tick()
            except Exception as e:  # noqa: BLE001 - never stop the key loop for the inventory
                self._log(f"Inventory: {e}")
        if getattr(self, "_kit_menu", None) and hasattr(self, "_kit_pick_tick"):
            try:
                self._kit_pick_tick()                      # 0.74.23.22: the fridge / microwave pop-up's pick
            except Exception as e:  # noqa: BLE001
                self._log(f"Kitchen: {e}")

    def _at_sleep_spot(self) -> bool:
        """0.74.16: standing at one of the game's sleep spots (sleep_spots.json, within 60 m), parking brake set, our
        sleep menu on. Checked once a second; arriving tells the player once that Enter is the sleep here."""
        import time as _t
        now = _t.monotonic()
        if now - getattr(self, "_spot_at", 0.0) < 1.0:
            return getattr(self, "_spot_here", False)
        self._spot_at = now
        here = False
        if self.settings.get("sleep_menu") is not False and getattr(self, "parking", None) is not None:
            d = probe_dashboard.telemetry()
            pl = d.get("truck.world.placement")
            sp = d.get("truck.speed")
            if isinstance(pl, (list, tuple)) and len(pl) >= 3 and isinstance(sp, (int, float)) and abs(sp) < 0.5                     and d.get("truck.brake.parking") is True:
                spot, dist = self.parking.nearest(pl[0], pl[2])
                here = spot is not None and dist <= 60
        if here and not getattr(self, "_spot_here", False):
            self._toast(self.t("sleep_spot_hint"), "road", "info", self.t("sleep_title"), "info")
        self._spot_here = here
        return here

    def _app_front(self, ats_in_front) -> bool:
        """The foreground check is a window-title read: at most every 0.5 s."""
        if ats_in_front():
            self._app_front_at = time.monotonic()
            return True
        return False
