"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Real Economy (free addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
from . import probe_dashboard
from .live_charger import LiveCharger
from .mod_bundle import part as _mb_part
from .rules_form import FormError
from .rules_form import apply_values
from .rules_form import describe
from .rules_form import fields_for
from .rules_form import labels
from .rules_form import numeric_leaves
from .rules_form import trigger_name
from .ui_util import dollars
from pathlib import Path
from tkinter import ttk
import json
import tkinter as tk

from . import ui_state

from . import settings_store
from dataclasses import asdict


class EconomyActionsMixin:
    ACTION_HANDLERS = ((907, '_act_economy_907'), (930, '_act_economy_930'), (965, '_act_economy_965'), (969, '_act_economy_969'), (1042, '_act_economy_1042'), (1271, '_act_economy_1271'), (1273, '_act_economy_1273'),)

    APPLY = {"economy": "_apply_economy_card", "market_day": "_apply_market_day", "market": "_apply_market"}

    def _apply_economy_card(self, f, key, v):
        self._apply_economy()

    def _apply_market_day(self, f, key, v):
        self._market_day()

    def _apply_market(self, f, key, v):
        self.settings.set("econ_generator", None)       # offer lifetime lives in the mod: rebuild with ATS closed
        self.feature_status(f.id, self.t("mc_saved"))
        self._later("market", 8000, self._fuel_week_check)

    def _act_economy_907(self, fid, action, arg):
        if not (action in ("loy_join", "loy_remove") and arg in self.loyalty.chains()):
            return False
        (self.loyalty.join if action == "loy_join" else self.loyalty.remove)(arg, getattr(self, "_loy_time", 0) or 0)
        self.loyalty.save(self.loyalty_path)
        self._log(f"Loyalty: {action[4:]} {arg}")
        return True

    def _act_economy_930(self, fid, action, arg):
        if not (action == "unlock_apply"):
            return False
        self.feature_status(fid, self._unlocks_apply())
        return True

    def _act_economy_965(self, fid, action, arg):
        if not (action == "ins_quote" and hasattr(self, "ins_status")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        status(self.ins_status())
        return True

    def _act_economy_969(self, fid, action, arg):
        if not (action in ("pump_test", "pump_test_join")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        ev = {"chain": "Gallon Oil", "gallons": 112.4, "points": 169, "total": 3410, "showers": 1, "tier": "silver",
              "tier_up": None} if action == "pump_test" else None
        status(self.t("pump_sent") if self.pump_show("Gallon Oil", ev, 112.4, demo=True) else self.t("sky_no_probe"))
        return True

    def _act_economy_1042(self, fid, action, arg):
        if not (action == "test_charge"):
            return False
        self.test_charge()
        return True

    def _act_economy_1271(self, fid, action, arg):
        if not (action == "econ_build"):
            return False
        self._econ_build()
        return True

    def _act_economy_1273(self, fid, action, arg):
        if not (action in ("uf_build", "uf_shuffle", "uf_remove")):
            return False
        self._uf_action(action)
        return True

    # -- the buttons -----------------------------------------------------------------------------------------------
    def loyalty_rows(self):
        """For the web UIs: every fuel chain, your card on it (or none) and its perks."""
        from .loyalty import program, tier
        t = self._loy_time if isinstance(getattr(self, "_loy_time", None), (int, float)) else None
        rows = []
        for chain in self.loyalty.chains():
            prog, card = program(chain), self.loyalty.cards.get(chain)
            row = {"chain": chain, "trucks": bool(prog.trucks_welcome), "card": None}
            if card:
                from .ui_util import dollars
                showers = len([x for x in card.showers if t is None or x > t])
                row["card"] = {"tier": self.t("loy_tier_" + tier(card.window_gallons(t))[0]),
                               "text": self.t("loy_card", p=int(card.points), s=showers, g=int(card.gallons), v=dollars(card.saved_cents))}
            perks = [self.t("loy_pts", p=f"{prog.points_per_gallon:g}", c=f"{prog.cents_per_point:g}")]
            perks.append(self.t("loy_shw", g=f"{prog.shower_gallons:g}", d=prog.shower_days) if prog.shower_gallons else self.t("loy_noshw"))
            if prog.store_discount:
                perks.append(self.t("loy_disc", p=prog.store_discount))
            row["perks"] = " · ".join(perks) if prog.trucks_welcome else self.t("loy_no_trucks")
            rows.append(row)
        return {"rows": rows, "join": self.t("loy_join"), "remove": self.t("loy_remove")}

    def _unlocks_apply(self) -> str:
        """0.73.82: the save editor - apply the ticked unlocks to the most recent save (the active profile).
        Fail-closed via save_fields (backup + verify); single player only; refuses with an active delivery."""
        from pathlib import Path

        from . import probe_dashboard, save_fields
        from .save_editor_functional.parser import SaveEditorError
        if probe_dashboard.state.get("connected") and probe_dashboard.multiplayer():
            return self.t("unlock_mp")
        unlocks = tuple(name for name, key in (("visited_cities", "unlock_cities"), ("unlocked_dealers", "unlock_dealers"))
                        if self.settings.get(key))
        skills = bool(self.settings.get("unlock_skills"))
        if not unlocks and not skills:
            return self.t("unlock_none")
        try:
            saves = self.api._saves()                     # newest first
        except Exception:  # noqa: BLE001
            saves = []
        if not saves:
            return self.t("unlock_nosave")
        game = Path(saves[0]["save"])
        done = []
        try:
            if unlocks:
                save_fields.write_unlocks(game, unlocks)
                done += list(unlocks)
            if skills:
                save_fields.write_fields(game, {"adr": 63, "long_dist": 6, "heavy": 6, "fragile": 6,
                                                "urgent": 6, "mechanical": 6})
                done.append("skills")
        except (SaveEditorError, OSError) as e:
            self._log(f"Unlocks: {type(e).__name__}: {e}")
            return str(e)
        names = {"visited_cities": "cities", "unlocked_dealers": "dealers (trucks & cabins)", "skills": "driver skills"}
        what = ", ".join(names.get(d, d) for d in done)
        self._log(f"Unlocks applied to {game.name}: {what}")
        return self.t("unlock_done", what=what)

    def credit_assess(self):
        """The bank's view of you now (credit.py) - None without a profile / ledger."""
        from . import credit
        lg = getattr(self, "ledger", None)
        if lg is None:
            return None
        today = self._game_date() if hasattr(self, "_game_date") else None
        a = credit.assess(lg, today, self.settings.get("credit_cfg"), getattr(self, "_fleet", None))   # F04: loans
        self.feature_status("bank", credit.text(a, self.t))
        return a

    def bank_for_build(self) -> dict:
        """bank_cfg + the trust cap for the economy mod; remembers which tier was written."""
        from . import credit
        from . import economy_mod as em
        bank = dict(em.bank_cfg(self.settings.get("bank_cfg")))
        if self.settings.get("bank_trust") is not False:
            a = self.credit_assess()
            tier = a["tier"] if a else 0
            bank.update(trust_on=1, trust_limit=credit.limit_for(tier, bank), _tier=tier)
        return bank                                     # bank_trust_built is set once the mod really has it

    def _bank_trust_tick(self):
        """Every 2 minutes: the status line; with ATS closed and a new tier, the economy mod is rebuilt."""
        self.root.after(120000, self._bank_trust_tick)
        a = self.credit_assess()
        if not a or self.settings.get("bank_trust") is False:
            return
        from . import economy_mod as em
        from . import mod_bundle as mb
        from . import updater
        if a["tier"] != self.settings.get("bank_trust_built") and mb.part(em.MODS, em.OUT_NAME).is_file() \
                and not updater.ats_running() and not getattr(self, "_credit_building", False):
            self._credit_building = True
            self._log(f"Bank trust: {a['name']} (tier {a['tier']}) - the economy mod is rebuilt for the new credit limit")
            self._econ_build(done_cb=lambda: setattr(self, "_credit_building", False))

    def _econ_revenue(self):
        """For Game mods' New cargo (2026-11-06, moved from actions_gamemods): (pay like the market - the economy part
        has the revenue module and is built, its revenue rule)."""
        from . import economy_mod as em
        from . import mod_bundle as mb
        mods = em.selected_modules(self.settings.get("econ_modules"))
        return "revenue" in mods and mb.part(em.MODS, em.OUT_NAME).is_file(), em.rescale_reward

    def _econ_build(self, done_cb=None):
        from . import economy_mod as em
        s = self.settings
        bank = self.bank_for_build()
        self.feature_status("econ_mod", self.t("econ_working"))

        def work():
            mods = em.selected_modules(s.get("econ_modules"), s.get("sleep_menu"))   # 0.74.16 own_sleep, 0.74.23.41 F05
            return em.build_all(s.get("econ_preset") or "real", mods, market=s.get("market_cfg"),
                                bank=bank)

        def done(res, exc):
            if done_cb:
                done_cb()
            if exc:
                self.feature_status("econ_mod", self.t("econ_fail", e=exc))
                return
            if "_tier" in bank:
                s.set("bank_trust_built", bank["_tier"])
            out, rep, n = res[0]
            if rep.get("signature"):
                s.set("econ_game_sig", rep["signature"])
                s.set("econ_generator", em.GENERATOR)
                self._market_day()
            extra = "\n".join(self.t("econ_addon", f=o.name) for o, _r, _n in res[1:])
            self.feature_status("econ_mod", self.t("econ_done", n=n, p=out, c=", ".join(f"{k} {v}" for k, v in rep["changed"].items()))
                                + ("\n" + extra if extra else ""))
            self._log(f"Economy mod generated: {out} ({n} files) + {len(res) - 1} map-mod add-on(s)")
        self._run(work, done)

    def _uf_action(self, action):
        import secrets
        from . import used_truck_mod as um
        if getattr(self, "_uf_busy", False):
            return
        self._uf_busy = True

        def done_build(res, exc):
            self._uf_busy = False
            if exc:
                # 0.74.23.17: it failed silently since 2026-10-25 (Generate waited for it forever) - logged, and the
                # Generate's progress counts it as finished with an error
                self._log(f"Used fleet: FAILED - {type(exc).__name__}: {exc}")
                self._bundle_failed = dict(getattr(self, "_bundle_failed", {}) or {}, used_fleet=f"{type(exc).__name__}: {exc}")
                self.feature_status("used_fleet", self.t("uf_fail", e=exc))
                return
            out, report = res
            self.feature_status("used_fleet", self.t("uf_done", n=report["counts"]["offers"], m=report["counts"]["models"], p=out))
            self._log(f"Used fleet generated: {out}; {report['counts']}")

        def done_remove(_res, exc):
            self._uf_busy = False
            self.feature_status("used_fleet", self.t("uf_fail", e=exc) if exc else self.t("uf_removed"))
        if action == "uf_remove":
            self._run(um.remove, done_remove)
            return
        try:
            values = um.settings(self.settings.get("used_fleet_cfg"))
        except ValueError:
            values = dict(um.DEFAULTS)
        if action == "uf_shuffle":
            values["seed"] = secrets.randbits(32)
            self.settings.set("used_fleet_cfg", values)
        self.feature_status("used_fleet", self.t("uf_working"))
        self._run(lambda: um.generate(values), done_build)

    def _loyalty_tick(self, d):
        """0.48: remember where the truck is (the chain of the station it stands at) and give points for a refuel."""
        pos = d.get("truck.world.placement") or [None, None, None]
        still = abs(d.get("truck.speed") or 0) < 3
        from .loyalty import STOP_M
        self._loy_pump = self.loyalty.chain_at(pos[0], pos[2]) if still else None           # refuel: at the pumps
        self._loy_chain = self.loyalty.chain_at(pos[0], pos[2], STOP_M) if still else None  # store / shower / lot
        self._loy_time = d.get("game.time")
        gt = self._loy_time
        if isinstance(gt, (int, float)):
            self._ats_seen = True                          # 0.52: a session ran - the next start picks a new market day
            if abs(gt - (self.settings.get("last_game_time") or 0)) >= 60:
                self.settings.set("last_game_time", gt)
        session = probe_dashboard.session
        if session is None:
            return
        with session._lock:  # noqa: SLF001
            n = session.counts.get("derived_refuel", 0)
            info = dict(session.last_events.get("derived_refuel") or {})
        if session is not getattr(self, "_loy_session", None):
            self._loy_session, self._loy_refuels = session, n
            return
        if n <= self._loy_refuels:
            return
        self._loy_refuels = n
        # 2026-11-09: a refuel on foot is charged by us, the game's bank is not moved
        if not (hasattr(self, "foot_refuel_is_ours") and self.foot_refuel_is_ours()):
            self._bank_from_refuel(float(info.get("refuel.liters") or 0))
        chain = self._loy_pump or self._loy_chain
        ev = self.loyalty.on_refuel(float(info.get("refuel.liters") or 0), chain, self._loy_time)
        # 0.65.4: a small refuel at Aron showed nothing - say what the app saw (station found? card held?)
        self._log(f"Refuel: {float(info.get('refuel.liters') or 0) / 3.785:.1f} gal at {chain or 'an unknown station'}"
                  + (f", card: +{ev['points']} pt" if ev else ", no card here" if chain else ", no chain matched"))
        if ev:
            self.loyalty.save(self.loyalty_path)
            if hasattr(self, "foot_defer_card") and self.foot_defer_card(chain, ev, float(info.get("refuel.liters") or 0) / 3.785):
                return
            if self.pump_show(chain, ev, float(info.get("refuel.liters") or 0) / 3.785):
                return                                     # 0.73.62: the card terminal says it all
            extra = self.t("loy_shower_new", n=ev["showers"]) if ev["showers"] else ""
            if ev.get("tier_up"):
                extra += " " + self.t("loy_tier_up", t=self.t("loy_tier_" + ev["tier_up"]))
            self._toast(self.t("loy_earned", c=chain, p=ev["points"], t=ev["total"]) + extra, "money", "money",
                        self.t("loy_title", c=chain), "good")
        elif chain and chain not in self.loyalty.cards and chain not in getattr(self, "_loy_offered", set())                 and __import__("companion.loyalty", fromlist=["program"]).program(chain).trucks_welcome:
            self._loy_offered = getattr(self, "_loy_offered", set()) | {chain}
            if not self.pump_show(chain, None):            # 0.73.62: the terminal offers the card itself
                self._toast(self.t("loy_offer", c=chain), "money", "money", self.t("loy_title", c=chain), "info")

    def _state_fuel_price(self):
        """$ a litre in this state from our economy mod, or None (2026-11-09: refuel on foot uses it too)."""
        state = getattr(self.where, "state", None)
        if not state:
            return None
        import zipfile
        from . import economy_mod as em
        try:
            with zipfile.ZipFile(_mb_part(em.MODS, em.OUT_NAME)) as z:
                text = z.read(f"def/country/{state}.sui").decode("utf-8", "replace")
            v = em.get_key(text, "fuel_price")
            return float(v) if v else None
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            return None

    def _bank_from_refuel(self, liters):
        """0.55.6 (probe 0.5.15): the game does not say what a refuel cost, so the bank was never linked at the pump
        and the app's charges waited in pending. Expected cost = liters x the state's diesel price (from our economy
        mod when it is installed, else a wide range); the probe finds the money that dropped by that much."""
        if liters < 5:
            return
        price = self._state_fuel_price()
        if price:
            cost = liters * price
            lo, hi = -int(cost * 1.08 + 3), -int(cost * 0.92 - 3)
        else:
            lo, hi = -int(liters * 3.0 + 3), -int(liters * 0.8)
        probe_dashboard.send_command(f"BANKRANGE {lo} {min(hi, -1)} 300")
        self._log(f"Bank: refuel {liters:.0f} l, expecting ${-hi:,}-${-lo:,} ({'state price' if price else 'wide range'})")

    def _loyalty_cover(self):
        """0.48: new pending charges for a shower or store food at a chain where you hold a card: the card pays."""
        session = probe_dashboard.session
        chain = getattr(self, "_loy_chain", None)
        if session is None or not chain or chain not in self.loyalty.cards or not self.loyalty.config.enabled:
            return
        seen = self.__dict__.setdefault("_loy_seen", set())
        changed = False
        for tx_id, tx in session.store.pending():
            if tx_id in seen:
                continue
            seen.add(tx_id)
            cents = self.loyalty.cover(tx.get("category", ""), int(tx.get("amount_cents") or 0), chain,
                                       getattr(self, "_loy_time", None))
            if cents and session.store.cover_loyalty(tx_id, cents, f"{chain} card"):
                changed = True
                what = tx.get("reason", "").split(" (")[0]
                self._toast(self.t("loy_paid", c=chain, w=what, a=dollars(cents)), "money", "money",
                            self.t("loy_title", c=chain), "good")
                self._log(f"Loyalty: {chain} card paid {dollars(cents)} of {what}")
        if changed:
            self.loyalty.save(self.loyalty_path)

    def _credit_tick(self, status, money):
        """Send queued CREDITs once the bank is linked; one at a time, each id once. 0.73.22: any income with its
        own label (the receiver's bonus, detention pay...) - the maintainer, 2026-10-21: money in and out is fine when it is
        switchable, editable and real."""
        if not getattr(self, "_ow_credits", None):      # the queue is Law & Road's (_ow_init): none without it
            return
        with probe_dashboard.lock:
            results = probe_dashboard.state.pop("credit_results", [])
        for r in results:
            item = next((c for c in self._ow_credits if c["id"] == r.get("id")), None)
            if item is None:
                continue
            if r.get("ok"):
                self._ow_credits.remove(item)
                label = item.get("label") or "Receiver's bonus"
                if item.get("label"):
                    # 0.79.2: the label is the title already ("Detention: Detention: +$90" in the day log)
                    self._toast(item.get("why") or f"+${item['dollars']:,}", "money", "money", label, "good")
                else:
                    self._toast(self.t("ow_bonus", a=f"${item['dollars']:,}"), "money", "money", self.t("ow_title"), "good")
                self._log(f"{label} paid: ${item['dollars']:,} ({r.get('before')} -> {r.get('after')})")
                self._ledger_bonus(str(item["id"]), int(item["dollars"]) * 100, label)
            elif r.get("reason") in ("bad_amount", "write_failed", "verify_failed", "read_failed") or item["tries"] > 20:
                self._ow_credits.remove(item)
                self._log(f"{item.get('label') or 'Receiver' + chr(39) + 's bonus'} NOT paid ({r.get('reason')}): ${item['dollars']:,}")
            item["sent"] = False
        item = self._ow_credits[0] if self._ow_credits else None
        if item and not item.get("sent") and status == "confirmed" and isinstance(money, int):
            if probe_dashboard.send_command(f"CREDIT {item['id']} {item['dollars']} {money}"):
                item["sent"], item["tries"] = True, item["tries"] + 1

    def _fuel_week_check(self):
        """At start: rebuild the economy mod (only if it exists and the game lets go of it) when a new EIA diesel week
        arrived, or - switch econ_auto_rebuild - when the game version or the installed DLC / map mods changed."""
        from .edition import edition
        if edition() == "base":                          # 0.74.26: Base builds / touches none of our mods
            return
        from . import economy_mod as em
        from . import fuel_prices as fp
        if not (_mb_part(em.MODS, em.OUT_NAME)).is_file():
            return
        self._econ_unlock_once()
        bank = self.bank_for_build()                     # 0.69: the bank's trust from the Ledger (credit.py)

        def work():
            from . import updater
            if updater.ats_running():
                return "running"                     # 0.55.3: the app starts WITH the game - try again once it is closed
            prices = fp.get()
            week = (prices or {}).get("week")
            new_week = bool(week) and week != self.settings.get("econ_fuel_week")
            sig = em.game_signature()
            new_game = bool(self.settings.get("econ_auto_rebuild")) and sig != self.settings.get("econ_game_sig")
            new_gen = self.settings.get("econ_generator") != em.GENERATOR     # 0.51: e.g. the new "unlock" module
            new_game = new_game or new_gen
            new_trust = "_tier" in bank and bank["_tier"] != self.settings.get("bank_trust_built")   # 0.69
            if not (new_week or new_game or new_trust):
                return None
            mods = em.selected_modules(self.settings.get("econ_modules"), self.settings.get("sleep_menu"))   # F05
            res = em.build_all(self.settings.get("econ_preset") or "real", mods,
                               market=self.settings.get("market_cfg"), bank=bank)
            return week, res[0][1].get("signature", sig), new_week, new_game

        def done(res, exc):
            if res == "running" or (exc and "WinError 5" in str(exc)):
                if not getattr(self, "_econ_wait_logged", False):
                    self._log("Economy mod: ATS is running - the update (and the market day) waits until you close it")
                    self._econ_wait_logged = True
                self.root.after(300000, self._fuel_week_check)      # look again in 5 min
                return
            self._econ_wait_logged = False
            if exc:
                self._log(f"Economy mod not rebuilt ({exc}) - next try at the next start.")
            elif res:
                week, sig, new_week, new_game = res
                if week:
                    self.settings.set("econ_fuel_week", week)
                self.settings.set("econ_game_sig", sig)
                self.settings.set("econ_generator", em.GENERATOR)
                if "_tier" in bank:
                    self.settings.set("bank_trust_built", bank["_tier"])
                why = " + ".join(w for w, on in ((f"EIA week {week}", new_week), ("game / DLC / map mods changed", new_game)) if on)
                self._log(f"Economy mod rebuilt ({why})")
            if not exc:
                self._market_day()
        self._run(work, done)

    def _market_day(self, again=False):
        """0.52: pick the load market for the next ATS session (weekday + a roll: dead / slow / normal / good) and write it
        into the economy mod. Only with ATS closed; after every session the next start gets a new day."""
        from . import economy_mod as em
        from . import updater
        if getattr(self, "_mday_job", None):
            try:
                self.root.after_cancel(self._mday_job)
            except tk.TclError:
                pass
        self._mday_job = self.root.after(300000, lambda: self._market_day(again=True))   # look again in 5 min
        if again and not getattr(self, "_ats_seen", False):
            return                                   # no session since the last pick: keep it
        on = bool(self.settings.get("market_day"))
        if not on and not self.settings.get("market_day_now"):
            return
        if updater.ats_running():
            return

        def work():
            import random
            preset = self.settings.get("econ_preset") or "real"
            mc = self.settings.get("market_cfg")
            if not on:
                return ("off", 1.0, "") if em.set_market(_mb_part(em.MODS, em.OUT_NAME), preset, 1.0, mc) else None
            mood, factor, day = em.market_day(self.settings.get("last_game_time"), random.random(), mc)
            return (mood, factor, day) if em.set_market(_mb_part(em.MODS, em.OUT_NAME), preset, factor, mc) else None

        def done(res, exc):
            if exc or not res:
                return
            self._ats_seen = False
            mood, factor, day = res
            self.settings.set("market_day_now", "" if mood == "off" else f"{day} {mood}")
            self._log("Load market: back to the fixed amount" if mood == "off" else
                      f"Load market for the next session: {day}, {mood} day (x{factor:.2f} loads)")
            lbl = getattr(self, "mday_msg", None)
            if lbl is not None:
                try:
                    lbl.configure(text=self._mday_text())
                except tk.TclError:
                    pass
        self._run(work, done)

    def _mday_text(self):
        now = self.settings.get("market_day_now") or ""
        if not now:
            return ""
        day, mood = now.split(" ", 1)
        return self.t("mday_now", d=day, m=self.t("mday_" + mood))

    def _apply_economy(self):
        """Put the active percentage into the session context (economy.percent) for every rule."""
        from .economy import resolve

        def work():
            return resolve(self.settings.get("economy_mode"), self.settings.get("economy_percent") or {}, self.api.ats_dir)

        def done(r, exc):
            if exc:
                self.feature_status("economy", str(exc)); return
            profile, pct, found = r
            on = bool(self.settings.get("economy_on"))
            self._economy_percent = pct if on else 100
            session = probe_dashboard.session
            if session is not None:
                with session._lock:  # noqa: SLF001
                    session.state["economy.percent"] = self._economy_percent
            text = self.t("eco_active", p=self.t("eco_" + profile), pct=self._economy_percent, m="")
            if found:                                    # 0.74.16: GDC is out - tell the player to switch it off
                text += "\n" + self.t("eco_gdc_off", m=found)
                if not getattr(self, "_gdc_warned", False):
                    self._gdc_warned = True
                    self._toast(self.t("eco_gdc_off", m=found), "money", "warn", "GDC", "warn")
            self.feature_status("economy", text if on else "")
            line = f"Economy: {profile} {self._economy_percent}%" + (f" ({found})" if found else "")
            if line != getattr(self, "_eco_logged", None):      # log only when it changes
                self._eco_logged = line
                self._log(line)
        self._run(work, done)

    def _econ_unlock_once(self):
        """0.51: the player asked for "unlock" - switch it on once in a saved module list (later choices are kept)."""
        s = self.settings
        if s.get("econ_modules") and not s.get("econ_unlock_added") and "unlock" not in s.get("econ_modules"):
            s.set("econ_modules", list(s.get("econ_modules")) + ["unlock"])
        s.set("econ_unlock_added", True)
        if s.get("econ_modules") and not s.get("econ_weigh_added") and "weigh" not in s.get("econ_modules"):
            s.set("econ_modules", list(s.get("econ_modules")) + ["weigh"])     # 0.55.13, the same way
        s.set("econ_weigh_added", True)
        if s.get("econ_modules") and not s.get("econ_wear_added") and "wear" not in s.get("econ_modules"):
            s.set("econ_modules", list(s.get("econ_modules")) + ["wear"])      # 0.64.5 (the player asked for it)
        s.set("econ_wear_added", True)
        mc = s.get("market_cfg")
        if not s.get("econ_weigh_v2") and isinstance(mc, dict) and mc.get("weigh") == 80:
            s.set("market_cfg", {**mc, "weigh": 10})      # 0.55.13: the old default (80) -> Real 10
            s.set("econ_generator", None)
        s.set("econ_weigh_v2", True)
        bc = s.get("bank_cfg")
        if not s.get("bank_terms_v2") and isinstance(bc, dict) and                 tuple(int(bc.get(f"weeks{k}") or 0) for k in range(1, 5)) == em_old_weeks():
            s.set("bank_cfg", {**bc, **{f"weeks{k}": w for k, w in zip(range(1, 5), (26, 52, 156, 260))}})
        s.set("bank_terms_v2", True)                 # 0.74.13: the old 8-26-week defaults -> real terms

    def _charge_tick(self, results, status, cands):
        session = probe_dashboard.session
        if self.charger is None and session is not None and session.store is not None:
            self.charger = LiveCharger(session.store, probe_dashboard.send_command, charge_later=self._charge_later)
        for r in results:
            if str(r.get("id", "")).startswith("manual-"):
                self._toast(self.t("test_ok", a=r.get("before"), b=r.get("after")) if r.get("ok")
                            else self.t("test_fail", r=r.get("reason")))
            elif self.charger:
                self.charger.on_result(r)
        money = cands[0]["money"] if status == "confirmed" and cands else None
        if money is not None:
            self._money_last = money
        self._loyalty_cover()                         # 0.48: a card pays before the bank is charged
        self._credit_tick(status, money)              # 0.49: the receiver's bonus goes INTO the bank
        if self.charger:
            self.charger.tick(bool(self.settings.get("live_charging")), status, money)
            if self.charger.last_message:
                msg = self.charger.last_message
                if "bank not linked" in msg:
                    # 0.74.19 (the maintainer: drop it): with no bank link nothing can be charged - the log keeps it, the
                    # phone stays quiet (a "Paid" banner that says "Missed" helped nobody)
                    self._log(msg)
                else:
                    self._toast(msg, "money", "money", self.t("ph_paid"), "money")
                self.charger.last_message = ""

    def test_charge(self):
        with probe_dashboard.lock:
            d = probe_dashboard.state.get("data") or {}
        cands = d.get("bank.candidates") or []
        if d.get("bank.status") != "confirmed" or not cands:
            self._toast(self.t("not_linked")); return
        import time as _t
        if not probe_dashboard.send_command(f"CHARGE manual-{int(_t.time())} 1 {cands[0]['money']}"):
            self._toast(self.t("no_probe"))

    def load_pending(self):
        self._run(lambda: self.api.dispatch("GET", "/api/pending", {}, b""), self._show_pending)

    def _show_pending(self, result, exc):
        if exc or result[0] != 200:
            return
        self._pending_last = result[1]                      # 2026-11-10: the old Tk window's table went with v5

    def _charge_later(self, rule_id: str) -> bool:
        for rule in (self.rules or {}).get("rules", []):
            if rule.get("id") == rule_id:
                return bool(rule.get("charge_later", False))
        return False

    def _pending_tick(self):
        self._ptick = getattr(self, "_ptick", 0) + 1
        if self._ptick % 5 == 1:
            self.load_pending()

    # rules / prices
    def load_rules(self):
        self._run(lambda: self.api.dispatch("GET", "/api/rules", {}, b""), self._show_rules)

    def _show_rules(self, result, exc):
        from .host import CARD, GOLD  # noqa: PLC0415
        form_open = getattr(self, "form", None) is not None and self.form.winfo_exists()
        if exc or result[0] != 200:
            if form_open:
                self._rules_say(f"{exc or result[1].get('error')}")
            return
        self.rules = result[1]
        self._rules_mtime = self._rules_file_mtime()
        if not form_open:                                   # 0.69: the prices card is built when Money is opened
            self._show_current_truck()
            return
        _, _, cabs, _ = labels(self.lang)
        for w in self.form.winfo_children():
            w.destroy()
        self.form_vars = []
        fields = [f for f in fields_for(self.rules, None, None) if f.kind not in ("cab", "cabkey")]
        for i, rule in enumerate(self.rules.get("rules", [])):
            block = tk.Frame(self.form, bg=CARD)
            block.pack(fill="x", pady=(12, 0))
            tk.Frame(block, bg=GOLD, width=4).pack(side="left", fill="y")
            body = ttk.Frame(block, style="Card.TFrame", padding=(12, 0))
            body.pack(side="left", fill="x", expand=True)
            charges = [c for b in ("then", "else") for c in (rule.get(b) if isinstance(rule.get(b), list) else [rule.get(b)]) if c]
            name = (charges[0].get("charge") or {}).get("label") if charges else None
            title = trigger_name(rule, self.lang).upper() + (f"  ·  {name}" if name else "")
            ttk.Label(body, text=title, style="Accent.TLabel").pack(anchor="w")
            ttk.Label(body, text=self.t("condition", c=describe(rule.get("if"), self.lang)), style="CardMuted.TLabel").pack(anchor="w")
            line = ttk.Frame(body, style="Card.TFrame")
            line.pack(anchor="w")
            current = None
            for f in (x for x in fields if x.rule == i):
                if f.kind in ("enabled", "later"):
                    var = tk.BooleanVar(value=f.value)
                    ttk.Checkbutton(line, text=self.t(f.kind), variable=var, style="Card.TCheckbutton").pack(side="left", padx=(0, 14))
                elif f.kind == "threshold":
                    leaf, op = numeric_leaves(rule.get("if"))[f.index]
                    var = self._entry(line, describe({"var": leaf["var"], op: 0}, self.lang).rsplit(" ", 1)[0], f.value, 8)
                else:
                    if (f.branch, f.index) != current:
                        current = (f.branch, f.index)
                        title = {"then": self.t("if_yes") if rule.get("else") else self.t("cost"), "else": self.t("else")}[f.branch]
                        line = ttk.Frame(body, style="Card.TFrame")
                        line.pack(anchor="w", pady=(4, 0))
                        ttk.Label(line, text=title, style="Card.TLabel", width=10).pack(side="left")
                    label = {"label": self.t("name"), "amount": self.t("amount_usd"), "min": self.t("min_usd"),
                             "max": self.t("max_usd"), "chance": self.t("chance")}.get(f.key, f.label)
                    if f.key in ("amount", "min", "max") and "/ buc." in f.label:
                        label += " " + self.t("per_unit")
                    var = self._entry(line, label, f.value, 24 if f.key == "label" else 8)
                self.form_vars.append((f, var))
        self._show_current_truck()

    def _entry(self, parent, label, value, width):
        box = ttk.Frame(parent, style="Card.TFrame")
        box.pack(side="left", padx=(0, 12))
        ttk.Label(box, text=label, style="CardMuted.TLabel").pack(anchor="w")
        var = tk.StringVar(value=str(value))
        ttk.Entry(box, textvariable=var, width=width, font=self.font).pack(anchor="w")
        return var

    def _show_current_truck(self):
        if not getattr(self, "cur_truck", None) or not self.cur_truck.winfo_exists():
            return                                          # 0.69: Settings > Money not opened yet
        for w in self.cur_truck.winfo_children():
            w.destroy()
        key = self.cab.get("key")
        _, _, cabs, _ = labels(self.lang)
        if not key or self.rules is None:
            ttk.Label(self.cur_truck, text=self.t("waiting_save"), style="CardMuted.TLabel").pack(anchor="w")
            return
        chosen = ((self.rules.get("cabs") or {}).get("by_cabin_key") or {}).get(key) or self.cab.get("cab") or "unknown"
        ttk.Label(self.cur_truck, text=self.t("cab_type", key=key), style="Card.TLabel").pack(side="left")
        self.cab_var = tk.StringVar(value=cabs.get(chosen, cabs["unknown"]))
        box = ttk.Combobox(self.cur_truck, textvariable=self.cab_var, values=list(cabs.values()), state="readonly",
                           width=24, font=self.font)
        box.pack(side="left", padx=12)
        box.bind("<<ComboboxSelected>>", lambda e: self._save_cab_choice(key))

    def _save_cab_choice(self, key):
        _, _, cabs, _ = labels(self.lang)
        by_name = {v: k for k, v in cabs.items()}
        field = next(f for f in fields_for(self.rules, None, key) if f.kind == "cabkey" and f.key == key)
        self._save_rules_dict(apply_values(self.rules, [(field, by_name.get(self.cab_var.get(), "unknown"))]))

    def save_rules(self):
        if self.rules is None:
            return
        try:
            edited = apply_values(self.rules, [(f, var.get()) for f, var in self.form_vars])
        except FormError as exc:
            self._rules_say(str(exc))
            return
        self._save_rules_dict(edited)

    def _rules_say(self, text):
        self.feature_status("prices", text)

    def restore_rules(self):
        from .ade import example_rules_path
        default = json.loads(Path(example_rules_path()).read_text(encoding="utf-8"))
        default["cabs"] = (self.rules or {}).get("cabs", default.get("cabs", {}))
        self._save_rules_dict(default, self.t("restored"))

    def _rules_file_mtime(self):
        try:
            return Path(self.paths.get("rules") or self.api.rules_path).stat().st_mtime
        except OSError:
            return None

    def _save_rules_dict(self, rules, ok_text=None):
        # never write an old copy over a rules file that changed meanwhile (other window, update, by hand)
        if getattr(self, "_rules_mtime", None) is not None and self._rules_file_mtime() != self._rules_mtime:
            self.load_rules()
            self.root.after(300, lambda: self._rules_say(self.t("rules_changed")))
            return
        body = json.dumps({"rules": rules}).encode()

        def done(result, exc):
            if exc or result[0] != 200:
                self._rules_say(f"{exc or result[1].get('error')}")
                return
            self.load_rules()
            self.root.after(300, lambda: self._rules_say(ok_text or self.t("saved")))
        self._run(lambda: self.api.save_rules_direct(body), done)

    def _paint_check(self, d):
        """0.42: probe 0.5.12 read-only paint finder. Logs what it found and whether the save agrees;
        only a confirmed paint job may ever be used by the (separately approved) one-shot write test."""
        from .paint_check import FIELDS, matches
        st = d.get("paint.status")
        if not st or st == "idle":
            return
        live = {k: d.get("paint." + k) for k in FIELDS}
        saved = self.cab.get("paint")
        confirmed = st == "found" and matches(live, saved)
        key = (st, confirmed, bool(saved))
        if key != getattr(self, "_paint_seen", None):
            self._paint_seen = key
            self._log(f"Paint finder: {st} ({d.get('paint.detail') or ''}); live base {live.get('base_color')}, "
                      f"save base {(saved or {}).get('base_color')}; "
                      + ("CONFIRMED by the save" if confirmed else "not confirmed" if saved else "no save colors yet"))
        self.paint_confirmed = confirmed

    def _loyalty_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .loyalty import Loyalty, LoyaltyConfig                   # 0.48: fuel loyalty cards
        self.loyalty_path = self.data_dir / "loyalty.json"
        self.loyalty = Loyalty.load(res.find("data", "gas_stations.json"), self.loyalty_path,
                                    LoyaltyConfig.from_dict(self.settings.get("loyalty_cfg")))

# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings stores (loyalty, credit, the bank, the market, used trucks,
# the economy percentages, the economy mod's modules)
def _loy_fresh():
    from .loyalty import LoyaltyConfig
    return LoyaltyConfig()


def _credit(a):
    from . import credit
    return credit.rules(a.settings.get("credit_cfg")), dict(credit.RULES), "credit_cfg"


def _bank(a):
    from . import economy_mod as em
    return em.bank_cfg(a.settings.get("bank_cfg")), dict(em.BANK_CFG), "bank_cfg"


def _market(a):
    from . import economy_mod as em
    return em.market_cfg(a.settings.get("market_cfg")), dict(em.MARKET_CFG), "market_cfg"


def _used_fleet(a):
    from . import used_truck_mod as um
    try:
        cur = um.settings(a.settings.get("used_fleet_cfg"))
    except ValueError:
        cur = dict(um.DEFAULTS)
    return cur, dict(um.DEFAULTS), "used_fleet_cfg"


def _eco(a):
    base = {"vanilla": 100, "gdc": 100, "custom": 100}
    return {**base, **(a.settings.get("economy_percent") or {})}, base, "economy_percent"


def _econ_default_list():
    from . import economy_mod as em
    return [m for m in em.MODULES if m not in em.DEFAULT_OFF]


def _econ_default_item(item):
    from . import economy_mod as em
    return item not in em.DEFAULT_OFF               # 0.74.23.41 F05: the opt-in modules default to off


def _econ_order(lst):
    from . import economy_mod as em
    return [m for m in em.MODULES if m in lst]


settings_store.obj_store("loy", lambda a: a.loyalty.config, _loy_fresh,
                         lambda a, obj: a.settings.set("loyalty_cfg", asdict(obj)))
settings_store.dict_store("credit", _credit)
settings_store.dict_store("bank", _bank)
settings_store.dict_store("mc", _market)
settings_store.dict_store("uf", _used_fleet)
settings_store.dict_store("eco", _eco)
settings_store.list_store("econ_modules", _econ_default_list, _econ_default_item, _econ_order)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N
    from . import economy_mod as em
    return [
        (31, # 0.73.48: the inventory in the game (inventory_ui.py + probe inventory.hpp)
        # 0.74.14: the monthly insurance premium (insurance.py,  section 5)
        Feature("ins_premium", "money", "ins_title", "ins_hint", on="s.ins_on",
                fields=(B("s.ins_occ", "ins_c_occ"), N("s.ins_value", "ins_n_value", 0, 1000000, 1000, "$"),
                        N("s.ins_trailer_value", "ins_n_trailer", 0, 500000, 1000, "$")),
                actions=(("ins_quote", "ins_quote_btn"),), status=True,
                tags=("insurance", "premium", "liability", "cargo", "physical damage", "deductible"))),
        (55, Feature("live_charge", "money", "live_charge_card", on="s.live_charging", actions=(("test_charge", "test1"),),
                tags=("charge", "bank"))),
        (56, Feature("economy", "money", "economy_card", "economy_hint", on="s.economy_on",
                fields=(C("s.economy_mode", "economy_mode", ("auto", "vanilla", "custom"), "eco_"),)
                + tuple(N("eco." + m, "eco_" + m, 0, 1000, unit="%") for m in ("vanilla", "gdc", "custom")),
                apply="economy", status=True, debug=True)),  # 0.73.82: advanced (only needed with an economy mod like GDC); hidden by default
        (58, Feature("truck", "money", "current_truck", panel="truck")),
        (59, Feature("prices", "money", "prices", "prices_hint", panel="prices", status=True)),
        (60, Feature("loyalty", "money", "loy_card_title", "loy_hint", on="loy.enabled", panel="loyalty")),
        (61, # 2026-11-09: refuel on foot; 0.73.62: the card terminal after a refuel (probe 0.8.31)
        Feature("foot_fuel", "money", "foot_card", "foot_hint", on="s.foot_on",
                fields=(B("s.foot_marker", "foot_c_marker"), N("s.foot_hose", "foot_n_hose", 3, 15, 1, "m"), N("s.foot_rate", "foot_n_rate", 2, 30, 1, "L/s"),
                        B("s.foot_fine", "foot_c_fine"), N("s.foot_fine_usd", "foot_n_fine", 1, 2000, 10, "$"), N("s.foot_fine_odds", "foot_n_odds", 10, 1000, 10)),
                tags=("fuel", "nozzle", "pump", "refuel", "on foot", "filler", "marker"))),
        (62, Feature("pump", "money", "pump_title", "pump_hint", on="s.pump_on",
                fields=(N("s.pump_secs", "pump_n_secs", 6, 60, 1, "s"), B("s.pump_sounds", "pump_c_sounds"),
                        B("s.pump_perks", "pump_c_perks")),
                actions=(("pump_test", "pump_test"), ("pump_test_join", "pump_test_join")), status=True,
                tags=("fuel", "card", "rewards", "points", "terminal", "pump", "loyalty"))),
        (102, Feature("econ_mod", "mods", "econ_mod_card", "econ_hint",
                fields=(C("s.econ_preset", "econ_mod_card", ("real", "relaxed"), "econ_"),)
                + tuple(B("in.econ_modules." + m, "econ_m_" + m) for m in em.MODULES)
                + (B("s.econ_auto_rebuild", "econ_auto"),),
                actions=(("econ_build", "econ_generate"),), mod=True, status=True)),
        (104, Feature("market_day", "mods", "mday_title", on="s.market_day", apply="market_day", status=True)),
        (105, Feature("market", "mods", "mc_title", "mc_hint",
                fields=tuple(N("mc." + k, "mc_" + k, lo, hi, st) for k, lo, hi, st in
                             (("fill_real", 0.5, 50, 0.5), ("fill_relaxed", 0.5, 50, 0.5), ("life_min_h", 1, 24, 1),
                              ("life_max_h", 1, 48, 1), ("dead", 0, 100, 5), ("dead_x", 0, 100, 5), ("slow", 0, 100, 5),
                              ("slow_x", 0, 100, 5), ("good", 0, 100, 5), ("good_x", 100, 400, 10), ("fri", 0, 150, 5),
                              ("sat", 0, 150, 5), ("sun", 0, 150, 5), ("weigh", 0, 100, 5), ("wear", 25, 300, 25))),
                apply="market", mod=True)),
        (106, Feature("bank", "mods", "bank_title", "bank_hint", on="s.bank_trust", status=True,
                fields=tuple(f for k in range(1, 5) for f in (N(f"credit.jobs{k}", f"credit_jobs{k}", 0, 2000),
                                                               N(f"credit.profit{k}", f"credit_profit{k}", 0, 5000000, 500, "$"),
                                                               N(f"credit.days{k}", f"credit_days{k}", 7, 120, unit="d"),
                                                               N(f"credit.fines{k}", f"credit_fines{k}", 0, 10)))
                + (N("bank.first_loan_jobs", "bank_first", 0, 200), N("bank.compressed", "bank_compressed", 0, 1))
                + tuple(f for k in range(1, 5) for f in (N(f"bank.lvl{k}", f"bank_lvl{k}", 0, 100),
                                                          N(f"bank.limit{k}", f"bank_limit{k}", 1000, 2000000, 1000, "$")))
                + tuple(f for k in range(1, 5) for f in (N(f"bank.loan{k}", f"bank_loan{k}", 1000, 1000000, 1000, "$"),
                                                          N(f"bank.weeks{k}", f"bank_weeks{k}", 1, 260, unit="wk"))),
                apply="market", mod=True, tags=("loan", "credit", "trust"))),
        (108, Feature("used_fleet", "mods", "uf_card", "uf_hint",
                fields=(B("uf.colors", "uf_colors"), B("uf.accessories", "uf_accessories"), B("uf.cabin_items", "uf_cabin_items"),
                        B("uf.skins", "uf_skins"), N("uf.per_model", "uf_per_model", 4, 48), N("uf.pristine_pct", "uf_pristine_pct", 0, 100),
                        N("uf.offers_min", "uf_offers_min", 1, 100), N("uf.offers_max", "uf_offers_max", 1, 100)),
                actions=(("uf_build", "uf_generate"), ("uf_shuffle", "uf_shuffle"), ("uf_remove", "uf_remove")),
                mod=True, status=True)),
    ]


# 0.74.26 (docs/MODULAR_BASE.md): the snapshot's "money" section (moved from ui_state)
def money_block(d: dict, app) -> dict:
    status, cands = d.get("bank.status"), d.get("bank.candidates") or []
    linked = status == "confirmed" and bool(cands)
    bank = cands[0]["money"] if linked else getattr(app, "_money_last", None)
    p = getattr(app, "_pending_last", None) or {}
    out = {"linked": linked, "bank": bank if isinstance(bank, int) else None,
           "pending_cents": p.get("total_cents", 0), "pending_count": p.get("count", 0),
           "live": bool(app.settings.get("live_charging")),
           "entries": [], "today": None, "d30": None}
    lg = getattr(app, "ledger", None)
    if lg is not None:
        from datetime import timedelta

        from .ledger import Ledger
        today = app._game_date() if hasattr(app, "_game_date") else None
        if today is not None:
            tot = Ledger.totals(lg.between(today, today))
            out["today"] = {"spent": tot["spent"], "earned": tot["earned"]}
            tot30 = Ledger.totals(lg.between(today - timedelta(days=30), today))
            out["d30"] = {"spent": tot30["spent"], "earned": tot30["earned"],
                          "by_cat": {k: v for k, v in tot30["by_cat"].items()}}
        rows = sorted(lg.entries, key=lambda e: (e.day or "", e.game_time or 0), reverse=True)[:14]
        out["entries"] = [{"day": e.day, "cat": e.cat, "cents": e.cents, "income": e.income, "note": e.note,
                           "where": ", ".join(x for x in (e.city, (e.state or "").replace("_", " ").title()) if x)}
                          for e in rows]
    return out


ui_state.state_block("money", lambda app, d, gt: money_block(d, app))


def em_old_weeks():
    from .economy_mod import OLD_WEEKS
    return OLD_WEEKS
