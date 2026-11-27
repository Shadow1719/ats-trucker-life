"""2026-11-09: refuel on foot (the maintainer: "vreau sa pot alimenta DOAR de jos"; the 5 steps in core foot_fuel.hpp). The app tells the core the pumps near the truck, the truck's
filler and the station's nozzle; on foot_put it charges the fuel and shows the points card. No clock is moved ("timpul petrecut FIZIC la pompa e suficient")."""
from __future__ import annotations

import time

import random

from . import foot_fuel, probe_dashboard, res

FLOW_AFTER_S = 40.0        # the game's refuel episode closes a few seconds after the last litre


class FootFuelMixin:
    def _foot_init(self):
        if not hasattr(self, "_foot_pumps"):
            self._foot_pumps = foot_fuel.Pumps()
            self._foot_fillers = foot_fuel.Fillers()
            self._foot_sent, self._foot_last_ev = {}, {}
            self._foot_holding, self._foot_until, self._foot_near = False, 0.0, 0
            self._foot_broken, self._foot_pending = False, None

    def _foot_send(self, key: str, line: str):
        if self._foot_sent.get(key) != line and probe_dashboard.send_command(line):
            self._foot_sent[key] = line

    def _foot_on(self, d: dict | None = None) -> bool:
        """The core blocks the game's Enter while this is on, so only where the walk can really do it: the walk is here and on, the truck burns diesel."""
        if self.settings.get("foot_on") is not True or not hasattr(self, "_door_tick") or self.settings.get("door_exit_on") is False:
            return False
        return "vnr_e" not in str((d or {}).get("truck.id") or getattr(self, "truck", "") or "")

    def foot_refuel_is_ours(self) -> bool:
        """The game's refuel episode that just closed: ours, so the ledger and the bank leave it alone (a charge of ours pays it, or it was undone)."""
        if not hasattr(self, "_foot_pumps"):
            return False
        return self._foot_holding or time.monotonic() < self._foot_until

    def _foot_tick(self, d: dict | None = None):
        self._foot_init()
        now = time.monotonic()
        self._foot_events()
        if now - getattr(self, "_foot_at", 0.0) < 1.0:
            return
        self._foot_at = now
        if not probe_dashboard.state.get("connected"):
            self._foot_sent = {}
            return
        s = self.settings
        if d is None:
            d = probe_dashboard.telemetry()
        on = self._foot_on(d)
        self._foot_send("on", f"FOOT on {1 if on and not self._foot_broken else 0}")
        self._foot_send("marker", f"FOOT marker {1 if s.get('foot_marker') is True else 0}")
        self._foot_send("hose", f"FOOT hose {float(s.get('foot_hose') or 6):.1f}")
        self._foot_send("rate", f"FOOT rate {float(s.get('foot_rate') or 8):.1f}")
        if not on:
            return
        f = self._foot_fillers.filler(d.get("truck.id"), (getattr(self, "cab", None) or {}).get("accessories"))
        self._foot_send("filler", f"FOOT filler {f[0]:.2f} {f[1]:.2f} {f[2]:.2f} {f[3]:.2f}" if f else "FOOT filler none")
        pos = d.get("truck.world.placement") or [None, None, None]
        if not isinstance(pos[0], (int, float)) or abs(d.get("truck.speed") or 0) > 3:
            self._foot_near = 0                                # on the road: the next stop's pumps decide, not the last one's
            return
        rows = self._foot_pumps.near(pos[0], pos[2])
        self._foot_near = len(rows)
        self._foot_send("pumps", foot_fuel.pumps_command(rows))
        if rows:
            chain = None
            if hasattr(self, "loyalty"):
                chain = self.loyalty.chain_at(rows[0][0], rows[0][2])
            v, c = foot_fuel.nozzle_for(chain, rows[0][0], rows[0][2])
            try:
                folder = res.find("assets", "needs", f"nozzle_{v}_skin.png").parent
            except (OSError, ValueError):
                return
            self._foot_send("nozzle", f"FOOT nozzle {folder} {v} {c[0]} {c[1]} {c[2]}")

    def _foot_new(self, name: str) -> dict | None:
        session = probe_dashboard.session
        if session is None:
            return None
        with session._lock:  # noqa: SLF001
            ev = session.last_events.get(f"spf.{name}")
        if ev is None or ev is self._foot_last_ev.get(name):       # each one is a new dict from the session
            return None
        self._foot_last_ev[name] = ev
        return ev

    def _foot_hold_rules(self):
        """2026-11-10 (the maintainer: "cardul de bonus, sa apara cand pui pistolul inapoi in pompa ... si banii la fel"): the
        expense rules' refuel (and with it the card terminal) waits while the nozzle is in hand (expense_pipeline)."""
        pipe = getattr(probe_dashboard.session, "pipeline", None)
        if pipe is not None and getattr(pipe, "hold_refuel", 0) is None:
            pipe.hold_refuel = lambda: bool(getattr(self, "_foot_holding", False))
        return pipe

    def _foot_events(self):
        self._foot_hold_rules()
        if self._foot_new("foot_pick") is not None:
            self._foot_holding = True
            self._log("Refuel on foot: the nozzle is in hand")
        ev = self._foot_new("foot_fail")
        if ev is not None:
            why = str(ev.get("why") or "")
            if why.startswith(("no telemetry fuel", "no vehicle seen")):
                self._log(f"Refuel on foot: not yet ({why})")          # the game is still starting: the next try may work
            else:
                self._foot_broken = True
                self._foot_send("on", "FOOT on 0")
                self._log(f"Refuel on foot: the tank cannot be written here ({why}); the game's own refuel stays")
            self._toast(self.t("foot_fail"), "money", "warn", self.t("foot_card"), "bad")
        if self._foot_new("foot_fill") is not None:
            self._foot_fill()
        ev = self._foot_new("foot_zone")
        if ev is not None:
            try:
                self._foot_game_price = float(ev.get("price") or 0)
            except (TypeError, ValueError):
                self._foot_game_price = 0.0
            if ev.get("blocked") == 1:
                self._toast(self.t("foot_zone_hint"), "money", "info", self.t("foot_card"), "info")
        ev = self._foot_new("foot_put")
        if ev is not None:
            self._foot_put(ev)

    def _foot_fill(self):
        """"nu e nevoie de motor oprit, dar putem avea un warning, si eventual o amenda foaaarte rara": told once a refuel."""
        with probe_dashboard.lock:
            on = (probe_dashboard.state.get("data") or {}).get("truck.engine.enabled")
        if on and not getattr(self, "_foot_engine", False):
            self._foot_engine = True
            self._toast(self.t("foot_engine"), "money", "warn", self.t("foot_card"), "info")

    def _foot_engine_fine(self, gt):
        """The engine ran while filling: now and then somebody notices. Only with the law addon's expense; a switch, a sum, how rare."""
        if not getattr(self, "_foot_engine", False):
            return
        self._foot_engine = False
        s = self.settings
        if s.get("foot_fine") is False or not hasattr(self, "_ow_expense"):
            return
        odds = max(2, int(s.get("foot_fine_odds") or 150))
        if random.randrange(odds) != 0:
            return
        usd = max(1, int(s.get("foot_fine_usd") or 150))
        if self._ow_expense("fines", usd * 100, "Fine: engine running while refuelling", gt, f"footfine:{int(gt or 0)}"):
            self._toast(self.t("foot_fined", a=f"{usd:,}"), "money", "warn", self.t("foot_card"), "bad")
            self._log(f"Refuel on foot: fined ${usd} for the running engine")
            if hasattr(self, "_ledger_profile"):
                lg = self._ledger_profile()
                if lg is not None and hasattr(lg, "add_record"):
                    lg.add_record("CONVICTION", "Engine running while refuelling", None, "", "", usd * 100, f"footfine:{int(gt or 0)}")

    def _foot_price(self) -> float:
        """$ a litre: what the game itself would have charged on this marker; else our economy mod's; else the ledger's estimate."""
        if getattr(self, "_foot_game_price", 0) > 0:
            return self._foot_game_price
        if hasattr(self, "_state_fuel_price"):
            p = self._state_fuel_price()
            if p:
                return p
        from .ledger_ui import DIESEL_EST
        return DIESEL_EST / foot_fuel.GALLON_L

    def _foot_put(self, ev: dict):
        self._foot_holding = False
        self._foot_until = time.monotonic() + FLOW_AFTER_S
        try:
            litres = float(ev.get("litres") or 0)
        except (TypeError, ValueError):
            litres = 0.0
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        gal = litres / foot_fuel.GALLON_L
        if litres >= 0.5:
            cents = foot_fuel.cost_cents(litres, self._foot_price())
            if hasattr(self, "_ow_expense"):
                self._ow_expense("fuel", cents, f"Diesel, {gal:.1f} gal", gt, f"foot:{int(gt or 0)}:{int(litres * 10)}")
            self._log(f"Refuel on foot: {litres:.1f} L = {gal:.1f} gal, ${cents / 100:,.2f}")
        self._foot_engine_fine(gt)
        pipe = self._foot_hold_rules()
        if pipe is not None and hasattr(pipe, "release_refuel") and pipe.release_refuel():
            self._log("Refuel on foot: the nozzle is back - the refuel's rules and the card now")
        pending, self._foot_pending = self._foot_pending, None
        if pending and hasattr(self, "pump_show"):
            self.pump_show(*pending)

    def foot_defer_card(self, chain, ev, gallons) -> bool:
        """"la sfarsit card de puncte": the terminal waits for the nozzle to go back."""
        if not hasattr(self, "_foot_pumps") or not self._foot_holding:
            return False
        if self._foot_pending:
            gallons += self._foot_pending[2]
        self._foot_pending = (chain, ev, gallons)
        return True
