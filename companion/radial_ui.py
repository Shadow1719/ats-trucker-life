"""0.73.53: the radial menu (the maintainer: GTA-like, takes from the inventory). Hold the key (Settings > Needs & supplies >
Radial menu; default Z): a ring of wedges in the game (the probe's radial.hpp); the mouse picks by direction, let go
of the key = done. The game is not paused and does not get the mouse while the ring is open (no head turning).

Driving, only what is within reach (the dash, the cup holders, the doors, the bag) can be taken; stopped, anything
in the cab. A meal only when stopped. A stretch in the seat any time, not again right after one (the needs'
cooldown). The last wedge opens the inventory window.

0.73.54 (the maintainer: "the same menu on X with the CB and the scale and the rest - no more depending on mapped keys"):
the actions ring on X - the six CB reports, the scale, the shop, sleep, the pre-trip, no loads, the radio. The old
keys keep working."""
from __future__ import annotations

import time

from pathlib import Path

from . import probe_dashboard
from .radial_plan import CAT_ICON, ICONS, ICON_SETS

WEDGES = ("water", "soda", "coffee", "snacks", "meal", "stretch", "inventory")
ACTIONS = ("cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather", "weigh", "sleep",
           "pretrip", "noloads", "radio", "radio_next", "radio_prev", "mc_seat",
           "laptop",                                  # 0.74.25.32: Trucker Life over the game
           "cab_light",                               # 2026-11-07 LAB (the maintainer: "lumina din camion. Tot din radial")
           "defrost")                                 # 2026-11-10: TruckerLifeLook's defroster (look_link.py)
ICON = {"water": "water_bottle", "soda": "soda_can", "coffee": "coffee_cup", "snacks": "snack_bar", "meal": "meal",
        "stretch": "stretch"}


def add_laptop_to_ring(settings) -> None:
    """0.74.25.32, once: "Laptop" (the app page over the game) joins an actions ring the player already set."""
    if settings.get("laptop_ring_v1"):
        return
    items = list(settings.get("radial_x_items") or [])
    if items and not any(str(x).lstrip("-") == "laptop" for x in items):
        settings.set("radial_x_items", items + ["laptop"])
    settings.set("laptop_ring_v1", True)


def add_cab_light_to_ring(settings) -> None:
    """2026-11-07, once: "Cab light" joins an actions ring the player already set (shown only with the LAB for now)."""
    if settings.get("cab_light_ring_v1"):
        return
    items = list(settings.get("radial_x_items") or [])
    if items and not any(str(x).lstrip("-") == "cab_light" for x in items):
        settings.set("radial_x_items", items + ["cab_light"])
    settings.set("cab_light_ring_v1", True)


def add_defrost_to_ring(settings) -> None:
    """2026-11-10, once: "Defroster" joins an actions ring the player already set (shown only when Look is installed)."""
    if settings.get("defrost_ring_v1"):
        return
    items = list(settings.get("radial_x_items") or [])
    if items and not any(str(x).lstrip("-") == "defrost" for x in items):
        settings.set("radial_x_items", items + ["defrost"])
    settings.set("defrost_ring_v1", True)


def add_dial_to_ring(settings) -> None:
    """0.73.88, once at start: next / previous station join an actions ring the player already set, right after Radio."""
    if settings.get("radio_dial_ring_v1"):
        return
    items = list(settings.get("radial_x_items") or [])
    if items and not any(str(x).lstrip("-") in ("radio_next", "radio_prev") for x in items):
        at = next((i + 1 for i, x in enumerate(items) if str(x).lstrip("-") == "radio"), len(items))
        items[at:at] = ["radio_next", "radio_prev"]
        settings.set("radial_x_items", items)
    settings.set("radio_dial_ring_v1", True)


def ring_order(value, all_ids) -> list:
    """0.73.56: [(id, shown)] in the player's order. The setting is a list of ids in order, "-id" = not in the ring;
    0.73.55's plain "ticked" lists read the same (a missing id = not shown, at the end); empty / none = all, default."""
    if not isinstance(value, (list, tuple)) or not value:
        return [(w, True) for w in all_ids]
    out, seen = [], set()
    for v in value:
        w = str(v)
        shown = not w.startswith("-")
        w = w.lstrip("-")
        if w in all_ids and w not in seen:
            seen.add(w)
            out.append((w, shown))
    return out + [(w, False) for w in all_ids if w not in seen]


