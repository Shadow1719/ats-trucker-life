"""0.53: the LEDGER tab and the code that fills the ledger from the game and the app (mixed into DesktopApp)."""
from __future__ import annotations


from . import probe_dashboard
from .game_calendar import active_profile, date_for
from .ledger import Entry, Ledger

# game events -> (ledger category, the event's amount field)
GAME_EVENTS = {"player.tollgate.paid": ("toll", "pay.amount"), "player.use.ferry": ("ferry", "pay.amount"),
               "player.use.train": ("ferry", "pay.amount"), "job.delivered": ("job_pay", "revenue"),
               "job.cancelled": ("cancel", "cancel.penalty"), "player.fined": ("fines", "fine.amount")}
PERIODS = ("today", "week", "month", "all")
DIESEL_EST = 6.40          # $/gal when the refuel price is unknown (EIA average, Sep 2026): the entry says "est."


def _val(ev: dict, key: str):
    for k in (key, key.replace(".", "_"), key.split(".")[-1]):
        v = ev.get(k)
        if isinstance(v, (int, float)):
            return v
    return None


class LedgerMixin:
    # -- data ------------------------------------------------------------------------
    def _ledger_dir(self):
        return self.data_dir / "ledger"

    def _ledger_profile(self, force=False):
        """Load the ledger of the profile being played (checked every 2 minutes)."""
        import time
        now = time.monotonic()
        if not force and now - getattr(self, "_lg_checked", -1e9) < 120:
            return getattr(self, "ledger", None)
        self._lg_checked = now
        try:
            info = active_profile(self.api.ats_dir)
        except OSError:
            info = None
        if not info:
            return getattr(self, "ledger", None)
        lg = getattr(self, "ledger", None)
        if lg is None or lg.profile != info["id"]:
            if lg is not None:
                lg.save(self._ledger_dir())
            lg = Ledger.load(self._ledger_dir(), info["id"], info["name"])
            lg.created = lg.created or info.get("created")
            self.ledger = lg
            if not lg.imported_store:
                store = getattr(probe_dashboard.session, "store", None) or getattr(self, "store", None)
                if store is not None:
                    n = lg.import_store(store.transactions())
                    self._log(f"Ledger: {info['name']} - {n} earlier app charges imported")
            lg.save(self._ledger_dir())
            self._lg_counts = {}
        return lg

    def _ledger_tick(self, d):
        if not self.settings.get("ledger_on"):
            return
        lg = self._ledger_profile()
        session = probe_dashboard.session
        if lg is None or session is None:
            return
        gt = d.get("game.time")
        city = d.get("world.city")
        state = getattr(self.where, "state", None)
        with session._lock:  # noqa: SLF001
            counts = dict(session.event_counts)
            counts["derived_refuel"] = session.counts.get("derived_refuel", 0)
            last = {k: dict(session.last_events.get(k) or {}) for k in list(GAME_EVENTS) + ["derived_refuel"]}
        if session is not getattr(self, "_lg_session", None):
            self._lg_session, self._lg_counts = session, counts       # count from here: no double entries
            return
        changed = False
        # 0.73.73: a trip begins with the job (the summary at its end counts from here)
        if d.get("job.on") and lg.trip_start is None and isinstance(gt, (int, float)):
            lg.trip_start = gt
            changed = True
        trip_end = None
        for key, (cat, field) in GAME_EVENTS.items():
            if counts.get(key, 0) <= self._lg_counts.get(key, 0):
                continue
            ev = last.get(key) or {}
            amt = _val(ev, field)
            eid = f"{key}:{int(gt) if isinstance(gt, (int, float)) else 0}:{counts.get(key)}"
            note = ""
            if key == "player.fined":
                off = str(ev.get("fine.offence") or ev.get("fine_offence") or ev.get("offence") or "")
                note = off
                kind = "CRASH" if off == "crash" else "CONVICTION"
                day = date_for(lg.created, gt)
                rec = lg.add_record(kind, off, day.isoformat() if day else None, city, state,
                                    int(round((amt or 0) * 100)), eid)
                if rec:
                    self._log(f"Driver record: {rec.kind} - {rec.offence} ({city or '?'})")
            elif key == "job.delivered":
                note = f"{ev.get('source.name') or ''} -> {ev.get('target.name') or ''}".strip(" ->")
            if amt and lg.add(Entry(eid, cat, int(round(amt * 100)), gt, None, "", note, "game", city, state)):
                changed = True
            if key in ("job.delivered", "job.cancelled"):
                trip_end = (key, note, _val(ev, "distance.km") or _val(ev, "planned_distance.km"))
        if counts.get("derived_refuel", 0) > self._lg_counts.get("derived_refuel", 0) and not (hasattr(self, "foot_refuel_is_ours") and self.foot_refuel_is_ours()):
            liters = float(last["derived_refuel"].get("refuel.liters") or 0)
            gal = liters / 3.785411784
            if gal > 0 and lg.add(Entry(f"refuel:{int(gt or 0)}:{counts['derived_refuel']}", "fuel",
                                        int(round(gal * DIESEL_EST * 100)), gt, None, "",
                                        f"{gal:.1f} gal (est. ${DIESEL_EST:.2f}/gal)", "game", city, state)):
                changed = True
        self._lg_counts = counts
        if trip_end is not None:
            self._trip_done(lg, gt, *trip_end)
            changed = True
        # the app's own charges once they are settled (charged, or paid by a loyalty card)
        self._lg_store_n = getattr(self, "_lg_store_n", 0) + 1
        if self._lg_store_n % 30 == 0 and getattr(session, "store", None) is not None:
            for tx_id, tx in session.store.transactions().items():
                if tx.get("status") in ("applied", "loyalty"):
                    changed |= bool(lg.from_store(tx_id, tx))
        if changed:
            lg.save(self._ledger_dir())

    def _trip_done(self, lg, gt, key, note, km):
        """0.73.73 (queue: "profit per trip"): at the end of a job, what it earned and cost - a toast + the log."""
        start = lg.trip_start
        lg.trip_start = None
        if not isinstance(start, (int, float)) or not isinstance(gt, (int, float)):
            return
        rec = lg.trip(start, gt, note, km, "delivered" if key == "job.delivered" else "cancelled")
        from .ui_util import dollars
        top = sorted(rec["costs"].items(), key=lambda kv: -kv[1])[:3]
        costs = ", ".join(f"{str(c).replace('_', ' ')} {dollars(v)}" for c, v in top if v)
        per = f" · ${rec['per_mile']:.2f}/mi" if rec.get("per_mile") is not None else ""
        text = self.t("trip_text", e=dollars(rec["earned"]), s=dollars(rec["spent"]), n=dollars(rec["net"]),
                      c=costs or "-", p=per)
        self._log(f"Trip {rec['outcome']}: {note or '-'} - earned {dollars(rec['earned'])}, spent {dollars(rec['spent'])}, "
                  f"net {dollars(rec['net'])}{per}")
        if self.settings.get("trip_summary") is not False:
            self._toast(text, "money", "money", self.t("trip_title"), "good" if rec["net"] >= 0 else "bad")

    def _ledger_bonus(self, key, cents, note):
        lg = self._ledger_profile()
        if lg is not None and lg.add(Entry("bonus:" + key, "bonus", int(cents), getattr(self, "_loy_time", None),
                                           None, "", note, "app")):
            lg.save(self._ledger_dir())

    # -- the tab ----------------------------------------------------------------------

    def _ledger_today(self, lg):
        return date_for(lg.created, getattr(self, "_loy_time", None) or self.settings.get("last_game_time"))
