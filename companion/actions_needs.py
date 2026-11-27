"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Driver's needs & Cab life (paid addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import probe_dashboard
from .ui_util import atomic_write_json
from tkinter import ttk
import json
import random
import tkinter as tk

from . import ui_model as um
from . import ui_state

from . import settings_store

from pathlib import Path

import time

class NeedsActionsMixin:
    ACTION_HANDLERS = ((1029, '_act_needs_1029'), (1032, '_act_needs_1032'), (1291, '_act_needs_1291'), (1293, '_act_needs_1293'),
                       (1299, '_act_needs_scan'),)

    def _act_needs_scan(self, fid, action, arg):
        """ S11: the Supplies card's Scan - the needs' own scan (the Mods addon's handler is dev-only)."""
        if not (action == "mod_scan"):
            return False
        self.feature_status(fid, self.t("mods_scanning"))
        self._mod_scan_run(manual=True)
        return True

    APPLY = {"supplies": "_apply_supplies"}

    def _apply_supplies(self, f, key, v):
        self.cab["seen"] = None

    def _act_needs_1029(self, fid, action, arg):
        if not (action == "test_needs"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        stamp = lambda: self.t("test_on", t=time.strftime("%H:%M", time.localtime(time.time() + 300)))  # noqa: E731
        self._start_test("needs", 300)
        status(stamp())
        return True

    def _act_needs_1032(self, fid, action, arg):
        if not (action == "cond_test"):
            return False
        self.test_condition()
        return True

    def _act_needs_1291(self, fid, action, arg):
        if not (action == "test_react"):
            return False
        self.test_reactions()
        return True

    def _act_needs_1293(self, fid, action, arg):
        if not (action == "test_think"):
            return False
        import random
        self.announcer.play([f"think_{random.choice(['night', 'road', 'family', 'truck', 'food'])}"], force=True)
        return True

    def _needs_by_choice(self):
        """0.74.23.30 (the maintainer: "you eat, shower, sleep only when YOU want; no money penalty"): once."""
        if self.settings.get("needs_choice_v1"):
            return
        from . import needs_by_choice as nb
        off = []
        try:
            off = nb.rules_off(Path(self.paths.get("rules") or self.api.rules_path))
            if off and hasattr(self, "load_rules"):
                self.load_rules()
        except Exception as e:  # noqa: BLE001
            self._log(f"Needs by choice: rules not changed ({type(e).__name__}: {e})")
        n = nb.needs_off(self.needs.config) if hasattr(self, "needs") else []
        if n:
            self.needs.save(self.needs_path)
        for k in nb.SETTINGS_OFF:
            self.settings.set(k, False)
        if self.settings.get("keys_only_v1") and self.settings.get("phone_key_toggle") != "tab":
            self.settings.set("phone_key_toggle", "tab")           # 0.74.23.30: the phone's Tab is back
        self.settings.set("needs_choice_v1", True)
        self._log("Needs by choice: automatic rules off (" + ", ".join(off) + "); habits / penalties off (" + ", ".join(n) + ")")

    def _update_needs(self, d, st):
        on = bool(self.needs.config.enabled)
        session = probe_dashboard.session
        if not on:
            if session is not None:
                with session._lock:  # noqa: SLF001
                    for k in [k for k in session.state if k.startswith("need.")]:
                        del session.state[k]
            return
        purchases = {}
        if session is not None:
            with session._lock:  # noqa: SLF001
                purchases = {k[5:]: v for k, v in session.state.items() if k.startswith("last.")}
        day_reset = self.tacho.day_reset_at != self._day_reset_seen and self._day_reset_seen is not None
        self._day_reset_seen = self.tacho.day_reset_at
        self.needs.set_cabin(self.cab.get("tags") or set(), self.cab.get("cab"), self.cab.get("source"), self.cab.get("key"))
        import time as _time
        cfg = self.needs.config
        cruising = self.cruise_det.feed(_time.monotonic(), d.get("truck.speed"), d.get("truck.cruise"),
                                        d.get("truck.input.steering"), d.get("truck.input.brake"),
                                        bool(d.get("game.paused")), cfg.cruise_min_kmh, cfg.cruise_settle_seconds)
        self._cruising = cruising
        moving = isinstance(d.get("truck.speed"), (int, float)) and abs(d.get("truck.speed")) > 0.5
        if moving and cfg.cruise_enabled and _time.monotonic() - getattr(self, "_cruise_logged", 0) >= 60:
            self._cruise_logged = _time.monotonic()           # 0.55.13: once a minute, while driving
            thr = ", ".join(f"{k} {v:.0f}%" for k, v in sorted(self.needs.cruise_thr.items()))
            self._log(f"Cruise: {self.cruise_det.state}" + (f" · thresholds {thr}" if thr else ""))
        crossed = self.needs.update(d.get("game.time"), d.get("truck.speed"), bool(d.get("game.paused")),
                                    bool(st.get("resting")), day_reset, purchases, cruising=cruising)
        if self.needs.consumed:
            key = "cruise_used" if cruising else "used_stock"
            self._toast(self.t(key, t=", ".join(self.needs.consumed)), "needs", "coffee", self.t("ph_break"), "good")
        if self.needs.packed:
            self._log(self.t("bag_packed", t=", ".join(self.needs.packed)))
        for tag, got in (self.needs.refilled or {}).items():       # 0.73.50: at a stop, back within reach
            self._log(self.t("inv_refilled", w=self.t("inv_" + tag), p=got.get("from_pack", 0), m=got.get("moved", 0)))
        if self.needs.stretched:
            self._toast(self.t("cruise_stretch", v=round(self.needs.stretched)), "needs", "stretch", self.t("ph_break"), "good")
        for sound in ("act_meal", "act_food"):
            if sound in self.needs.actions:
                self._log(self.t("ate", t=self.t("food_" + sound[4:])))
        if hasattr(self, "_interop_actions"):
            self._interop_actions(self.needs.actions)     # other plugins' needs (dev / interop)
        # 0.74.25.55 (the maintainer 2026-11-01: "the driver talks during the sleep - he reacts to the needs going down"): the
        # clock jumps move the needs, but the driver is asleep - no voice / sounds until a few seconds after waking
        import time as _t
        asleep = getattr(self, "_sleeping", False) or _t.monotonic() - getattr(self, "_sleep_done_at", -1e9) < 10
        if cfg.action_sounds and self.needs.actions and not asleep:
            self.announcer.play(list(dict.fromkeys(self.needs.actions)))
        if session is not None:
            with session._lock:  # noqa: SLF001
                session.state.update(self.needs.context())
        lv = self.needs.level
        sound = {"fatigue": "need_sleepy", "thirst": "need_thirsty", "hunger": "need_hungry", "stretch": "need_stretch"}
        maxed = set(self.needs.maxed_now)
        for k in crossed:
            if k in maxed:
                continue                     # jumped straight to 100 %: only the 100 % complaint
            self._toast(self.t("need_warn", n=self.t("need_" + k), v=round(lv[k])), "needs",
                        {"fatigue": "coffee", "thirst": "water", "hunger": "food", "stretch": "stretch"}[k],
                        self.t("need_" + k), "warn")
            if self.needs.config.sounds and not asleep:   # 0.55.11: now and then the stomach first (ElevenLabs SFX)
                self.announcer.play((["act_stomach"] if k == "hunger" and random.random() < 0.5 else []) + [sound[k]])
        for k in self.needs.maxed_now + self.needs.nags:
            self._toast(self.t("need_max", n=self.t("need_" + k)), "needs",
                        {"fatigue": "coffee", "thirst": "water", "hunger": "food", "stretch": "stretch"}[k],
                        self.t("need_" + k), "bad")
            if self.needs.config.sounds and not asleep:
                self.announcer.play((["act_stomach"] if k == "hunger" and random.random() < 0.7 else []) + [sound[k] + "_max"])
        self._needs_ticks = getattr(self, "_needs_ticks", 0) + 1
        if self._needs_ticks % 60 == 0:
            self.needs.save(self.needs_path)

    def _condition_tick(self, d):
        """0.39: the night's quality -> back pain and stretch breaks the next driving day; the LIVE panel."""
        import time as _time
        c = self.condition
        reset = self.tacho.day_reset_at
        if self._cond_reset_seen is not None and reset != self._cond_reset_seen and c.config.enabled:
            # 0.74.17: where the night was (duty_ui._sleep_start, sleep_place.night_where): a motel bed, a ramp, a cab
            night = getattr(self, "_night", None) or {}
            where = night.get("where")
            pk = getattr(self, "parking", None)                #  S04: Hours & Logbook's parking
            if where is None and pk is not None and pk.illegal and pk.config.enabled:
                where = "illegal"
            if pk is not None:
                c.on_sleep(self.cab.get("cab"), where, pk.config.illegal_quality)
            else:
                c.on_sleep(self.cab.get("cab"), where)
            self._log(f"Night: {c.where}{' (illegal spot)' if where == 'illegal' else ''} -> " + (f"bad sleep -{c.penalty}%" if c.penalty else "rested"))
            self._night = None
            if pk is not None:
                pk.illegal = False
            self._save_condition()
        self._cond_reset_seen = reset
        events = c.tick(_time.monotonic(), d.get("game.time"), d.get("truck.speed"),
                        bool(d.get("truck.brake.parking")), bool(d.get("game.paused")))
        for e in events:
            if e == "missed":
                self._toast(self.t("cond_missed"), "needs", "stretch", self.t("cond_title"), "bad")   # logs it too
                continue
            if self.settings.get("cond_voice"):
                self.announcer.play([e])
            if e in ("stretch_break_due", "stretch_break_done", "wake_bad_sleep"):
                self._toast(self.t("cond_" + e, m=c.minutes_left() or 0, p=c.penalty), "needs", "stretch",
                            self.t("cond_title"), "warn" if e != "stretch_break_done" else "good")
            self._log(f"Driver: {e.replace('_', ' ')}")
        if events:
            self._save_condition()
        self._draw_condition(c.status() if c.config.enabled else None)

    def _save_condition(self):
        try:
            atomic_write_json(self.condition_path, self.condition.to_dict())
        except OSError:
            pass

    def _condition_panel(self, p, r):
        """LIVE: DRIVER CONDITION - status chip, front silhouette with marked zones, list of active issues."""
        from .host import BAD, CARD  # noqa: PLC0415
        self.cond_head = ttk.Label(p, text=self.t("cond_title"), style="CardH.TLabel")
        self.cond_head.grid(row=r, column=0, sticky="w", pady=(22, 0))
        self.cond_chip = tk.Label(p, text="", bg=BAD, fg="#ffffff", font=(self.font[0], 10, "bold"), padx=10, pady=3)
        self.cond_chip.grid(row=r + 1, column=0, sticky="w", pady=(6, 0))
        body = ttk.Frame(p, style="Card.TFrame")
        body.grid(row=r + 2, column=0, sticky="ew", pady=(6, 0))
        self.cond_canvas = tk.Canvas(body, width=150, height=200, bg=CARD, highlightthickness=0)
        self.cond_canvas.grid(row=0, column=0, sticky="n")
        self.cond_list = ttk.Frame(body, style="Card.TFrame")
        self.cond_list.grid(row=0, column=1, sticky="nw", padx=(10, 0))
        self.cond_widgets = [self.cond_head, self.cond_chip, body]
        self._cond_drawn = None
        return r + 3

    def _draw_condition(self, st):
        from .host import BAD, IDLE, INK, MUTED, PANEL, WARN  # noqa: PLC0415
        if not hasattr(self, "cond_canvas"):
            return
        key = json.dumps(st, sort_keys=True)
        if key == self._cond_drawn:
            return
        self._cond_drawn = key
        for w in self.cond_widgets:
            (w.grid() if st is not None else w.grid_remove())
        if st is None:
            return
        if st["title"]:
            self.cond_chip.configure(text=st["title"].replace("BAD SLEEP", self.t("cond_bad_sleep")), bg=BAD)
        else:
            self.cond_chip.configure(text=self.t("cond_rested"), bg=IDLE)
        cv, k = self.cond_canvas, 0.6
        cv.delete("all")
        s = lambda *v: [x * k for x in v]                     # the mockup's 240 x 330 drawing, scaled
        body = "#3d3f44"
        cv.create_oval(*s(96, 16, 144, 64), fill=body, outline="")
        for x0, y0, x1, y1 in ((110, 62, 130, 76), (84, 74, 156, 178), (60, 80, 82, 178), (158, 80, 180, 178),
                               (88, 168, 118, 308), (122, 168, 152, 308)):
            cv.create_rectangle(*s(x0, y0, x1, y1), fill=body, outline="")
        colour = {"bad": "#c0392b", "warn": "#d98a1e"}
        marks = []
        for it in st["issues"]:
            col = colour.get(it["level"], "#55575c")
            if it["zone"] == "back":
                cv.create_rectangle(*s(111, 80, 129, 170), fill=col, outline="")
                marks.append((120, 125, 6, 110, self.t("cond_z_back"), col))
            elif it["zone"] == "legs":
                cv.create_rectangle(*s(88, 190, 152, 230), fill=col, outline="")
                marks.append((138, 210, 230, 240, self.t("cond_z_legs"), col))
        for x, y, tx, ty, label, col in marks:
            cv.create_oval(*s(x - 5, y - 5, x + 5, y + 5), fill=col, outline="")
            cv.create_line(*s(x, y, tx, ty), fill=col)
            cv.create_text(*s(tx, ty - 8), text=label, fill=col, font=(self.font[0], 8),
                           anchor="w" if tx < x else "e")
        for w in self.cond_list.winfo_children():
            w.destroy()
        if not st["issues"]:
            ttk.Label(self.cond_list, text=self.t("cond_none"), style="CardMuted.TLabel").pack(anchor="w")
        for it in st["issues"]:
            col = {"bad": BAD, "warn": WARN}.get(it["level"], IDLE)
            row = tk.Frame(self.cond_list, bg=PANEL, highlightthickness=0)
            row.pack(anchor="w", fill="x", pady=2)
            tk.Frame(row, bg=col, width=3).pack(side="left", fill="y")
            txt = tk.Frame(row, bg=PANEL)
            txt.pack(side="left", padx=8, pady=4)
            tk.Label(txt, text=self.t("cond_c_" + it["cause"]), bg=PANEL, fg=INK, font=(self.font[0], 10)).pack(anchor="w")
            tk.Label(txt, text=self.t("cond_e_" + it["effect"]), bg=PANEL, fg=MUTED, font=(self.font[0], 8)).pack(anchor="w")
            tk.Label(row, text=it["value"], bg=PANEL, fg=col if it["level"] != "ok" else MUTED,
                     font=(self.font[0], 10, "bold")).pack(side="right", padx=8)

    def test_condition(self):
        """Settings test: as if the driver had slept in a day cab's seat (state only, nothing in the game)."""
        self.condition.on_sleep("daycab")
        self._save_condition()
        self._log("Test: bad night in the seat")
        self.announcer.play(["wake_bad_sleep"])

    def _needs_restock(self, reason: str) -> dict:
        """0.80.0 (the maintainer: the inventory "is useless as it is"): a store visit / a refuel fills every supply up to its
        Max by itself - Base has no expense rules, and the needs only restocked from those rules' purchases."""
        nd = getattr(self, "needs", None)
        if nd is None or not getattr(nd.config, "stock_enabled", True) or getattr(nd, "storage", None) is None                 or getattr(nd, "_quick", False):                         # a quick job's truck is not yours
            return {}
        from .needs import STOCK_TAGS
        got = {}
        for tag in STOCK_TAGS:
            n = max(0, nd.target_max(tag) - nd.total(tag))
            if n:
                nd._grid_fill(tag, n)                                    # noqa: SLF001 - at hand first, then stored
                got[tag] = n
        if got:
            nd._grid_mirror()                                            # noqa: SLF001
            if hasattr(self, "needs_path"):
                nd.save(self.needs_path)
            self._log(f"Supplies restocked ({reason}): " + ", ".join(f"{t} +{n}" for t, n in got.items()))
        return got

    def _shop_tick(self, d):
        """A store visit without refuelling (the tank may be full): the shopping rules run on "shop" and their
        costs go to pending (paid at the next refuel / lodging). When: parked in a truck lot (game log
        "Parking - Large vehicles", then standing still ~45 s) or after sleeping. 2026-11-10: the old shopping key (3) is
        gone (the maintainer: "asta e un dinozaur vechi") - the shop is the door's [F] Shop and its menu (shop_ui)."""
        import time as _time
        session = probe_dashboard.session
        if session is None:
            return
        now = _time.monotonic()
        with session._lock:  # noqa: SLF001
            sleeps = session.counts.get("derived_sleep", 0)
            acts = session.event_counts.get("spf.game_action", 0)
            act = str((session.last_events.get("spf.game_action") or {}).get("action") or "")
            keys = session.event_counts.get("spf.shop", 0)
            refuels = session.counts.get("derived_refuel", 0)
        seen_refuels = getattr(self, "_restock_refuels", None)          # 0.80.0: a refuel restocks too
        self._restock_refuels = refuels
        if seen_refuels is not None and refuels > seen_refuels and self.settings.get("shop_at_refuel"):
            self._needs_restock("refuel")                   # 2026-11-08: off by default - nothing by itself
        st = getattr(self, "_shop_st", None)
        if st is None or st.get("session") is not session:
            self._shop_st = {"session": session, "sleeps": sleeps, "acts": acts, "keys": keys, "lot": None,
                             "still": None, "last_gt": None}
            return
        speed = d.get("truck.speed")
        still = isinstance(speed, (int, float)) and abs(speed) < 0.5 and not d.get("game.paused")
        st["still"] = (st["still"] or now) if still else None
        reason = None
        pos = d.get("truck.world.placement")
        if acts > st["acts"] and act.lower().startswith("parking - large"):
            st["lot_at"] = pos                                # 2026-11-10: a truck lot here (the key may shop)
            if self.settings.get("shop_at_parking"):
                st["lot"] = now
        if seen_refuels is not None and refuels > seen_refuels:
            st["fuel_at"] = pos                               # 2026-11-10: a fuel station here (the key may shop)
        if st["lot"] and st["still"] and now - st["still"] >= 45:
            reason, st["lot"] = "parking", None
        elif st["lot"] and now - st["lot"] > 900:
            st["lot"] = None                                  # drove through the lot
        if sleeps > st["sleeps"] and self.settings.get("shop_after_sleep"):
            reason = "sleep"
        st["sleeps"], st["acts"], st["keys"] = sleeps, acts, keys
        if not reason:
            return
        gt = d.get("game.time")
        cool = float(self.settings.get("shop_cooldown_min") or 0)
        if (isinstance(gt, (int, float)) and st["last_gt"] is not None
                and gt - st["last_gt"] < cool):
            return
        st["last_gt"] = gt if isinstance(gt, (int, float)) else st["last_gt"]
        session.run_trigger("shop", {"shop.reason": reason})
        self._needs_restock("shop")                                      # 0.80.0: with or without the rules
        if hasattr(self, "_kit_after_shop"):
            self._kit_after_shop(gt)                       # 0.74.23.22: groceries for the cab's microwave
        self._toast(self.t("shop_done", r=self.t("shop_" + reason)), "money", "wallet", self.t("ph_shop"), "info")
        if hasattr(self, "load_pending"):
            self.load_pending()                           # the ledger (Real Economy)

    def _shop_eat(self):
        done = self.needs.eat_at_stop()
        if not done:
            return
        self.needs.save(self.needs_path)
        self._toast(self.t("shop_ate", t=", ".join(self.t("shop_ate_" + d) for d in done)), "needs", "coffee",
                    self.t("ph_shop"), "good")
        if self.needs.config.action_sounds and self.needs.actions:
            self.announcer.play(list(dict.fromkeys(self.needs.actions)))

    def _reaction_tick(self, d):
        if not hasattr(self, "reactions"):
            from .reactions import Reactions
            self.reactions = Reactions()
        if not self.settings.get("driver_reactions"):
            return
        import time as _time
        self.reactions.brakes = bool(self.settings.get("driver_react_brake"))
        self.reactions.sunsets = bool(self.settings.get("driver_react_sunset"))
        if hasattr(self, "temp_now"):           # 0.73: the driver feels the same temperature the phone shows
            d = dict(d, **{"world.temperature": self.temp_now(d)})
        # 0.74.20 (the maintainer: "sun overhead" in a dense fog): our fog counts as weather too
        fog = bool((getattr(self, "_wx_at", None) or {}).get("fog"))
        kind = self.reactions.tick(_time.monotonic(), dict(d, **{"wx.fog": fog}) if fog else d)
        if not kind:
            return
        import random as _random
        # 2026-11-04: the weather remark on the CB belongs to the CB addon (asked, never imported - needs runs without it)
        if (kind.startswith("weather_") and hasattr(self, "_cb_weather_remark") and self.settings.get("cb_enabled")
                and self.announcer.driver_dir is not None
                and _random.random() < float(self.settings.get("cb_remark_chance") or 0) / 100):
            if self._cb_weather_remark(kind, d):
                return
        self.announcer.play([f"react_{kind}"])
        self._log(f"Driver: {kind.replace('_', ' ')}")

    def _think_tick(self, d):
        """0.39: a longer thought now and then on a quiet stretch (think_<topic>_<n> recordings)."""
        if not self.settings.get("driver_think"):
            return
        import time as _time
        now = _time.monotonic()
        if not hasattr(self, "thinker"):
            from .think import Thinker
            self.thinker = Thinker(lambda t: self.announcer._find(f"think_{t}") is not None)  # noqa: SLF001
            self._intents_seen, self._expense_at = probe_dashboard.state.get("intents_added", 0), -1e9
        added = probe_dashboard.state.get("intents_added", 0)
        if added != self._intents_seen:                      # a new expense: money is on his mind for a while
            self._intents_seen, self._expense_at = added, now
        what = self.thinker.tick(now, d, float(self.settings.get("driver_think_minutes") or 25),
                                 self.needs.level if self.needs.config.enabled else None, now - self._expense_at < 1800)
        if what:
            self.announcer.play([what])
            self._log(f"Driver thinks out loud: {what[6:]}")

    def test_reactions(self):
        kinds = ["hard_brake", "idiot", "sunset", "heavy_traffic", "empty_night", "cold", "rain", "weather_night_cold",
                 "police"]
        self.announcer.play([f"react_{k}" for k in kinds[:4]], force=True)
        self.root.after(15000, lambda: self.announcer.play([f"react_{k}" for k in kinds[4:]], force=True))

    def _apply_driver_voice(self):
        """The driver speaks only with the recorded ElevenLabs voice (driver_voices/elevenlabs, a data pack): a line
        not recorded yet stays silent. 0.74.18: the old male / female / Windows sets are gone."""
        pack = self.data_dir / "driver_voices" / "elevenlabs"
        if not self.settings.get("needs_lines_v2") and (pack / "relief_meal_1.wav").is_file():
            # 0.55.11: the  set (30 per need, 20 per _max) overwrote the old 25 + 25; park the old leftovers
            import re
            old = pack / "old_needs"
            for p in pack.glob("need_*.wav"):
                m = re.fullmatch(r"(need_[a-z]+?)(_max)?_(\d+)\.wav", p.name)
                if m and int(m.group(3)) > (20 if m.group(2) else 30):
                    old.mkdir(exist_ok=True)
                    p.replace(old / p.name)
            self.settings.set("needs_lines_v2", True)
        self.announcer.driver_dirs = [pack] if pack.is_dir() else []
        self.announcer.driver_dir = self.announcer.driver_dirs[0] if self.announcer.driver_dirs else None

    def _bump_tick(self, d):
        """0.73.20: the probe felt a jolt (bump_detector, 30-60 Hz): the driver may say something - "rough patch",
        never "pothole" (nothing confirms what it was). A voice only when its recording exists."""
        n, hard = d.get("world.bumps"), d.get("world.bumps_hard")
        if not isinstance(n, (int, float)):
            return
        seen, seen_h = getattr(self, "_bumps_seen", None), getattr(self, "_bumps_hard_seen", 0)
        self._bumps_seen, self._bumps_hard_seen = n, hard if isinstance(hard, (int, float)) else seen_h
        if seen is None or n <= seen or not self.settings.get("driver_reactions") or \
                self.settings.get("driver_react_bumps") is False:
            return
        import random as _random
        import time as _time
        is_hard = isinstance(hard, (int, float)) and hard > seen_h
        last = d.get("world.bump_last")
        self._log(f"Road: a {'hard ' if is_hard else ''}jolt ({last:.1f} m/s2)" if isinstance(last, (int, float))
                  else "Road: a jolt")
        now = _time.monotonic()
        if now - getattr(self, "_bump_said", -1e9) < 180 or _random.random() >= (0.7 if is_hard else 0.25):
            return
        self._bump_said = now
        self.announcer.play(["react_bump_hard" if is_hard else "react_bump_rough"])

    def _free_tick(self, d):
        """Quick jobs: "Free as a wind" (no job in progress, probe 0.5.3+) ends the job, a new quick job
        starts the next one. Covers jobs that end without a delivered/cancelled event.
        Needs a few steady ticks (world reloads, menus)."""
        on = d.get("job.on")
        if not isinstance(on, bool):
            return
        if on and d.get("job.market"):
            self._job_market = d.get("job.market")
        if on != getattr(self, "_job_seen", None):
            self._job_seen, self._job_steady = on, 0
            return
        self._job_steady += 1
        if self._job_steady != 3:
            return
        prev, self._job_state = getattr(self, "_job_state", None), on
        quick = getattr(self, "_job_market", None) == "quick_job"
        if prev is None or prev == on or not quick:
            return
        if not on:
            self._log("Free as a wind: quick job over.")
            self._quick_job_ended(force=True)
        else:
            self._quick_job_ended(force=True)        # nothing if the end was already seen
            self._qj_free = False
            self._log(f"New quick job: {d.get('job.cargo') or '?'} {d.get('job.from') or '?'} -> {d.get('job.to') or '?'}.")

    def _quick_job_ended(self, force=False):
        """A quick job delivered or cancelled: the next quick job gets a fresh driver right away
        (the game writes no save when a quick job starts, so the job check would see it late).
        The tachograph also starts a new driving day: the next quick job is a different driver."""
        quick = force or self.cab.get("source") == "quick_job"
        if not quick or getattr(self, "_qj_free", False):
            return
        self._qj_free = True
        self.tacho.new_day()
        self.tacho.save(self.tacho_path)
        self._log("Tachograph: quick job ended, new driving day for the next one.")
        if not self.needs.config.enabled:
            return
        self.needs.reset()
        self.needs.save(self.needs_path)
        self._needs_fresh = True
        self._log("Driver needs: quick job ended, fresh driver for the next one.")

    def _job_check(self, r):
        """Own truck: the day is never reset by jobs. Quick jobs: a different job starts a new day."""
        if r.get("source") != "quick_job" or not r.get("job_key"):
            return
        if self.tacho.on_job(r["job_key"], r.get("job_start")):
            self._log(f"Tachograph: new quick job, new driving day ({r['job_key']}).")
            self._qj_free = False
            if self._needs_fresh:            # already reset when the previous quick job ended
                self._needs_fresh = False
            else:
                self.needs.reset()
                self.needs.save(self.needs_path)
                self._log("Driver needs: new quick job, fresh driver.")
        self.tacho.save(self.tacho_path)

    def _needs_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .needs import DriverNeeds
        self.needs_path = self.data_dir / "needs.json"
        self.needs = DriverNeeds.load(self.needs_path)
        from .needs import CruiseDetector
        self.cruise_det = CruiseDetector()
        self._day_reset_seen = None
        from .condition import Condition, ConditionConfig          # 0.39: bad sleep and stretch breaks
        self.condition = Condition(ConditionConfig.from_dict(self.settings.get("condition_cfg")))
        self.condition_path = self.data_dir / "condition.json"
        try:
            self.condition.load(json.loads(self.condition_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self._cond_reset_seen = None

    def _mod_scan_run(self, manual: bool = False):
        """0.73.37 (the maintainer): at start, the mods' cab objects (mod_scan): only new / changed mods are read; what they
        add is reported once (phone + log), the matches count for the cab right away."""
        if not manual and self.settings.get("mod_scan_on") is False:
            return
        if getattr(self, "_mod_scan_busy", False):
            return
        self._mod_scan_busy = True
        from . import mod_scan

        def done(r, exc):
            self._mod_scan_busy = False
            if exc:
                self._log(f"Mod scan: {exc}")
                self.feature_status("supplies", self.t("mods_scan_err", e=exc))
                return
            text = self._mod_scan_text(r)
            self._log("Mod scan: " + text)
            for mod, items in r["unknown"].items():
                self._log(f"  {mod}: not placed: {', '.join(items[:12])}")
            self.feature_status("supplies", text)
            try:                                              # 0.73.38: the phone map's roads vs the active map mods
                from .game_files import active_mods
                mc = mod_scan.map_check(self.data_dir, active_mods())
            except Exception:  # noqa: BLE001
                mc = None
            if mc and hasattr(self, "_phone_note"):
                # 0.74.21 (the maintainer's banner ended in an empty "In it but not active:"): only the parts that have names,
                # short names (no .scs), so the banner holds the whole text
                short = lambda xs: ", ".join(str(x).rsplit(".scs", 1)[0].replace("_", " ") for x in xs)   # noqa: E731
                parts = ([self.t("map_pack_missing", m=short(mc["missing"]))] if mc["missing"] else []) +                         ([self.t("map_pack_extra", x=short(mc["extra"]))] if mc["extra"] else [])
                msg = " ".join(parts + [self.t("map_pack_ask")])
                self._log("Map: " + msg)
                if hasattr(self, "_phone_note"):
                    self._phone_note("road", "bolt", self.t("mods_title"), msg, "warn", 12)
            if r["new"] or r["changed"]:
                self.cab["seen"] = None                       # the next look at the save uses the new names
                if hasattr(self, "_phone_note"):
                    if hasattr(self, "_phone_note"):
                        self._phone_note("road", "bolt", self.t("mods_title"), text, "info", 10)
        self._run(lambda: mod_scan.scan(self.data_dir), done)

    def _mod_scan_text(self, r: dict) -> str:
        if not r["new"] and not r["changed"]:
            return self.t("mods_nothing_new")
        parts = []
        for mod, tags in r["found"].items():
            parts.append(f"{mod}: " + ", ".join(f"{n} {self.t('tag_' + t)}" for t, n in sorted(tags.items())))
        unknown = sum(len(v) for v in r["unknown"].values())
        head = self.t("mods_first" if r["first"] else "mods_new", n=len(r["new"]) + len(r["changed"]))
        return head + (" " + "; ".join(parts[:6]) if parts else "") +             (" " + self.t("mods_unknown", n=unknown) if unknown else "")

    def _cab_tick(self, game_time):
        from .cab_detect import detect_from_save, find_matching_save, log_truck  # noqa: PLC0415
        self.cab["tick"] += 1
        if self.cab["busy"] or self.cab["tick"] % 15 or not isinstance(game_time, (int, float)):
            return
        self.cab["busy"] = True
        ats_dir, truck = self.api.ats_dir, self.truck

        def work():
            save = find_matching_save(ats_dir, int(game_time))
            if save is None:
                return None
            stamp = (str(save), save.stat().st_mtime)
            if stamp == self.cab["seen"]:
                return "unchanged"
            r = detect_from_save(save)
            r["stamp"] = stamp
            log_truck(self.data_dir / "trucks_seen.csv", r, truck)
            return r

        def done(r, exc):
            self.cab["busy"] = False
            if exc:
                self._log(f"Cabin detection: {exc}"); return
            if r in (None, "unchanged"):
                return
            if hasattr(self, "_job_check"):
                self._job_check(r)
            from .accessories import load_tags, tags_for, with_auto
            all_tags = tags_for(r.get("accessories") or [],
                                with_auto(load_tags(self.data_dir / "accessory_tags.json"), self.data_dir))
            self.cab["has_cb"] = "cb" in all_tags
            tags = (all_tags - {"cb"}) if self.settings.get("supplies") else set()
            self.cab["paint"] = r.get("paint")           # 0.42: the save's paint colors, to confirm the live finder
            self.cab.update(key=r["key"], cab=r["cab"], source=r["source"], parts=r.get("parts") or {},
                            model=r.get("model"), seen=r["stamp"], tags=tags, cab_name=r.get("cab_name"),
                            sleeper_inches=r.get("sleeper_inches"),
                            accessories=list(r.get("accessories") or []))   # 0.74.25.37: "slot/name" (the laptop)
            session = probe_dashboard.session
            if session is not None:
                with session._lock:  # noqa: SLF001
                    session.state["truck.cabin_key"] = r["key"]
                    session.state["truck.cab_auto"] = r["cab"]
                    for k in [k for k in session.state if k.startswith("acc.")]:
                        del session.state[k]
                    for tag in tags:
                        session.state["acc." + tag] = True
            self._show_vehicle()
            if hasattr(self, "_show_current_truck"):
                self._show_current_truck()
            self._log(f"Cabin detection: {r.get('key')} ({r.get('source')}) from {Path(r['save']).parent.name}")
            if r.get("accessories"):
                self._log("Truck accessories: " + ", ".join(r["accessories"]))
        self._run(work, done)

    def _show_vehicle(self):
        from .rules_form import labels  # noqa: PLC0415
        _, _, cabs, _ = labels(self.lang)
        c = self.cab
        if not getattr(self, "diag_val", None):          # 2026-11-05: the old window's truck card - not in Base / the web UI
            return
        if not c["key"] and not c["parts"]:
            self.diag_val["cabin"].configure(text=self.t("no_truck")); return
        chosen = ((self.rules or {}).get("cabs", {}).get("by_cabin_key") or {}).get(c["key"]) or c["cab"]
        parts = c["parts"]
        self.diag_val["truck"].configure(text=c.get("model") or parts.get("preset") or "–")
        game_name = c.get("cab_name") or ""          # in-game name from the cabin catalog, e.g. 860 / 72" Sleeper
        if game_name and c.get("sleeper_inches") and '"' not in game_name:
            game_name += f' · {c["sleeper_inches"]}"'
        cabin = (c["key"] or "–").split(":")[-1] + (f" ({game_name})" if game_name else "")
        self.diag_val["cabin"].configure(text=f"{cabin}  →  {cabs.get(chosen, cabs['unknown'])}")
        for k in ("engine", "transmission", "chassis"):
            self.diag_val[k].configure(text=parts.get(k, "–"))
        self.diag_val["supplies"].configure(text=", ".join(sorted(c.get("tags") or [])) or "–")
        self.diag_val["source"].configure(text={"my_truck": self.t("own"), "assigned_truck": self.t("assigned"),
                                                "assigned_vehicles": self.t("own"), "trucks": self.t("own"),
                                                "quick_job": self.t("quick")}.get(c["source"], c["source"] or "–"))


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings stores (settings_store routes "needs." / "cond." here)
def _needs_fresh():
    from .needs import NeedsConfig
    return NeedsConfig()


def _needs_save(a, obj):
    if not obj.penalties:
        a.needs.penalty_due.clear()
    a.needs.save(a.needs_path)


def _cond_fresh():
    from .condition import ConditionConfig
    return ConditionConfig()


settings_store.obj_store("needs", lambda a: a.needs.config, _needs_fresh, _needs_save)
settings_store.obj_store("cond", lambda a: a.condition.config, _cond_fresh,
                         lambda a, obj: a.settings.set("condition_cfg", a.condition.config_dict()))


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, K, N, O, RADIAL_WEDGES
    needs_nums = (("fatigue_full", 60, 3000), ("thirst_full", 60, 3000), ("hunger_full", 60, 3000),
                      ("stretch_full", 60, 3000), ("warn_at", 1, 100), ("eat_seconds", 1, 600),
                      ("stretch_delay_seconds", 1, 600), ("stretch_seconds", 1, 600), ("coffee_relief", 1, 100),
                      ("stop_seconds", 1, 600), ("consume_at", 1, 100), ("consume_chance", 1, 100), ("nag_seconds", 10, 3600),
                      ("cruise_min_kmh", 10, 150), ("cruise_settle_seconds", 5, 600), ("cruise_every_seconds", 10, 3600),
                      ("cruise_chance", 1, 100), ("cruise_stretch_min", 1, 100), ("cruise_stretch_max", 1, 100),
                      ("cruise_thr_min", 1, 100), ("cruise_thr_max", 1, 100), ("light_seconds", 1, 120),
                      ("light_chance", 1, 100), ("long_stop_minutes", 5, 1440), ("sleep_growth", 0, 100),
                      ("wake_at", 1, 100), ("bag_topup_chance", 0, 100), ("meal_gap_minutes", 0, 600))
    return [
        (29, Feature("needs", "driver", "needs_card", on="needs.enabled",
                fields=(B("needs.sounds", "needs_sounds"), B("needs.stock_enabled", "stock_on"),
                        B("needs.penalties", "penalties_on"), B("needs.nag", "nag_on"),
                        B("needs.cruise_enabled", "cruise_on"), B("needs.carry_enabled", "carry_on"),
                        B("needs.light_stretch", "light_on"), B("needs.action_sounds", "act_sounds_on"))
                + tuple(N("needs." + k, "nf_" + k, lo, hi) for k, lo, hi in needs_nums)
                + tuple(N("needs.capacity." + t, "cap_" + t, 0, 50) for t in ("water", "soda", "snacks", "coffee")),
                actions=(("test_needs", "test_needs"),), apply="needs", tags=("sleepy", "thirst", "hunger", "stretch"))),
        (33, Feature("inventory", "driver", "inv_card", "inv_card_hint", on="s.inv_on", on_label="inv_on_label",
                fields=(K("s.inv_key", "inv_k"), B("s.inv_pause", "inv_c_pause"), B("needs.grid_storage", "inv_c_grid"),
                        B("needs.bag", "inv_c_bag"), B("needs.grid_refill", "inv_c_refill"),
                        N("needs.unpack_below", "inv_n_unpack", 0, 6),
                        C("needs.coolbox", "inv_coolbox", (("auto", "inv_cb_auto"), ("on", "inv_cb_on"), ("off", "inv_cb_off"))),
                        C("s.inv_icons", "inv_icons", (("gamey", "inv_ic_gamey"), ("photo", "inv_ic_photo"), ("flat", "inv_ic_flat"),
                                                       ("none", "inv_ic_none")))),
                tags=("inventory", "stock", "min", "max", "bag", "cool box", "fridge"))),
        (34, # 0.73.53: the radial menu (radial_ui.py, probe 0.8.29)
        Feature("radial", "driver", "rad_card", "rad_hint", on="s.radial_on", fields=(K("s.radial_key", "rad_k"),
                                                                                    B("s.radial_pause", "rad_pause"), B("s.radial_x_smart", "rad_smart"))
                + (O("s.radial_items", "rad_order", RADIAL_WEDGES, "rin_"),),
                tags=("radial", "wheel", "quick", "drink", "eat", "stretch", "gta"))),
        (38, Feature("supplies", "driver", "supplies_card", "supplies_hint", on="s.supplies", panel="tags", apply="supplies",
                fields=(B("s.mod_scan_on", "mods_c_scan"),), actions=(("mod_scan", "mods_scan_now"),), status=True)),
        (39, Feature("shop", "driver", "shop_card",
                fields=(B("s.shop_at_parking", "shop_at_parking_on"), B("s.shop_after_sleep", "shop_after_sleep_on"),
                        N("s.shop_cooldown_min", "shop_cooldown", 0, 1440)))),
        (40, Feature("condition", "driver", "cond_card", "cond_hint", on="cond.enabled",
                fields=(B("s.cond_voice", "cond_voice"),
                        N("cond.quality.daycab", "cond_f_q_daycab", 0, 100), N("cond.quality.small_sleeper", "cond_f_q_small", 0, 100),
                        N("cond.quality.big_sleeper", "cond_f_q_big", 0, 100),
                        N("cond.stack.0", "cond_f_stack1", 0, 100), N("cond.stack.1", "cond_f_stack2", 0, 100),
                        N("cond.stack.2", "cond_f_stack3", 0, 100),
                        N("cond.break_every", "cond_f_break_every", 10, 600), N("cond.break_every_min", "cond_f_break_every_min", 10, 600),
                        N("cond.break_seconds", "cond_f_break_seconds", 5, 900), N("cond.grace", "cond_f_grace", 0, 240),
                        N("cond.complain_minutes", "cond_f_complain_minutes", 1, 240)),
                actions=(("cond_test", "cond_test"),), apply="condition")),
        (86, Feature("reactions", "cb", "react_title", on="s.driver_reactions",
                fields=(B("s.driver_react_brake", "driver_react_brake"), B("s.driver_react_sunset", "driver_react_sunset"),
                        B("s.driver_react_bumps", "driver_react_bumps"),
                        B("s.driver_think", "driver_think"), N("s.driver_think_minutes", "driver_think_minutes", 5, 120, 5)),
                actions=(("test_react", "test_react"), ("test_think", "test_think")))),
    ]


# 0.74.26 (docs/MODULAR_BASE.md): the snapshot's "needs" section (moved from ui_state)
SUPPLY_TAGS = ("water", "soda", "coffee", "snacks", "meal")


def needs_block(n, t) -> dict:
    on = bool(n.config.enabled)
    levels = {k: round(float(n.level.get(k, 0.0)), 1) for k in ("fatigue", "thirst", "hunger", "stretch")}
    reach = []
    for need in ("thirst", "hunger", "fatigue"):
        where, tag, cnt = um.supplies(n, need)
        if where == "reach":
            reach.append(f"{t('v5_tag_' + tag).lower()} {cnt}")
    sup = []
    for tag in SUPPLY_TAGS:
        have = n.stock.get(tag, 0) if tag in n.have else None
        cap = n._cap(tag) if tag in n.have else None                          # noqa: SLF001
        hcap = n.hidden_cap.get(tag)
        if have is None and not hcap and not n.carry.get(tag):
            continue
        sup.append({"tag": tag, "name": t("v5_tag_" + tag), "reach": have, "cap": cap,
                    "stored": n.hidden.get(tag, 0) if hcap else None, "scap": hcap, "bag": bool(n.carry.get(tag))})
    return {"on": on, "warn": n.config.warn_at, "levels": levels if on else {}, "reach": ", ".join(reach),
            "supplies": sup, "food_pending": bool(n.food_pending)}


ui_state.state_block("needs", lambda app, d, gt: needs_block(app.needs, app.t))
