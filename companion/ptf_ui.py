"""0.70 / 2026-11-05: what a pre-trip finds (pretrip_findings.py) - the Mechanical addon's. It lived in
duty_ui (Hours & Logbook), so in Base the walk-around inspection and the findings card called methods the app did not
have. The pre-trip itself (the duty status, the clock skip) stays Hours & Logbook's; the findings work without it."""
from __future__ import annotations

import random
import time

from . import probe_dashboard

PRETRIP_KEY = "backspace"                 # duty_ui's default pre-trip key (Hours & Logbook may set another)


class PtfMixin:
    def _ptf_key(self) -> str:
        """The key the repair offer names: Hours & Logbook's pre-trip key when that addon is here, else its default."""
        cfg = getattr(getattr(self, "duty", None), "config", None)
        return (getattr(cfg, "pretrip_key", None) or PRETRIP_KEY).upper()

    def _ptf_cfg(self):
        from .pretrip_findings import FindingsConfig
        s, d = self.settings, FindingsConfig()
        keys = {"ptf_on": "enabled", "ptf_chance": "chance_pct", "ptf_second": "second_pct", "ptf_cite": "cite_pct",
                "ptf_fine": "fine_pct", "ptf_confirm": "confirm_s"}
        return FindingsConfig(**{f: s.get(k) if s.get(k) is not None else getattr(d, f) for k, f in keys.items()}).clean()

    def _ptf(self):
        if not hasattr(self, "_ptf_obj"):
            from .pretrip_findings import Findings
            self._ptf_path = self.data_dir / "pretrip_findings.json"
            self._ptf_obj = Findings.load(self._ptf_path)
            self._ptf_offer = (0.0, [])
        return self._ptf_obj

    def _ptf_prompt(self, f, found, secs):
        """0.74.25.9: the repair offer in the game as a prompt ("[BACKSPACE] Repair: ...") - the toasts can be off."""
        key = self._ptf_key()
        first = f.button(found[0], self.lang) if found else ""
        more = f" +{len(found) - 1}" if len(found) > 1 else ""
        probe_dashboard.send_command(f"PROMPT {key}\t{self.t('ptf_prompt', b=first)}{more}\t{max(1, int(secs))}")

    def _ptf_offer_open(self) -> bool:
        return bool(getattr(self, "_ptf_offer", (0.0, []))[1]) and time.monotonic() < self._ptf_offer[0]

    def ptf_repair(self, ids=None):
        """Repair open defects (all, or these ids): ledger + game clock. Returns the repaired ones."""
        f = self._ptf()
        done = f.repair(ids if ids is not None else [d.id for d in f.known()])   # 0.74.23.14: not what nobody saw
        self._ptf_offer = (0.0, [])
        probe_dashboard.send_command("PROMPT clear")
        if not done:
            return []
        f.save(self._ptf_path)
        if hasattr(self, "book_repaired"):
            self.book_repaired()                          # 0.74.25: a red point wants a new look
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        cost = sum(d.cost for d in done)
        minutes = sum(d.minutes + d.wait for d in done)
        if cost and hasattr(self, "_ow_expense"):
            names = ", ".join(f.catalog[d.id]["slug"].replace("_", " ") for d in done)
            self._ow_expense("misc", cost * 100, f"Pre-trip repair: {names}", gt)

        if minutes > 0 and hasattr(probe_dashboard, "skip_screen"):       # 0.80.0: the waiting screen
            names = ", ".join(f.catalog[d.id]["slug"].replace("_", " ") for d in done)
            probe_dashboard.skip_screen("repair", self.t("pretrip_title"), self.t("skip_repair_t", w=names, m=minutes),
                                        minutes)

        def step(left):
            if left <= 0:
                if hasattr(probe_dashboard, "skip_screen_off_later"):
                    probe_dashboard.skip_screen_off_later(getattr(self, "root", None), 7000)
                return
            probe_dashboard.send_command(f"SKIPMORE {1 if left - min(240, left) > 0 else 0}")
            if probe_dashboard.send_command(f"SKIP {min(240, left)}"):
                self.root.after(1500, lambda: step(left - min(240, left)))
        step(minutes)
        self._toast(self.t("ptf_fixed", n=len(done), c=cost, m=minutes), "road", "check", self.t("pretrip_title"), "good")
        self._log(f"Pre-trip repair: {', '.join(d.id for d in done)} - ${cost}, {minutes} min")
        self.feature_status("pt_findings", self.ptf_status())
        return done

    def ptf_police(self):
        """An officer at the truck (called with the police / scale check): open defects may be written up."""
        cfg = self._ptf_cfg()
        f = self._ptf()
        if not cfg.enabled or not f.open:
            return
        with probe_dashboard.lock:
            data = probe_dashboard.state.get("data") or {}
            gt, sp = data.get("game.time"), data.get("truck.speed")
        if isinstance(sp, (int, float)) and abs(sp) > 1.0:
            # 0.74.25.44 (the maintainer: "and above all not while driving"): a camera / a ticket while moving - nobody looked at
            # the truck, so no defect is written up
            self._log("Pre-trip defects: not written up - the truck is moving (nobody looked at it)")
            return
        for d, fine in f.police(random.Random(), cfg, gt if isinstance(gt, (int, float)) else None):
            name = f.catalog[d.id]["slug"].replace("_", " ")
            if fine > 0 and hasattr(self, "_ow_expense"):
                self._ow_expense("fines", fine * 100, f"Defect written up: {name}", gt)
            self._toast(self.t("ptf_cited", t=d.text, f=fine) if fine > 0 else self.t("ptf_warned", t=d.text),
                        "road", "warn", self.t("ph_insp"), "bad" if fine > 0 else "warn")
            self._log(f"Police wrote up an open defect: {d.id} {name} - " + (f"${fine}" if fine > 0 else
                                                                            "a warning (missed on the check)"))
            if hasattr(self, "scene_defect"):
                self.scene_defect(name, fine > 0)
        if getattr(self, "_ptf_path", None) is not None:
            f.save(self._ptf_path)                         # 0.74.23.14: what the officer saw is known now

    def ptf_status(self) -> str:
        f = self._ptf()
        known = f.known()                                  # 0.74.23.14: a missed / unchecked defect is not shown
        if not known:
            return self.t("ptf_none")
        return self.t("ptf_open", n=len(known), l="; ".join(f"{d.text} ({f.button(d, self.lang)})" for d in known))


__all__ = ["PtfMixin", "PRETRIP_KEY"]
