"""0.74.25.55: the gas station shop, on foot (the maintainer 2026-11-01: "a working shopping menu - so we do not have the shops
for nothing"). Step 1: the doors near the truck go to the core (SHOPDOORS, shop_doors.py); standing at one on foot it
shows "[F] Shop" and F comes back as the event "shop_door". Until the shop menu is in (step 2), F runs the shopping
rules (the same as the shopping key) right there."""
from __future__ import annotations

import time

from . import probe_dashboard


class ShopMixin:
    def _shop_doors_tick(self, d: dict | None = None):
        """Every 3 s: the doors within 1.5 km of the truck to the core (only when the set changes)."""
        now = time.monotonic()
        if now - getattr(self, "_shopd_at", 0.0) < 3.0 or self.settings.get("shop_doors_on") is False:
            return
        self._shopd_at = now
        if not probe_dashboard.state.get("connected"):
            self._shopd_sent = self._cabanim_sent = self._shop_reach_sent = None
            return
        # 0.74.25.58: getting in climbs the steps (core CABANIM; Settings cab_anim_on, on by default)
        anim = "CABANIM " + ("0" if self.settings.get("cab_anim_on") is False else "1")
        if anim != getattr(self, "_cabanim_sent", None) and probe_dashboard.send_command(anim):
            self._cabanim_sent = anim
        # dev 2026-11-07 (LAB; the maintainer: "Sa repari/construiesti si mersul la magazin"): without the walk physics the walk
        # stays within 25 m of the truck - the core lets it reach a station's shop door (core 0.9.69 WALK reachdoor)
        reach = "WALK reachdoor " + ("0" if self.settings.get("shop_walk_reach") is False else "1")
        if reach != getattr(self, "_shop_reach_sent", None) and probe_dashboard.send_command(reach):
            self._shop_reach_sent = reach
        if d is None:
            d = probe_dashboard.telemetry()
        from .shop_doors import ShopDoors, command
        if getattr(self, "_shopd", None) is None:
            self._shopd = ShopDoors()
        pos = d.get("truck.world.placement") or [None, None, None]
        doors = self._shopd.near(pos[0], pos[2]) if len(pos) >= 3 else []
        line = command(doors)
        if line != getattr(self, "_shopd_sent", None) and probe_dashboard.send_command(line):
            if doors and not getattr(self, "_shopd_sent", None):
                self._log(f"Shop doors: {len(doors)} near the truck (the nearest {doors[0][0]})")
            self._shopd_sent = line
        self._shop_door_event()

    def _shop_poll(self):
        """Every poll: the shop menu's clicks (fast, the basket answers at once)."""
        self._shop_menu_tick()

    def _shop_door_event(self):
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            ev = session.last_events.get("spf.shop_door")
        if not ev or ev is getattr(self, "_shopd_ev", None):       # each F is a new event dict from the session
            return
        self._shopd_ev = ev
        self.shop_open_at_door(int(ev.get("i", -1)) if isinstance(ev, dict) else -1)

    def shop_open_at_door(self, door: int):
        """F at a shop door: the shop menu (0.74.25.58); without the cab's grids (or the menu off) the shopping rules, as
        the shopping key does (bought, paid at the next refuel)."""
        self._log(f"Shop: [F] at door {door}")
        needs = getattr(self, "needs", None)
        if self.settings.get("shop_menu_on") is not False and needs is not None and needs.storage is not None:
            self.shop_menu_open(door)
            return
        session = probe_dashboard.session
        if session is None:
            return
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        session.run_trigger("shop", {"shop.reason": "door"})
        if hasattr(self, "_kit_after_shop"):
            self._kit_after_shop(gt)
        self._toast(self.t("shop_done", r=self.t("shop_door")), "money", "wallet", self.t("ph_shop"), "info")
        if hasattr(self, "load_pending"):
            self.load_pending()

    # -- 0.74.25.58: the shop menu (core shop_menu.hpp) - categories, cards, the basket, Pay -------------------------
    def _shop_products(self):
        from .shop_catalog import products
        hidden = set() if self.settings.get("inv_cigs") else {"cigarettes"}   # as the inventory (Settings inv_cigs)
        return products(hidden)

    def shop_menu_open(self, door: int = -1):
        from .shop_catalog import CATEGORIES
        self._shopm = {"door": door, "cart": {}, "seen": self._shop_clicks(), "msg": ""}
        cats = [c for c in CATEGORIES if any(p.cat == c[0] for p in self._shop_products())]
        send = probe_dashboard.send_command
        send("SHOP text " + "\t".join((self.t("shopm_title"), self.t("shopm_sub"), self.t("shopm_basket"),
                                        self.t("shopm_total"), self.t("shopm_pay"), self.t("shopm_close"),
                                        self.t("shopm_empty"), "1" if self.settings.get("inv_pause") is not False else "0")))
        send("SHOP cats " + "\t".join(f"{cid}|{self.t('shopm_cat_' + cid)}" for cid, _label in cats))
        self._shop_menu_send()
        send("SHOP open")
        self._log("Shop: menu open")

    def _shop_menu_send(self):
        from .shop_catalog import icon_path, money
        m = getattr(self, "_shopm", None)
        if not m:
            return
        icons = str(self.settings.get("inv_icons") or "gamey")
        clean = lambda s: str(s).replace("|", "/").replace("\t", " ")   # noqa: E731
        rows = []
        for p in self._shop_products():
            rows.append("|".join((p.id, p.cat, clean(self.t("shopm_p_" + p.id)), money(p.cents), icon_path(p, icons) or "-",
                                  str(m["cart"].get(p.id, 0)), clean(self.t("shopm_n_" + p.id) if p.note else ""))))
        probe_dashboard.send_command("SHOP items " + "\t".join(rows))
        probe_dashboard.send_command(f"SHOP sum {money(self._shop_total())}\t{m['msg']}")

    def _shop_total(self) -> int:
        from .shop_catalog import BY_ID
        m = getattr(self, "_shopm", None) or {"cart": {}}
        return sum(BY_ID[i].cents * n for i, n in m["cart"].items() if i in BY_ID)

    def _shop_clicks(self) -> dict:
        session = probe_dashboard.session
        if session is None:
            return {}
        with session._lock:  # noqa: SLF001
            ev = session.last_events.get("spf.shop") or {}
        return dict(ev.get("c") or {})

    def _shop_fits(self, cart: dict) -> str | None:
        """None when everything in the basket finds room in the cab's grids, else the product that does not."""
        from .cab_storage import Storage
        from .shop_catalog import BY_ID
        st = self.needs.storage
        trial = Storage.from_dict(st.to_dict())
        for pid, n in cart.items():
            for _ in range(n):
                if trial.add(BY_ID[pid].kind) is None:
                    return pid
        return None

    def _shop_menu_tick(self):
        m = getattr(self, "_shopm", None)
        if not m:
            return
        now = self._shop_clicks()
        grew = {k: n - m["seen"].get(k, 0) for k, n in now.items() if n > m["seen"].get(k, 0)}
        m["seen"] = now
        if not grew:
            return
        from .shop_catalog import BY_ID
        for key, n in grew.items():
            if key == "close":
                return self.shop_menu_close()
            if key == "pay":
                return self._shop_pay()
            what, _, pid = key.partition(".")
            if pid not in BY_ID:
                continue
            for _ in range(n):
                if what == "add":
                    trial = dict(m["cart"], **{pid: m["cart"].get(pid, 0) + 1})
                    full = self._shop_fits(trial)
                    if full:
                        m["msg"] = self.t("shopm_no_room", p=self.t("shopm_p_" + full))
                        break
                    m["cart"], m["msg"] = trial, ""
                elif what == "sub" and m["cart"].get(pid):
                    m["cart"][pid] -= 1
                    if not m["cart"][pid]:
                        del m["cart"][pid]
                    m["msg"] = ""
        self._shop_menu_send()

    def _shop_pay(self):
        """Pay: the money (the Ledger, charged like every expense of ours) and the goods into the cab's grids."""
        from .shop_catalog import BY_ID, money
        m = self._shopm
        if not m["cart"]:
            m["msg"] = self.t("shopm_nothing")
            return self._shop_menu_send()
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        st, put, by_cat = self.needs.storage, 0, {}
        for pid, n in m["cart"].items():
            p = BY_ID[pid]
            for _ in range(n):
                if st.add(p.kind) is None:
                    continue                                        # checked before: never expected
                put += 1
                by_cat[p.category] = by_cat.get(p.category, 0) + p.cents
        total = sum(by_cat.values())
        for cat, cents in by_cat.items():
            if hasattr(self, "_ow_expense"):
                self._ow_expense(cat, cents, "Gas station shop", gt)
        self.needs._grid_mirror()                                   # noqa: SLF001
        if getattr(self, "needs_path", None):
            self.needs.save(self.needs_path)
        what = ", ".join(f"{n} x {self.t('shopm_p_' + pid)}" for pid, n in m["cart"].items())
        self._log(f"Shop: paid {money(total)} - {what}")
        self._toast(self.t("shopm_paid", f=money(total)), "money", "wallet", self.t("ph_shop"), "good")
        self.shop_menu_close()

    def shop_menu_close(self):
        self._shopm = None
        probe_dashboard.send_command("SHOP close")
        self._log("Shop: menu closed")
