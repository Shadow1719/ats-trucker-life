"""0.73.48-0.73.49: the driver's inventory in the game (key I) - the maintainer: "DayZ-like: every item an icon, every storage
space a limited room; no water above the steering wheel, no snacks on the floor; in game like the phone, clickable".

The storage is the needs' own grids (companion/cab_storage.py via needs.py); the probe draws them over the game
(tools/spf-probe/inventory.hpp) and counts the clicks, the app applies them and sends the state back. Pick an item
up, put it in another space (only where it fits and belongs), turn it, use one, throw it away; per need stock a Min
(restock when at / below) and a Max (restock up to) - the shop / refuel buys only what still finds room."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import time
from pathlib import Path

from . import probe_dashboard

from .radial_plan import ICONS as _HOST_ICONS, ICON_SETS  # noqa: E402,F401 - 0.74.26: the radial (Base) needs them too


def _icon_dirs() -> list:
    """ S13: the inventory pictures are packaged with the needs addon (next to this file in its folder);
    the host's companion/assets/inventory holds only the radio's ring icons. Own folder first, then the host's."""
    return res.dirs("assets", "inventory")          # 2026-11-08: find() stopped at the Framework's folder (radio icons only)


def _icon(icon_set: str, name: str):
    for base in _icon_dirs():
        png = base / icon_set / f"{name}.png"
        if png.is_file():
            return png
    return _icon_dirs()[0] / icon_set / f"{name}.png"


ICONS = _HOST_ICONS