def ring_value(rows) -> list:
    return [w if shown else "-" + w for w, shown in rows]


class RadialMixin:
    def _radial_moving(self) -> bool:
        with probe_dashboard.lock:
            sp = (probe_dashboard.state.get("data") or {}).get("truck.speed")
        return isinstance(sp, (int, float)) and abs(sp) > 0.5

    def _radial_chosen(self, key: str, all_ids: tuple) -> tuple:
        """0.73.55 (the maintainer: "pick in the app what is in the ring - maybe no radio or shop, but the scale and the CB"):
        the wedges ticked in Settings, in the ring's own order; not set = all."""
        rows = ring_order(self.settings.get(key), all_ids)        # 0.73.56: in the player's order
        got = tuple(w for w, shown in rows if shown) or all_ids   # (none shown at all = the whole ring, like Settings)
        from .edition import edition
        if edition() == "base" and key == "radial_x_items":       # 0.74.26: Base - only what the addons here add
            from . import modules
            here = modules.ACTIVE if modules.ACTIVE is not None else {m.id for m in modules.MODULES}
            allowed = tuple(i for m in modules.MODULES if m.id in here for i in m.radial)
            got = tuple(w for w in got if w in allowed) or allowed  #  S08: the needs ring is not filtered
        return got

    def _radial_items(self) -> list:
        """[(id, label, sub, on)] in the ring's order (clockwise from the top)."""
        nd = getattr(self, "needs", None)                 # FW-11: the needs addon's - none here, an empty ring
        if nd is None:
            return []
        moving = self._radial_moving()
        out = []
        for w in self._radial_chosen("radial_items", WEDGES):
            label = self.t("rad_" + w)
            if w == "inventory":
                out.append((w, label, self.t("rad_inv_sub"), self.settings.get("inv_on") is not False))
                continue
            if w == "stretch":
                cool = nd.config.stretch_cooldown - (time.monotonic() - nd.last_quick)
                ok = cool <= 0
                out.append((w, label, self.t("rad_stretch_ok") if ok else self.t("rad_wait", s=int(cool) + 1), ok))
                continue
            reach = nd.stock.get(w, 0) if w in nd.have else 0
            total = nd.total(w)
            if w == "meal":
                ok = not moving and total > 0
                sub = self.t("rad_none") if total <= 0 else self.t("rad_stopped") if moving else self.t("rad_have", n=total)
            elif moving:
                ok = reach > 0
                sub = self.t("rad_reach", n=reach) if reach else (self.t("rad_stored", n=total) if total else self.t("rad_none"))
            else:
                ok = total > 0
                sub = self.t("rad_have", n=total) if total else self.t("rad_none")
            out.append((w, label, sub, ok))
        return out

    def _radial_actions(self) -> list:
        """0.73.54: the actions ring: [(id, label, sub, on)]."""
        moving = self._radial_moving()
        s = self.settings
        out = []
        for w in self._radial_chosen("radial_x_items", ACTIONS):
            label, sub, ok = self.t("ra_" + w), self.t("ra_" + w + "_sub"), True
            if w == "mc_seat":                                # 0.73.59: MotionCab's stand up / sit down
                mc = self._motioncab_seat_key() if hasattr(self, "_motioncab_seat_key") else None   # the walk addon
                if mc is None:
                    continue                                  # MotionCab not installed: not in the ring
                if not mc:
                    ok, sub = False, self.t("ra_mc_nokey")
            elif w == "cab_light":                            # 2026-11-07 LAB: the walk addon's, the LAB shown only
                from .release_scope import lab_shown
                if not lab_shown(s) or not hasattr(self, "cab_light_toggle"):
                    continue
            elif w == "defrost":                              # 2026-11-10: only with TruckerLifeLook installed
                if not (hasattr(self, "look_installed") and self.look_installed()):
                    continue
                sub = self.t("ra_defrost_on") if s.get("look_defrost") else self.t("ra_defrost_off")
            elif w in ("sleep", "pretrip", "noloads") and moving:
                ok, sub = False, self.t("rad_stopped")
            elif w == "radio":
                sub = self.t("ra_radio_on") if s.get("radio_on") else self.t("ra_radio_off")
            elif w in ("radio_next", "radio_prev") and not s.get("radio_on"):
                ok, sub = False, self.t("ra_radio_is_off")
            out.append((w, label, sub, ok))
        return out

    def _radial_key(self, down: bool, menu: str = "needs"):
        """From app_keys: the radial key pressed (open) / let go (close; the probe answers with what was picked)."""
        if down:
            if getattr(self, "_inv_open", False) or getattr(self, "_radial_open", False):
                return
            if self.settings.get({"needs": "radial_on", "mods": "mods_menu_on"}.get(menu, "radial_x_on")) is False:
                return
            with probe_dashboard.lock:
                connected = bool(probe_dashboard.state.get("connected"))
            if not connected:
                return
            icons = str(self.settings.get("inv_icons") or "gamey")
            folder = ICONS / (icons if icons in ICON_SETS else "gamey")
            rows = []
            if menu == "mods":                                     # 0.74.23.18: the Mods menu (mods_menu.py)
                wedges = self._mods_menu_rows() if hasattr(self, "_mods_menu_rows") else []
            else:
                wedges = self._radial_items() if menu == "needs" else self._radial_actions()
            if not wedges:
                self._log("Radial: no mod with keys found for the Mods menu" if menu == "mods"
                          else "Radial: nothing ticked for this ring (Settings)")
                return
            if menu == "actions" and self.settings.get("radial_x_smart") is not False:
                wedges = self._radial_plan(wedges)                 # 0.74.8: two levels, adaptive, favorites
            for row in wedges:
                w, label, sub, ok = row[:4]
                parent, flags = (row[4], row[5]) if len(row) > 5 else ("", "")
                key = CAT_ICON.get(w[4:], "") if w.startswith("cat:") else w
                png = folder / f"{ICON.get(key, 'act_' + key)}.png"   # the actions: act_<id>.png, else text
                path = str(png) if icons != "none" and w != "inventory" and png.is_file() else "-"
                rows.append("|".join(x.replace("|", "/").replace("\t", " ")
                                     for x in (w, label, sub, "1" if ok else "0", path, parent, flags)))
            self._radial_seen = self._radial_event().get("seq") or 0
            probe_dashboard.send_command("RADIAL items " + "\t".join(rows))
            # 0.73.88 (the maintainer: "the radial does NOT pause the game"): paused while the ring is open, like the inventory
            probe_dashboard.send_command(f"RADIAL pause {0 if self.settings.get('radial_pause') is False else 1}")
            probe_dashboard.send_command("RADIAL open")
            self._radial_open, self._radial_wait, self._radial_menu = True, 0.0, menu
        elif getattr(self, "_radial_open", False):
            self._radial_open = False
            probe_dashboard.send_command("RADIAL close")
            self._radial_wait = time.monotonic() + 1.0          # the probe's answer comes with the next frames

    def _radial_state(self) -> str:
        from .radial_plan import state_of
        d = probe_dashboard.telemetry()
        sp = d.get("truck.speed")
        moving = isinstance(sp, (int, float)) and abs(sp) > 0.5
        parked = d.get("truck.brake.parking") is True
        return state_of(moving, parked, bool(getattr(self, "_walking", False)))

    def _radial_plan(self, wedges) -> list:
        """0.74.8: the X ring for the moment: categories, the favorites this state has grown (radial_plan.py)."""
        from .radial_plan import Usage, plan
        state = self._radial_state()
        usage = Usage(self.settings.get("radial_usage"))
        new = usage.seen(state)
        self.settings.set("radial_usage", usage.to_dict())
        self._radial_x_state = state
        out = []
        for row in plan(wedges, state, usage.favorites(state), new):
            w = row[0]
            if w.startswith("cat:"):                               # the category's own name and how many it holds
                row = (w, self.t("rcat_" + w[4:]), self.t("rcat_n", n=row[2]), True, "", "c")
            out.append(row)
        return out

    def _radial_event(self) -> dict:
        return probe_dashboard.core_event("spf.radial")

    def _radial_tick(self):
        # 0.73.81: poll while the ring is open too, so a click applies at once (not only on key release)
        if not (getattr(self, "_radial_open", False) or getattr(self, "_radial_wait", 0.0)):
            return
        ev = self._radial_event()
        seq = ev.get("seq") or 0
        if seq != (getattr(self, "_radial_seen", 0) or 0):
            self._radial_seen = seq
            self._radial_wait = 0.0
            was_open = getattr(self, "_radial_open", False)
            self._radial_open = False
            if was_open:                                 # a click closed it on the probe side - close it here too
                probe_dashboard.send_command("RADIAL close")
            pick = str(ev.get("pick") or "")
            if pick:
                if getattr(self, "_radial_menu", "needs") == "needs":
                    if hasattr(self, "needs"):
                        self._radial_use(pick)
                elif self._radial_menu == "mods":
                    if hasattr(self, "_mods_menu_act"):
                        self._mods_menu_act(pick)
                elif self._radial_act(pick) and getattr(self, "_radial_x_state", None):
                    from .radial_plan import Usage                 # 0.74.8: what you use grows into a favorite
                    usage = Usage(self.settings.get("radial_usage"))
                    usage.record(self._radial_x_state, pick)
                    self.settings.set("radial_usage", usage.to_dict())
        elif getattr(self, "_radial_wait", 0.0) and time.monotonic() > self._radial_wait:
            self._radial_wait = 0.0
            self._radial_open = False
            self._log("Radial: no answer from Trucker Life Core")

    def _radial_use(self, w: str) -> bool:
        nd = getattr(self, "needs", None)                 # FW-11: no needs addon, nothing to take
        if nd is None:
            return False
        ok = dict((i[0], i[3]) for i in self._radial_items()).get(w)
        if not ok:
            return False
        if w == "inventory":
            if hasattr(self, "_inv_show"):
                self._inv_show()
            return True
        if w == "stretch":
            nd.actions = []
            nd._quick_stretch(time.monotonic())  # noqa: SLF001 - the needs' own short stretch in the seat
            done = True
        else:
            done = nd.use_now(w)
        if done:
            self._log(f"Radial: {w}")
            if hasattr(self, "_interop_actions"):
                self._interop_actions(nd.actions)
            if nd.config.action_sounds and nd.actions and hasattr(self, "announcer"):
                self.announcer.play(list(dict.fromkeys(nd.actions)))
            if hasattr(self, "needs_path"):
                nd.save(self.needs_path)
        return done

    def _radial_act(self, w: str) -> bool:
        """0.73.54: what the actions ring does - the same as the old keys."""
        ok = dict((i[0], i[3]) for i in self._radial_actions()).get(w)
        if not ok:
            return False
        self._log(f"Radial: {w}")
        if w.startswith("cb_"):
            return probe_dashboard.send_command(f"KEY CB.report_{w[3:]}")
        if w == "laptop":                                   # 0.74.25.32: the app page over the game
            return self._screen_open() if hasattr(self, "_screen_open") else False
        if w == "weigh":
            return probe_dashboard.send_command("KEY Scale.weigh")
        if w == "sleep" and hasattr(self, "_sleep_start"):
            # 0.78.1 (the maintainer: "3-4 s between the click in the ring and the sleep menu - the wait is for get in / out /
            # up, not here"): the dial at once; it pauses the game itself, so the ring's pause may stay
            self._sleep_start(from_ring=True)
        elif w == "pretrip" and hasattr(self, "_pretrip_key_press"):
            self._after_unpause(self._pretrip_key_press)    # 0.73.76: exactly what the pre-trip key does
        elif w == "noloads" and hasattr(self, "waits_no_loads"):
            self.waits_no_loads()
        elif w == "cab_light" and hasattr(self, "cab_light_toggle"):
            return self.cab_light_toggle()
        elif w == "defrost" and hasattr(self, "look_defrost_toggle"):
            return self.look_defrost_toggle()
        elif w == "mc_seat":
            from .hotkey import send_key
            return send_key((self._motioncab_seat_key() if hasattr(self, "_motioncab_seat_key") else None) or "")
        elif w == "radio" and hasattr(self, "_radio_key_event"):
            self._radio_key_event("next", "long")              # on / off, like R held
        elif w in ("radio_next", "radio_prev") and hasattr(self, "_radio_key_event"):
            self._radio_key_event("seek_up" if w == "radio_next" else "seek_down", "short")   # 0.73.88: up / down the dial
        return True
