"""0.54: Settings > General - the in-game keys drawn as keycaps (click one, press the new key) and the debug tools."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .ui_util import atomic_write_json
from . import keybinds as kbm

# tkinter keysym -> SPF key name
_SYM = {"Tab": "KEY_TAB", "minus": "KEY_HYPHEN", "equal": "KEY_EQUAL", "comma": "KEY_COMMA", "period": "KEY_PERIOD", "slash": "KEY_SLASH",
        "semicolon": "KEY_SEMICOLON", "apostrophe": "KEY_APOSTROPHE", "bracketleft": "KEY_LBRACKET",
        "bracketright": "KEY_RBRACKET", "backslash": "KEY_BACKSLASH", "grave": "KEY_GRAVE", "Insert": "KEY_INSERT",
        "Delete": "KEY_DELETE", "Home": "KEY_HOME", "End": "KEY_END", "Prior": "KEY_PAGEUP", "Next": "KEY_PAGEDOWN"}
CAP_BG, CAP_TOP, CAP_EDGE, CAP_INK, CAP_BAD, CAP_WAIT = "#2b3440", "#3a4655", "#141a21", "#f2f2f2", "#c0392b", "#e6a700"


def spf_key(event) -> str | None:
    s = event.keysym
    if len(s) == 1 and s.isalnum():
        return "KEY_" + s.upper()
    if s.startswith("KP_") and s[3:].isdigit():
        return "KEY_NUMPAD" + s[3:]
    if s[:1] == "F" and s[1:].isdigit() and 1 <= int(s[1:]) <= 12:
        return "KEY_" + s
    return _SYM.get(s)


class KeysMixin:

    def _card_bg(self):
        try:
            return ttk.Style().lookup("Card.TFrame", "background") or "#1e252d"
        except tk.TclError:
            return "#1e252d"

    def _cap(self, cap, text, edge, w=58, h=46, size=13):
        """One keycap: the side, the top, the dish, the letter."""
        cap.delete("all")
        cap.create_rectangle(3, 5, w - 3, h - 2, fill=edge, outline=edge, width=2)
        cap.create_rectangle(3, 2, w - 3, h - 8, fill=CAP_BG, outline=edge, width=2)
        cap.create_rectangle(8, 5, w - 8, h - 13, fill=CAP_TOP, outline="")
        cap.create_text(w // 2, (h - 8) // 2 + 1, text=text, fill=CAP_INK,
                        font=(self.font[0], size if len(text) <= 2 else max(7, size - 4), "bold"))

    def _live_keys(self, parent):
        """0.54: the LIVE screen - every in-game key as a small keycap with what it does (read-only)."""
        box = ttk.Frame(parent, style="Card.TFrame")
        ttk.Label(box, text=self.t("kb_live"), style="CardMuted.TLabel").grid(row=0, column=0, columnspan=10, sticky="w")
        self._live_caps = []
        names = self.t("kb_short").split("|")
        for i, ((g, a, _d, _l), name) in enumerate(zip(kbm.ACTIONS, names)):
            r, c = 1 + i // 5, (i % 5) * 2
            cap = tk.Canvas(box, width=40, height=34, bg=self._card_bg(), highlightthickness=0)
            cap.grid(row=r, column=c, padx=(0, 4), pady=2, sticky="w")
            ttk.Label(box, text=name, style="CardMuted.TLabel").grid(row=r, column=c + 1, sticky="w", padx=(0, 14))
            self._live_caps.append(((g, a), cap))
        self._live_keys_draw()
        return box

    def _live_keys_draw(self):
        keys = kbm.read(kbm.settings_path(self._probe_dir()))
        for k, cap in getattr(self, "_live_caps", []):
            try:
                self._cap(cap, kbm.label(keys[k]), CAP_EDGE, 40, 34, 11)
            except tk.TclError:
                pass





    # -- debug tools ------------------------------------------------------------------

    def _dbg_reset_needs(self):
        if not messagebox.askyesno("ATS Trucker Life", self.t("dbg_needs_ask")):
            return
        n = self.needs
        n.level = {k: 0.0 for k in n.level}            # fed, rested, clean - the cab stock and bag stay
        n.food_pending = False
        n.penalty_due.clear()
        n.last_nag.clear()
        n.warned.clear()
        n.save(self.needs_path)
        self._log("Debug: driver needs reset")
        self.feature_status("debug", self.t("dbg_done"))

    def _dbg_restock(self):
        """Cab stock full again (the items this truck has) and one of each for the road in the bag."""
        from .needs import CARRY_TAGS, STOCK_TAGS
        n = self.needs
        for t in STOCK_TAGS:
            if t in n.have or t in n.stock:
                n.stock[t] = n._cap(t)  # noqa: SLF001
        for t in CARRY_TAGS:
            n.carry[t] = 1
        n.hidden = dict(n.hidden_cap)                  # cabinets / fridge full too (your own truck)
        n.save(self.needs_path)
        self._log("Debug: cab stock and road items restocked")
        self.feature_status("debug", self.t("dbg_done"))

    def _dbg_reset_tacho(self):
        if not messagebox.askyesno("ATS Trucker Life", self.t("dbg_tacho_ask")):
            return
        tc = self.tacho
        tc.intervals = []                              # no driving on record: a full day and week ahead
        tc.day_reset_at = tc.week_reset_at = tc.last_time
        tc.rest_since = None
        tc.save(self.tacho_path)
        self._log("Debug: tachograph reset")
        self.feature_status("debug", self.t("dbg_done"))

    def _dbg_reset_condition(self):
        if not messagebox.askyesno("ATS Trucker Life", self.t("dbg_cond_ask")):
            return
        from .condition import Condition
        self.condition = Condition(self.condition.config)
        atomic_write_json(self.condition_path, self.condition.to_dict())
        self._log("Debug: driver condition reset")
        self.feature_status("debug", self.t("dbg_done"))