class InventoryMixin:
    def _inv_toggle(self):
        if getattr(self, "_inv_open", False):
            self._inv_close()
        else:
            self._inv_show()

    def _inv_show(self):
        s = self.settings
        if s.get("inv_on") is False:
            return
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            return
        mp = probe_dashboard.multiplayer()
        pause = s.get("inv_pause") is not False and not mp            # never pause a multiplayer game
        only = getattr(self, "_inv_only", None)                       # 0.74.25.25: the fridge - your hands + its shelves
        if only:
            pause = False                                             # standing at the fridge: the hum, the clock on
        self._inv_open, self._inv_sent = True, {}
        self._inv_seen = self._inv_counters()                         # clicks from before do not count again
        send = probe_dashboard.send_command
        send("INV text " + "\t".join((
            self.t("fridge_title" if only else "inv_title"), self.t("fridge_hint" if only else "inv_hint"),
            self.t("inv_use"), self.t("inv_drop"),
            self.t("inv_close", k=str(s.get("inv_key") or "i").upper()), "1" if pause else "0", self.t("inv_min"),
            self.t("inv_max"), self.t("inv_have"), self.t("inv_reach"), self.t("inv_empty"), self.t("inv_unpack"),
            # 0.74.23.21 (probe 0.8.91): the rebuilt window
            self.t("inv_types"), self.t("inv_in_hand"), self.t("inv_paused"), self.t("inv_restock"),
            self.t("inv_at_hand"), self.t("inv_moves"))))
        from .cab_storage import KINDS, PIECE
        hidden = self._inv_hidden()
        send("INV kinds " + "\t".join(f"{k.id}|{self._inv_label('inv_k_' + k.id)}|{k.w}|{k.h}|"
                                       f"{self._inv_label('inv_a_' + k.id)}|{k.stock}|{int(k.id in PIECE)}|"
                                       f"{self._inv_label('inv_do_' + k.id)}"
                                       for k in KINDS.values() if k.id not in hidden))
        icons = str(s.get("inv_icons") or "gamey")
        for k in KINDS:
            png = _icon(icons if icons in ICON_SETS else "gamey", k)
            if icons != "none" and png.is_file():
                send(f"INV icon {k}|{png}")
            elif icons == "none":
                send(f"INV icon {k}|-")
            if icons != "none":
                for n, name in self._inv_variants(k):                 # 0.73.51: a pack drawn as what is left in it
                    png = _icon(icons if icons in ICON_SETS else "gamey", name)
                    if png.is_file():
                        send(f"INV icon {k}@{n}|{png}")
        self._inv_state(force=True)
        send("INV open")
        self._log("Inventory: open" + (" (game paused)" if pause else ""))

    def _inv_hidden(self) -> set:
        """0.74.23.21: kinds never shown (the maintainer, a former smoker: "hide the cigarettes" - Settings switch inv_cigs)."""
        return set() if self.settings.get("inv_cigs") else {"cigarettes"}

    @staticmethod
    def _inv_variants(kind: str) -> list:
        """(units, icon name) for the pictures of a part-used pack / jar: <pack>_<n left>, the jar by level."""
        from .cab_storage import KINDS, PIECE
        if kind not in PIECE:
            return []
        full = KINDS[kind].units
        if kind == "coffee_jar":
            out = []
            for n in range(1, full):
                q = n / full
                if q < 0.875:
                    out.append((n, f"{kind}_{75 if q >= 0.625 else 50 if q >= 0.375 else 25}"))
            return out
        return [(n, f"{kind}_{n}") for n in range(1, full)]

    def _inv_label(self, key: str) -> str:
        return self.t(key).replace("|", "/").replace("\t", " ")

    def _inv_close(self):
        self._inv_open = False
        probe_dashboard.send_command("INV close")
        self.needs.save(self.needs_path)
        self._log("Inventory: closed")
        self._inv_closed()

    def _inv_closed(self):
        """0.74.25.25: the fridge's door closes with it."""
        if getattr(self, "_inv_only", None) and hasattr(self, "fridge_closed"):
            self.fridge_closed()

    def _inv_state(self, force: bool = False):
        """The spaces, the items and the per-stock panel - each line only when it changed."""
        from .cab_storage import SPACES, KINDS
        from .needs import STOCK_TAGS
        nd = self.needs
        st = nd.storage
        lines = {}
        only = getattr(self, "_inv_only", None)                       # 0.74.25.25: the fridge
        if st is not None:
            lines["spaces"] = "INV spaces " + "\t".join(
                f"{sp}|{self._inv_label('inv_s_' + sp)}|{SPACES[sp].w}|{SPACES[sp].h}|{int(SPACES[sp].reach)}|"
                + ",".join(k for k in KINDS if st.accepts(sp, k)) for sp in st.spaces if not only or sp in only)
            hidden = self._inv_hidden()
            lines["items"] = "INV items " + "\t".join(
                f"{i.uid}|{i.kind}|{i.space}|{i.x}|{i.y}|{int(i.turned)}|{i.units}" for i in st.items
                if i.kind not in hidden)
        lines["stocks"] = "INV stocks " + ("" if only else "\t".join(
            f"{t}|{self._inv_label('inv_' + t)}|{nd.total(t)}|{nd.stock.get(t, 0) if t in nd.have else 0}|"
            f"{nd.target_min(t)}|{nd.target_max(t)}" for t in STOCK_TAGS if nd.space(t) > 0 or nd.total(t) > 0))
        sent = getattr(self, "_inv_sent", None) or {}
        for key, line in lines.items():
            if (force or sent.get(key) != line) and probe_dashboard.send_command(line):
                sent[key] = line
        self._inv_sent = sent

    def _inv_counters(self) -> dict:
        session = probe_dashboard.session
        if session is None:
            return {}
        with session._lock:  # noqa: SLF001
            ev = dict(session.last_events.get("spf.inv") or {})
        c = ev.get("c")
        return {"seq": ev.get("seq") or 0, "c": dict(c) if isinstance(c, dict) else {}}

    def _inv_tick(self):
        """From the 50 ms key loop while the inventory is open: apply new clicks, keep the state current."""
        if not getattr(self, "_inv_open", False):
            return
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            self._inv_open = False
            return
        now = self._inv_counters()
        seen = getattr(self, "_inv_seen", None) or {"seq": 0, "c": {}}
        if (now.get("seq") or 0) < (seen.get("seq") or 0):
            seen = {"seq": 0, "c": {}}                               # the probe restarted: its counters too
        changed = False
        for key, n in (now.get("c") or {}).items():
            try:
                delta = int(n) - int((seen.get("c") or {}).get(key, 0))
            except (TypeError, ValueError):
                continue
            if delta > 0:
                changed |= self._inv_apply(key, delta)
        self._inv_seen = now
        if changed:
            self.needs.save(self.needs_path)
        if changed or time.monotonic() - getattr(self, "_inv_rows_at", 0.0) > 1.0:
            self._inv_rows_at = time.monotonic()
            self._inv_state(force=changed)

    def _inv_apply(self, key: str, n: int) -> bool:
        nd = self.needs
        if key == "all.close":
            self._inv_open = False
            nd.save(self.needs_path)
            self._log("Inventory: closed (button)")
            self._inv_closed()
            return False
        parts = key.split(".")
        try:
            if parts[0] == "m" and len(parts) == 6:                     # m.<uid>.<space>.<x>.<y>.<turned>
                ok = nd.move_item(int(parts[1]), parts[2], int(parts[3]), int(parts[4]), parts[5] == "1")
                if ok:
                    self._log(f"Inventory: moved to {parts[2]}")
                return True                                          # resend either way (a refused move snaps back)
            if parts[0] == "u" and len(parts) == 2:
                from .cab_storage import KINDS
                from .needs import STOCK_TAGS
                it = nd.storage.by_uid(int(parts[1])) if nd.storage is not None else None
                if it is not None and KINDS[it.kind].stock not in STOCK_TAGS:     # 0.74.23.21: items of their own
                    for own in ("kit_use_own",):                                   # 0.74.23.22: the kitchen's
                        r = getattr(self, own)(it, n) if hasattr(self, own) else None
                        if r is not None:
                            return bool(r)
                    return False
                tag = KINDS[it.kind].stock if it is not None else None
                used = False
                for _ in range(n):
                    if nd.use_item(int(parts[1])):
                        used = True
                        if hasattr(self, "_interop_actions"):
                            self._interop_actions(nd.actions)
                        if nd.config.action_sounds and nd.actions and hasattr(self, "announcer"):
                            self.announcer.play(list(dict.fromkeys(nd.actions)))
                return used
            if parts[0] == "x" and len(parts) == 2:                     # 0.73.50: open the pack
                if nd.unpack_item(int(parts[1])):
                    self._log("Inventory: pack opened")
                    return True
                return False
            if parts[0] == "d" and len(parts) == 2:
                if nd.drop_item(int(parts[1])):
                    self._log("Inventory: thrown away")
                    return True
                return False
        except ValueError:
            return False
        tag, _, act = key.partition(".")
        if act in ("min+", "min-", "max+", "max-"):
            which, sign = act[:3], 1 if act.endswith("+") else -1
            cur = nd.target_min(tag) if which == "min" else nd.target_max(tag)
            nd.set_target(tag, which, cur + sign * n)
            self._log(f"Inventory: {tag} {which} -> {nd.target_min(tag) if which == 'min' else nd.target_max(tag)}")
            return True
        if act in ("have+", "have-"):                                 # (the 0.73.48 table)
            nd.adjust(tag, n if act.endswith("+") else -n)
            return True
        if act == "use":
            return nd.use_now(tag)
        return False
