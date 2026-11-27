"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of the auto-generated game mods (free addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from tkinter import ttk
import threading

from .mod_bundle import part as _mb_part
import tkinter as tk

from . import settings_store


class GamemodsActionsMixin:
    ACTION_HANDLERS = ((1050, '_act_gamemods_1050'), (1052, '_act_gamemods_1052'), (1054, '_act_gamemods_1054'), (1058, '_act_gamemods_1058'),)

    APPLY = {"park_mod": "_apply_park_mod", "traffic_mod": "_apply_traffic_mod"}

    def _apply_park_mod(self, f, key, v):
        if getattr(self, "parking", None) is not None:   # the truck stops' parking: Hours & Logbook's
            self._parking_mod_sync(remove=not self.settings.get("park_mod"))

    def _apply_traffic_mod(self, f, key, v):
        if hasattr(self, "traffic") and hasattr(self, "_traffic_reset"):   # Law & Road's traffic
            self._traffic_reset()
        self._later("traffic_mod", 3000, self._traffic_mod_sync)

    def _act_gamemods_1050(self, fid, action, arg):
        if not (action == "rstop_apply"):
            return False
        self._mod_apply(fid, "rstop")
        return True

    def _act_gamemods_1052(self, fid, action, arg):
        if not (action == "seat_apply"):
            return False
        self._mod_apply(fid, "seat")
        return True

    def _act_gamemods_1054(self, fid, action, arg):
        if not (action in ("rain_apply", "rain_remove", "light_apply", "light_remove")):
            return False
        self._mod_apply(fid, action)
        return True

    def _act_gamemods_1058(self, fid, action, arg):
        if not (action in ("cargo_build", "cargo_remove")):
            return False
        self._cargo_action(action)
        return True

    def _sky_light(self):
        """The light part's dials for the Skies addon's bad.sii (sky_ui.skies_build)."""
        from . import light_mod as lmod
        s = self.settings
        custom = {k: s.get("light_" + k) for k in ("exposure", "sat", "contrast", "ambient", "sun")}
        return lmod.patcher(lmod.params(s.get("light_preset") or "real", custom))

    def _mod_apply(self, fid, what):
        """The Apply / Remove buttons of the generated mods (ATS closed)."""
        s = self.settings

        def job():
            from . import updater
            if updater.ats_running():
                raise RuntimeError(self.t("web_ats_running"))
            if what == "lights":
                from . import lights_mod as lm
                return lm.apply(float(s.get("lights_factor") or lm.DEFAULT_FACTOR) if s.get("lights_mod") else 1.0)
            if what == "rstop":
                from . import stop_mod as stm
                return stm.apply(s.get("rstop_preset") or "game", s.get("rstop_custom"))
            if what == "seat":
                from . import seat_mod as sm
                return sm.apply(s.get("seat_preset") or "game", s.get("seat_custom"))
            if what == "rain_apply":
                from . import weather_mod as wm
                return wm.apply(int(s.get("rain_glass") or 300), s.get("rain_spray") is not False,
                                spray_pct=int(s.get("rain_spray_pct") or 250))
            if what == "rain_remove":
                from . import weather_mod as wm
                return None, {"removed": wm.remove()}
            if what == "light_apply":                          # 0.74.23: the light (light_mod.py)
                from . import light_mod as lmod
                custom = {k: s.get("light_" + k) for k in ("exposure", "sat", "contrast", "ambient", "sun")}
                return lmod.apply(s.get("light_preset") or "real", custom, skies_on=s.get("sky_on") is not False)
            if what == "light_remove":
                from . import light_mod as lmod
                return None, {"removed": lmod.remove()}
            if what == "smoke_build":                          # 0.74.23.9: the engine smoke part (smoke_mod.py)
                from . import smoke_mod
                if not hasattr(self, "_smoke_cfg"):
                    raise RuntimeError("the engine smoke is not in this app")
                cfg = self._smoke_cfg()                        # the engine smoke's own dials (engine_smoke.py, lab)
                return smoke_mod.apply({"density": cfg["density"] / 100.0, "size": cfg["size"] / 100.0, "rise": cfg["rise"] / 100.0})
            if what == "smoke_remove":
                from . import smoke_mod
                return None, {"removed": smoke_mod.remove()}
            raise ValueError(what)

        def done(res, exc):
            if exc:
                self.feature_status(fid, self.t("phys_fail", e=exc))
                return
            out, rep = res
            if out is None:
                text = self.t("web_removed")
                if what == "light_remove":                     # 0.74.23.41 (an audit): the skies' bad.sii held
                    if s.get("mod_light"):                     # the light too - rebuilt without it
                        s.set("mod_light", False)
                    if s.get("sky_on") is not False and hasattr(self, "skies_build"):   # the Skies addon
                        self.skies_build(manual=True)
            elif what == "rain_apply":
                text = self.t("rain_done", p=out, g=rep["glass_pct"], n=rep["spray_files"])
            elif what == "light_apply":
                noon = (rep.get("files") or {}).get("def/climate/default/nice.sii") or {}
                noon = noon.get("noon") if isinstance(noon, dict) else {}
                text = self.t("light_done", p=out, k=rep.get("preset", ""), g=(noon or {}).get("target_gray", "?"),
                              a=(noon or {}).get("ambient", "?"))
                if rep.get("skies_on") and hasattr(self, "skies_build"):
                    text += " " + self.t("light_skies")
                    self.skies_build(manual=True)              # the skies own bad.sii: rebuilt with the same light
            elif what == "smoke_build":
                text = self.t("es_done", p=out) if rep.get("ok") else str(rep.get("error", "?"))
            elif what == "lights":
                if rep.get("signature"):
                    s.set("lights_game_sig", rep["signature"])
                text = self.t("lights_done", p=out, f=f"{rep['factor']:g}", n=rep["stretched"], k=sum(rep["left"].values()),
                              c=len(rep["files"]))
            else:
                text = self.t("phys_done", p=out, b=rep.get("base", ""),
                              c=", ".join(f"{k}: {v}" for k, v in (rep.get("changed") or {}).items()))
            self.feature_status(fid, text)
            self._log(f"Settings: {what} -> {out or 'removed'}")
        self.feature_status(fid, self.t("econ_working"))
        self._run(job, done)

    def _cargo_action(self, action):
        """Settings > Game mods > New cargo: build (with ATS closed) or remove the cargo part of the one mod."""
        from . import cargo_mod as cm
        s = self.settings

        def work():
            from . import updater
            if updater.ats_running():
                raise RuntimeError(self.t("web_ats_running"))
            if action == "cargo_remove" or not s.get("cargo_mod"):
                return None, {"removed": cm.remove()}
            # pay like the rest of the market: Real Economy's revenue rule, when that addon is here and its part built
            revenue, rescale = self._econ_revenue() if hasattr(self, "_econ_revenue") else (False, None)
            fams = s.get("cargo_families") or None
            return cm.apply(s.get("econ_preset") or "real", revenue, float(s.get("cargo_share") or 30), fams,
                            rescale=rescale)

        def done(res, exc):
            if exc:
                self.feature_status("cargo", self.t("phys_fail", e=exc))
                return
            out, rep = res
            if out is None:
                self.feature_status("cargo", self.t("web_removed"))
            else:
                self.feature_status("cargo", self.t("cargo_done", n=rep["cargo"], l=rep["links"], c=rep["companies"],
                                                    p=rep["share_pct"]))
            self._log(f"Cargo: {out or 'removed'} {rep}")
        self.feature_status("cargo", self.t("econ_working"))
        self._run(work, done)

    def _parking_mod_sync(self, remove=False):
        """0.43: keep zz_trucker_life_parking.scs in line with the switch and the busy slider. Never while ATS runs
        (the game reads the file at start); then it is done at the next app start or slider change."""
        from .host import _touch  # noqa: PLC0415
        self._park_mod_job = None
        if getattr(self, "parking", None) is None:          # Hours & Logbook's truck stops: not here
            return
        on, busy = bool(self.settings.get("park_mod")), int(self.parking.config.busy)

        def show(text):
            lbl = getattr(self, "park_mod_msg", None)
            if lbl is not None:
                try:
                    lbl.configure(text=text)
                except tk.TclError:
                    pass

        def work():
            from . import parking_mod as pk
            from . import updater
            from .mod_sources import only_active, same_content
            if remove or not on:
                if not (_mb_part(pk.MODS, pk.OUT_NAME)).is_file():
                    return "same", None
                if updater.ats_running():
                    return "running", None
                return ("removed" if pk.remove() else None), None
            # 0.46.1: always build from the game + the active mods; rewrite only when the result differs (a new game
            # version, a mod added / removed, the slider, a fixed generator - the 0.43-0.45 files crashed quick jobs)
            text, rep = pk.build(busy)
            if same_content(_mb_part(pk.MODS, pk.OUT_NAME), {pk.PARKED: text}):
                _touch(_mb_part(pk.MODS, pk.OUT_NAME))   # 0.74.23.17: up to date = done (Generate's progress)
                return "same", None
            if updater.ats_running():
                return "running", None
            out = pk.write(text, rep, _mb_part(pk.MODS, pk.OUT_NAME))
            return "built", (out, rep, only_active(rep["base"].split(" + ")[1:]))   # the ACTIVE mods merged in

        def done(res, exc):
            if exc:
                show(self.t("park_mod_fail", e=exc)); self._log(f"Parking mod: {exc}"); return
            state, info = res
            if state == "built":
                out, rep, others = info
                show(self.t("park_mod_done", p=out, d=f"{rep['day']:.0%}", n=f"{rep['night']:.0%}")
                     + (" " + self.t("park_mod_others", m=", ".join(others)) if others else ""))
                self._log(f"Parking mod written ({rep['busy']}%: day {rep['day']}, night {rep['night']}, "
                          f"{len(rep['units'])} truck place kinds) from {rep['base']}")
            elif state == "running":
                show(self.t("park_mod_later"))
                self._park_mod_job = self.root.after(300000, self._parking_mod_sync)   # look again in 5 min
            elif state == "removed":
                show(self.t("park_mod_removed")); self._log("Parking mod removed from the mod folder.")
        self._run(work, done)

    def _traffic_mod_sync(self):
        """0.44: keep zz_trucker_life_traffic.scs in line with the switch and the slider (only while ATS is closed)."""
        from .host import _touch  # noqa: PLC0415
        self._traffic_mod_job = None
        g = self.settings.get
        cap, reck, spread = int(g("traffic_max") or 250), int(g("traffic_reckless") or 0), int(g("traffic_spread") or 0)
        shape = (g("traffic_strength") or "normal") if g("traffic_shape") is not False else None      # 0.64
        if shape and g("traffic_real") is not False:   # 2026-11-10: the real curves own the hours; "How strong" is the
            shape = "normal"                           # old schedule's only (strong made the trucks' steps steeper)
        reach = int(g("traffic_reach") or 100)
        want = f"{cap}/r{reck}/s{spread}/h{shape}/d{reach}" if g("traffic_mod") else None

        def show(text):
            lbl = getattr(self, "traffic_mod_msg", None)
            if lbl is not None:
                try:
                    lbl.configure(text=text)
                except tk.TclError:
                    pass

        def work():
            from . import traffic_mod as tm
            from . import updater
            from .mod_sources import only_active, same_content
            if want is None:
                if not (_mb_part(tm.MODS, tm.OUT_NAME)).is_file():
                    return "same", None
                if updater.ats_running():
                    return "running", None
                return ("removed" if tm.remove() else None), None
            files, rep = tm.build(cap, reckless=reck, spread=spread, shape=shape, reach=reach)   # 0.46.1: game + active mods
            if same_content(_mb_part(tm.MODS, tm.OUT_NAME), files):
                _touch(_mb_part(tm.MODS, tm.OUT_NAME))   # 0.74.23.17: up to date = done (Generate's progress)
                return "same", None
            if updater.ats_running():
                return "running", None
            # 0.46.2: no second scan of every mod (it took minutes on a test PC, the game was started meanwhile
            # and the old, crashing file stayed); the merge already says which mods it took in
            return "built", (tm.write(files, rep, _mb_part(tm.MODS, tm.OUT_NAME)), rep,
                              only_active(rep["base"].split(" / ")[1].split(" + ")[1:]))

        def done(res, exc):
            if exc:
                show(self.t("park_mod_fail", e=exc)); self._log(f"Traffic mod: {exc}"); return
            state, info = res
            if state == "built":
                out, rep, others = info
                show(self.t("tmod_done", p=out, n=rep["max"], r=len(rep["rules"]))
                     + (" " + self.t("park_mod_others", m=", ".join(others)) if others else ""))
                self._log(f"Traffic mod written: up to {rep['max']} AI vehicles (game {rep['old_max']}), "
                          f"{len(rep['rules'])} spawn rules scaled, drivers {rep['drivers']}, from {rep['base']}")
            elif state == "running":
                show(self.t("park_mod_later"))
                self._traffic_mod_job = self.root.after(300000, self._traffic_mod_sync)
            elif state == "removed":
                show(self.t("park_mod_removed")); self._log("Traffic mod removed from the mod folder.")
        self._run(work, done)

    def _mods_stale(self):
        """(built for, game now) when the generated mods were made on another game version, else None."""
        from .edition import edition
        if edition() == "base":                          # 0.74.26: Base builds / touches none of our mods
            return None
        from . import mod_bundle as mb
        s = self.settings
        ver = mb.game_version()
        if not ver:
            return None
        last = s.get("mods_game_version")
        if last is None:
            # first run with this check: which game the parts were made on is not known for sure (a merge after an
            # update stamps the bundle with the NEW version while older parts stay inside) - with any part there,
            # rebuild once; nothing built: just remember the version
            if not any(mb.parts_dir().glob("*.scs")) and not (mb.MODS / mb.BUNDLE).is_file():
                s.set("mods_game_version", ver)
                return None
            last = mb.built_for() or "?"
            if last == ver:
                last = f"{ver} (older parts)"
        return None if last == ver else (last, ver)

    def _mods_rebuild_click(self):
        """0.74.9.3 (the maintainer: "Rebuild does nothing" - the banner stayed on Rebuilding...): say at once that it works,
        run it a moment later (the page gets the message first), log any error onto the banner, then tell when done."""
        import time as _time
        m = dict(getattr(self, "_web_mods", None) or {})
        self._log("Old mods banner: Rebuild now pressed")
        self._web_mods = {**m, "msg": "Starting the rebuild...", "busy": True}
        self._web_feed(force=True)

        def run():
            try:
                msg = self._mods_rebuild()
            except Exception as e:  # noqa: BLE001 - shown on the banner, never silent
                import traceback
                self._log("Old mods rebuild failed: " + traceback.format_exc())
                self._web_mods = {**m, "msg": f"Rebuild failed: {type(e).__name__}: {e}"}
                self._web_feed(force=True)
                return
            if not msg:                                                        # they match the game already
                self._web_mods = None
            elif getattr(self, "_web_mods", None) is not None:                # not started (ATS running, a locked file)
                self._web_mods = {**m, "msg": msg}
            else:
                self._web_mods = {**m, "msg": "Rebuilding your mods for ATS " + str(m.get("to", "")) +
                                  " - keep ATS closed (about a minute).", "busy": True}
                watch["start"] = _time.monotonic()
                self.root.after(10000, done)
            self._web_feed(force=True)

        watch = {}

        def expected() -> list[str]:
            from . import our_mods as om
            return [f for _pid, f, key, _c in om.PARTS if f and self.settings.get(key)]

        def done():
            """0.74.15.2 (the maintainer's "Done: 1 mod part(s)" - the parts build one after another, the used fleet takes
            minutes): follow every ticked part every 10 s until all are back (or 6 minutes), then say so."""
            from . import mod_bundle as mb
            want = expected()
            try:
                have = {p.name for p in mb.parts_dir().glob("*.scs")}
            except OSError:
                have = set()
            ready = [f for f in want if f in have]
            waited = _time.monotonic() - watch.get("start", _time.monotonic())
            to = m.get("to", "")
            if len(ready) < len(want) and waited < 360:
                self._web_mods = {**m, "msg": f"Rebuilding for ATS {to}: {len(ready)} of {len(want)} parts ready - "
                                              "keep ATS closed.", "busy": True}
                self._web_feed(force=True)
                self.root.after(10000, done)
                return
            late = [f.replace("zz_trucker_life_", "").replace(".scs", "") for f in want if f not in have]
            self._log(f"Old mods rebuild: {len(ready)} of {len(want)} parts after {int(waited)} s"
                      + (f" - still missing: {', '.join(late)}" if late else ""))
            msg = (f"Done: all {len(want)} parts rebuilt for ATS {to}." if not late else
                   f"{len(ready)} of {len(want)} parts rebuilt; still building or failed: {', '.join(late)} - "
                   "Settings > Mods & game files shows each one.")
            self._web_mods = {**m, "msg": msg, "done": True, "ok": not late}
            self._web_feed(force=True)
            self.root.after(20000, lambda: setattr(self, "_web_mods", None) or self._web_feed(force=True))
        self.root.after(150, run)

    def _mods_rebuild(self) -> str:
        """The banner's Rebuild now: old parts out, all built again with the same settings. ATS must be closed."""
        from . import mod_bundle as mb
        from . import updater
        s = self.settings
        st = self._mods_stale()
        if not st:
            self._web_mods = None
            return ""
        last, ver = st
        if updater.ats_running():
            return self.t("web_ats_running")
        gone = []
        for f in list(mb.parts_dir().glob("*.scs")) + [mb.MODS / mb.BUNDLE]:
            try:
                if f.is_file():
                    f.unlink()
                    gone.append(f.name)
            except OSError as e:
                self._log(f"Game updated: could not delete {f.name} ({e}) - not rebuilt")
                return str(e)
        s.set("mods_game_version", ver)
        self._web_mods = None
        self._toast(self.t("gamever_changed", a=last, b=ver), "road", "warn", self.t("gamever_title"), "warn")
        self._log(f"Game updated {last} -> {ver}: old generated mods deleted ({', '.join(gone) or 'none'}), "
                  f"building them again with the same settings")
        self._bundle_build()
        return self.t("gamever_changed", a=last, b=ver)

    # -- plumbing -----------------------------------------------------------
    def _mod_conflicts_label(self, parent, scan, key):
        """Archive inventories are slow: never scan synchronously while building Settings."""
        msg = ttk.Label(parent, text=self.t("mod_scan_pending"), style="CardMuted.TLabel",
                        wraplength=900, justify="left")
        msg.pack(anchor="w", pady=(4, 0))
        if not hasattr(self, "_mod_scan_lock"):
            self._mod_scan_lock = threading.Lock()

        def work():
            # Avoid three CPU-heavy ZIP inventories competing during first paint.
            with self._mod_scan_lock:
                from .mod_sources import only_active
                return only_active(scan())          # 0.64.1: only mods that are on

        def done(found, exc):
            if not msg.winfo_exists():  # Settings may have been rebuilt while the scan ran.
                return
            if exc:
                msg.configure(text=self.t("mod_scan_failed"))
            elif found:
                msg.configure(text=self.t(key, m=", ".join(found)))
            else:
                msg.pack_forget()

        def start():
            if msg.winfo_exists():
                self._run(work, done)  # Results are delivered on Tk's thread by _drain_jobs.
        self.root.after(1000, start)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings stores (the seat and rest-stop mods' custom values, the cargo
# families)
def _seat(a):
    from . import seat_mod as sm
    return sm.values_for("custom", a.settings.get("seat_custom")), dict(sm.PRESETS["air"]), "seat_custom"


def _rstop(a):
    from . import stop_mod as stm
    return stm.values_for("custom", a.settings.get("rstop_custom")), dict(stm.PRESETS["rolling"]), "rstop_custom"


def _cargo_default_list():
    from .cargo_mod import families
    return [k for k, _n in families()]


settings_store.dict_store("seat", _seat)
settings_store.dict_store("rstop", _rstop)
settings_store.list_store("cargo_families", _cargo_default_list)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .our_mods import PARTS as OUR_MODS
    from .settings_schema import B, C, Feature, N
    from . import seat_mod as sm
    from . import stop_mod as stm
    return [
        (42, Feature("park_mod", "driver", "park_mod_title", "park_mod_hint", on="s.park_mod", apply="park_mod", mod=True, status=True)),
        (64, Feature("traffic_mod", "roads", "tmod_title", "tmod_hint", on="s.traffic_mod",
                fields=(B("s.traffic_shape", "tmod_shape"), N("s.traffic_max", "tmod_max", 50, 500, 10),
                        N("s.traffic_reach", "tmod_reach", 100, 200, 10, "%"), N("s.traffic_reckless", "tmod_reckless", 0, 100, 5),
                        N("s.traffic_spread", "tmod_spread", 0, 100, 5)),
                apply="traffic_mod", mod=True, status=True)),
        (68, Feature("rstop", "roads", "rstop_title", "rstop_hint",
                fields=(C("s.rstop_preset", "rstop_title", ("game", "rolling", "custom"), "rstop_"),)
                + tuple(N("rstop." + k, "rstop_f_" + k, stm.LIMITS[k][0], stm.LIMITS[k][1], 0.1) for k in stm.KEYS),
                actions=(("rstop_apply", "seat_apply"),), mod=True, status=True)),
        (75, Feature("rain_mod", "weather", "rain_title", "rain_hint",
                fields=(N("s.rain_glass", "rain_glass", 100, 400, 10, "%"), B("s.rain_spray", "rain_spray"),
                        N("s.rain_spray_pct", "rain_spray_pct", 100, 400, 10, "%")),
                actions=(("rain_apply", "rain_apply"), ("rain_remove", "rain_remove")), mod=True, status=True,
                tags=("windshield", "spray"))),
        (93, Feature("seat", "cab", "seat_card", "seat_hint",
                fields=(C("s.seat_preset", "seat_card", ("game", "air", "custom"), "seat_"),)
                + tuple(N("seat." + k, "seat_f_" + k, sm.LIMITS[k][0], sm.LIMITS[k][1], 0.01) for k in sm.KEYS),
                actions=(("seat_apply", "seat_apply"),), mod=True, status=True)),
        (101, Feature("bundle", "mods", "bundle_title", "bundle_hint",
                fields=tuple(B("s." + key, "om_c_" + pid) for pid, _f, key, _card in OUR_MODS),
                actions=(("bundle_build", "bundle_build"), ("bundle_status", "om_refresh")),
                mod=True, status=True, tags=("build", "generate", "scs", "mod manager", "our mods"))),
        (103, Feature("cargo", "mods", "cargo_title", "cargo_hint", on="s.cargo_mod",
                fields=(N("s.cargo_share", "cargo_share", 5, 60, 5, "%"),)
                + tuple(B("in.cargo_families." + k, "@" + n) for k, n in _cargo_families()),
                actions=(("cargo_build", "cargo_build"), ("cargo_remove", "cargo_remove")), mod=True, status=True,
                tags=("freight", "loads", "goods", "market"))),
    ]


def _cargo_families():
    try:
        from .cargo_mod import families
        return families()
    except Exception:  # noqa: BLE001 - no catalog: no family switches
        return []
