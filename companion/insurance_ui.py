"""0.74.14: the monthly insurance premium, the app side (insurance.py): the insured value from the newest save (the
truck you drive, its parts' dealer prices, its miles), the miles from the live odometer, crashes from the Ledger's
record; every 30 game days one charge (single player only), a phone note and a calendar line."""
from __future__ import annotations

import json
from pathlib import Path

from .ui_util import atomic_write_json
from . import probe_dashboard


class InsuranceMixin:
    def _ins_cfg(self):
        from .insurance import PremiumConfig
        s = self.settings
        return PremiumConfig(enabled=s.get("ins_on") is not False, occ=bool(s.get("ins_occ")),
                             value=int(s.get("ins_value") or 0), trailer_value=int(s.get("ins_trailer_value") or 0))

    # -- the insured value (called from the Fleet reader's background thread) ------------------------------------
    def _part_price(self, path: str) -> int:
        cache = self.__dict__.setdefault("_ins_prices", {})
        if path not in cache:
            from . import economy_mod as em
            if getattr(self, "_ins_srcs", None) is None:
                self._ins_srcs = em.sources()
            got = em.first(self._ins_srcs, path)
            try:
                cache[path] = int(float(em.get_key(got[0], "price") or 0)) if got else 0
            except ValueError:
                cache[path] = 0
        return cache[path]

    def _ins_value(self, snap: dict) -> dict:
        """{truck, trailer, value, new}: what the policy insures (an estimate unless set in Settings)."""
        from .insurance import depreciated
        trucks = snap.get("trucks") or []
        truck = next((t for t in trucks if t.get("plate") == snap.get("player_truck")), None)
        if truck is None and len(trucks) == 1:
            truck = trucks[0]
        trailer = next((t for t in snap.get("trailers") or [] if t.get("plate") == snap.get("player_trailer")), None)
        out = {"truck": truck.get("plate") if truck else None, "trailer": trailer.get("plate") if trailer else None}
        new_t = sum(self._part_price(p) for p in (truck or {}).get("parts") or [])
        new_r = sum(self._part_price(p) for p in (trailer or {}).get("parts") or [])
        out["truck_value"] = depreciated(new_t, (truck or {}).get("odometer_km") or 0) if new_t else 0
        out["trailer_value"] = depreciated(new_r, (trailer or {}).get("odometer_km") or 0) if new_r else 0
        out["new"] = new_t + new_r
        return out

    # -- the bill ------------------------------------------------------------------------------------------------
    def _ins_path(self) -> Path | None:
        lg = getattr(self, "ledger", None)
        return Path(self.data_dir) / "insurance" / f"{lg.profile}.json" if lg is not None else None

    def _ins_quote(self, miles_30: float) -> float:
        from .insurance import claim_weights, incidents, monthly
        cfg = self._ins_cfg()
        snap = getattr(self, "_fleet", None) or {}
        iv = snap.get("insured") or {}
        value = cfg.value or ((iv.get("truck_value") or 0) + (cfg.trailer_value or iv.get("trailer_value") or 0))
        today = int((snap.get("game_time") or 0) // 1440)
        crashes = []
        lg = getattr(self, "ledger", None)
        gdate = self._game_date() if hasattr(self, "_game_date") else None
        if lg is not None and gdate is not None:
            from datetime import date
            for ev in getattr(lg, "record", []) or []:
                if ev.kind == "CRASH" and ev.day:
                    try:
                        day = today - (gdate - date.fromisoformat(ev.day)).days
                    except ValueError:
                        continue
                    parts = str(ev.id).split(":")              # "player.fined:<game minutes>:<count>"
                    gt = float(parts[1]) if len(parts) > 2 and parts[1].isdigit() and int(parts[1]) > 0 else None
                    crashes.append((day, gt))
        # 0.74.23.41 (an audit): one entry per accident, cost unknown -> minor; the fine is never the claim
        minor, major = claim_weights([(day, 0) for day in incidents(crashes)], today)
        relaxed = (self.settings.get("econ_preset") or "real") == "relaxed"
        return monthly(value, miles_30, today < 360, minor, major, relaxed, cfg.occ)

    def _ins_tick(self, d: dict):
        """Once per game day: close a 30-day period -> charge it."""
        cfg = self._ins_cfg()
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)):
            return
        today = int(gt // 1440)
        if today == getattr(self, "_ins_day", None):
            return
        self._ins_day = today
        snap = getattr(self, "_fleet", None)
        path = self._ins_path()
        if path is None:
            return
        from .insurance import TERM_DAYS, Policy
        try:
            pol = Policy.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pol = Policy()
        iv = (snap or {}).get("insured") or {}
        if not cfg.enabled or not iv.get("truck"):
            # 0.74.23.41 (an audit): switched off, or no own truck (Quick Jobs / company trucks) = not covered:
            # those days are never billed when it comes back
            if pol.start_day is not None:
                pol.pause(today)
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_json(path, pol.to_dict())
            return
        preset = self.settings.get("econ_preset") or "real"
        sig = f"{iv['truck']}|{preset}|{int(cfg.occ)}|{cfg.value}|{cfg.trailer_value}"
        got = pol.tick(today, d.get("truck.odometer"), self._ins_quote, sig,
                       TERM_DAYS["relaxed" if preset == "relaxed" else "real"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if not got:
            atomic_write_json(path, pol.to_dict())
            return
        pid, bill, days = got
        if probe_dashboard.multiplayer():
            self._log(f"Insurance: period {pid} not charged (multiplayer)")
            atomic_write_json(path, pol.to_dict())
            return
        # 0.74.23.26 (an audit): the charge first, with an id of its own period (asked again after a crash it is
        # kept once), then the period saved as billed - before, a crash in between lost the period for good
        if hasattr(self, "_ow_expense"):
            self._ow_expense("misc", int(round(bill * 100)), f"Truck insurance - {days} days", gt,
                             tx_id=f"ins:{path.stem}:{pid}")
        atomic_write_json(path, pol.to_dict())
        text = self.t("ins_billed", c=f"${bill:,.2f}", d=days)
        self._toast(text, "money", "bolt", self.t("ins_title"), "warn")
        self._log(f"Insurance: {pid} {days} days ${bill:,.2f}")
        if hasattr(self, "_cal_note"):
            try:
                self._cal_note("money", text)
            except Exception:  # noqa: BLE001 - the calendar log is optional
                pass
        self.feature_status("ins_premium", self.ins_status())

    def ins_status(self) -> str:
        snap = getattr(self, "_fleet", None) or {}
        iv = snap.get("insured") or {}
        if not iv.get("truck"):
            return self.t("ins_no_truck")
        cfg = self._ins_cfg()
        value = cfg.value or ((iv.get("truck_value") or 0) + (cfg.trailer_value or iv.get("trailer_value") or 0))
        return self.t("ins_quote", c=f"${self._ins_quote(10000):,.2f}", v=f"${value:,}", t=iv["truck"])
