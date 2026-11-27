"""Fleet F1, the app side (fleet_snapshot.py): every 20 s, is there a newer save in the active profile? Read it in the
background -> self._fleet (the one snapshot the Fleet page and the in-game overlay draw). Read-only."""
from __future__ import annotations

import threading
import time
from pathlib import Path


class FleetMixin:
    def _fleet_names(self) -> dict:
        if getattr(self, "_fleet_names_c", None) is None:
            names = {}
            try:
                from . import economy_mod as em
                from .fleet_snapshot import names_from_locale
                src = em.Source(Path(em.ATS) / "locale.scs")
                for lang in ("en_us", "en_gb"):
                    text = src.read(f"locale/{lang}/driver_names.sii")
                    if text:
                        names = names_from_locale(text)
                        break
            except Exception as e:  # noqa: BLE001 - no names: the drivers show their ids
                self._log(f"Fleet: driver names not read ({type(e).__name__}: {e})")
            self._fleet_names_c = names
        return self._fleet_names_c

    def _fleet_tick(self):
        """Every 20 s (Tk thread): a newer game.sii -> read it off the UI thread."""
        try:
            self.root.after(20000, self._fleet_tick)
        except Exception:  # noqa: BLE001 - tests without Tk
            pass
        if getattr(self, "_fleet_busy", False):
            return
        try:
            from . import profile_config as pc
            from .fleet_snapshot import newest_save
            profs = pc.profiles(self.api.ats_dir)
            save = newest_save(Path(profs[0]["path"])) if profs else None
        except Exception as e:  # noqa: BLE001
            self._fleet_err = f"{type(e).__name__}: {e}"
            return
        if save is None:
            self._fleet_err = "No save in the active profile yet."
            return
        try:
            mt = save.stat().st_mtime
        except OSError:
            return
        if getattr(self, "_fleet_src", None) == (str(save), mt):
            return
        self._fleet_busy = True
        names = self._fleet_names()

        def work():
            try:
                from .fleet_snapshot import read
                snap = read(save, names)
                snap["profile"] = profs[0].get("name")
                from .fleet_history import FleetHistory, enrich
                hist = FleetHistory(Path(self.data_dir) / "fleet" / f"{profs[0].get('hex') or 'profile'}.json")
                if hist.merge(snap):
                    hist.save()
                enrich(snap, hist)
                if hasattr(self, "_ins_value"):
                    try:
                        snap["insured"] = self._ins_value(snap)        # 0.74.14: the premium's insured value
                    except Exception as e:  # noqa: BLE001 - no prices: the Settings value is used
                        self._log(f"Insurance: value not estimated ({type(e).__name__}: {e})")
                self._fleet_notify(snap.get("alerts") or [])
                snap["read_at"] = time.time()
                self._fleet, self._fleet_err, self._fleet_src = snap, None, (str(save), mt)
                self._log(f"Fleet: read {save.parent.name} - {len(snap['drivers'])} driver(s), {len(snap['trucks'])} "
                          f"truck(s), {len(snap['garages'])} garage(s)")
            except Exception as e:  # noqa: BLE001 - a half-written save: the next tick tries again
                from .fleet_snapshot import BinarySave
                if isinstance(e, BinarySave):
                    self._fleet_err = self._text_saves()
                    self._fleet_src = (str(save), mt)          # not this file again: the next (text) save is read
                else:
                    self._fleet_err = f"{type(e).__name__}: {e}"
            finally:
                self._fleet_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _fleet_notify(self, alerts: list):
        """A new urgent alert -> one phone / app note (each alert once a game day)."""
        seen = getattr(self, "_fleet_seen_alerts", set())
        now = set()
        for a in alerts:
            if a["level"] == "info":
                continue
            key = f"{a['who']}|{a['text']}"
            now.add(key)
            if key not in seen and hasattr(self, "_toast"):
                try:
                    self.root.after(0, lambda a=a: self._toast(f"{a['who']} {a['text']} {a['fix']}", "road",
                                                               "warn", "FLEET", "warn"))
                except Exception:  # noqa: BLE001 - tests without Tk
                    pass
        self._fleet_seen_alerts = now

    def _text_saves(self) -> str:
        """0.74.12: the save is binary - switch the game to text saves (ATS closed) and say what happens next."""
        from . import save_format, updater
        ats = self.api.ats_dir
        try:
            if save_format.current(ats) == save_format.TEXT:
                return ("ATS is set to text saves now - the next save it writes (F6, an autosave or quitting) "
                        "shows your fleet here.")
            if updater.ats_running():
                return ("Your saves are in the game's binary format, which Trucker Life cannot read. Close ATS once: "
                        "the app switches it to text saves (g_save_format 2), then your next save shows here.")
            files = save_format.ensure_text(ats)
            self._log(f"Text saves: g_save_format 2 set in {', '.join(files) or 'nothing'} (a backup is next to each)")
            return ("Done: ATS now writes text saves (g_save_format 2, a backup of config.cfg was kept). Start the game "
                    "and save once (F6) - your fleet shows here.")
        except OSError as e:
            return f"Could not switch ATS to text saves: {e}"

    def fleet_view(self) -> dict:
        """/api/fleet: the snapshot (or why there is none)."""
        snap = getattr(self, "_fleet", None)
        if snap is None:
            return {"error": getattr(self, "_fleet_err", None) or "Reading the fleet from your newest save..."}
        return snap

    # -- 0.74.11: Fleet in game (probe 0.8.61 fleet.hpp) - the same snapshot, drawn over the game -------------------
    def _fleet_toggle(self):
        if getattr(self, "_fleet_open", False):
            self._fleet_close()
            return
        from . import probe_dashboard
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            return
        snap = getattr(self, "_fleet", None) or {}
        pause = self.settings.get("fleet_pause") is not False and not probe_dashboard.multiplayer()
        send = probe_dashboard.send_command
        clean = lambda v: str("" if v is None else v).replace("|", "/").replace("\t", " ")   # noqa: E731
        money = lambda v: "N/A" if v is None else ("-$" if v < 0 else "$") + f"{abs(round(v)):,}"  # noqa: E731
        per_mile = lambda v: "N/A" if v is None else ("-$" if v < 0 else "$") + f"{abs(v):.2f}"   # noqa: E731
        miles = lambda km: f"{round((km or 0) / 1.609344):,}"                                    # noqa: E731
        when = time.strftime("%H:%M", time.localtime(snap["save_mtime"])) if snap.get("save_mtime") else ""
        sub = (f"{snap.get('profile') or ''} - HQ {snap.get('hq') or '-'} - from {snap.get('save') or '-'} {when} - read-only"
               if snap else (getattr(self, "_fleet_err", None) or "Reading the fleet from your newest save..."))
        key = str(self.settings.get("fleet_key") or "g").upper()
        send("FLEET text " + "\t".join(clean(x) for x in (
            "MY FLEET  (Trucker Life)", sub, "Bank " + money(snap.get("money")) if snap else "",
            (f"NEEDS YOU ({len(snap['alerts'])}): {snap['alerts'][0]['who']} {snap['alerts'][0]['text']} {snap['alerts'][0]['fix']}"
             if snap.get("alerts") else
             "Hire, dismiss, relocate and train in the game's Company menu - Trucker Life reads it from the next save."),
            f"Close ({key})", "1" if pause else "0")))
        from .fleet_snapshot import SKILLS
        drivers = snap.get("drivers") or []
        wk = lambda d: (d.get("hist") or {}).get("7") or d["log"]                          # noqa: E731 - the last 7 days
        send("FLEET drivers " + "\t".join(
            "|".join(clean(x) for x in (d["id"], d["name"], d.get("truck") or "-", d.get("garage") or "-",
                                        f"{d['xp']:,}" if isinstance(d.get("xp"), int) else "-", miles(wk(d)["distance_km"]),
                                        per_mile(wk(d)["per_mile"]), money(wk(d).get("profit")), int(bool(d.get("player"))),
                                        ",".join(str(int(d["skills"].get(k) or 0)) for k in SKILLS),
                                        (d.get("policy") or "-").replace("_", " ")))
            for d in drivers))
        send("FLEET days " + "\t".join(
            "|".join(clean(x) for x in (d["id"], r.get("day") if r.get("day") is not None else "-", miles(r["distance_km"]),
                                        money(r["revenue"]), money(r["wage"]), money(r["fuel"]), money(r["maintenance"])))
            for d in drivers for r in (d.get("days") or [])[-12:]))
        send("FLEET garages " + "\t".join(
            "|".join(clean(x) for x in (g["city"], g["trucks"], g["drivers"], money((g.get("log") or {}).get("per_day")),
                                        round((g.get("productivity") or 0) * 100)))
            for g in snap.get("garages") or []))
        self._fleet_seen = self._fleet_last().get("seq")              # a Close from before does not count again
        send("FLEET open")
        self._fleet_open = True
        self._log("Fleet: in-game window open" + (" (game paused)" if pause else ""))

    def _fleet_close(self):
        from . import probe_dashboard
        self._fleet_open = False
        probe_dashboard.send_command("FLEET close")
        self._log("Fleet: in-game window closed")

    def _fleet_last(self) -> dict:
        from . import probe_dashboard
        session = probe_dashboard.session
        if session is None:
            return {}
        with session._lock:  # noqa: SLF001
            return dict(session.last_events.get("spf.fleet") or {})

    def _fleet_poll(self):
        """From the key loop while open: the window's own Close button (the event "fleet")."""
        ev = self._fleet_last()
        if ev.get("close") and ev.get("seq") != getattr(self, "_fleet_seen", None):
            self._fleet_seen = ev.get("seq")
            self._fleet_open = False
            self._log("Fleet: closed in game")
