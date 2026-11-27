"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of the debug tools (testers only - never in Base) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

import sys

from pathlib import Path
from .settings_store import probe_dashboard_lock


class DebugActionsMixin:
    ACTION_HANDLERS = ((924, '_act_debug_924'), (927, '_act_debug_927'), (967, '_act_debug_967'), (1026, '_act_debug_1026'), (1097, '_act_debug_1097'), (1101, '_act_debug_1101'), (1126, '_act_debug_1126'), (1135, '_act_debug_1135'), (1143, '_act_debug_1143'), (1145, '_act_debug_1145'), (1167, '_act_debug_1167'), (1169, '_act_debug_1169'), (1175, '_act_debug_1175'), (1189, '_act_debug_1189'), (1221, '_act_debug_1221'), (1223, '_act_debug_1223'), (1235, '_act_debug_1235'), (1236, '_act_debug_wind'), (1259, '_act_debug_1259'), (1281, '_act_debug_1281'),)

    def _act_debug_924(self, fid, action, arg):
        if not (action == "base_try"):
            return False
        self._base_try(fid)
        return True

    def _act_debug_927(self, fid, action, arg):
        if not (action == "devtools"):
            return False
        self.feature_status(fid, self._devtools_open())
        return True

    def _act_debug_967(self, fid, action, arg):
        if not (action.startswith("dt_")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        status(self._dbg_trigger(action[3:]))
        return True

    def _act_debug_1026(self, fid, action, arg):
        if not (action in ("dbg_needs", "dbg_cond", "dbg_stock", "dbg_tacho")):
            return False
        getattr(self, {"dbg_needs": "_dbg_reset_needs", "dbg_cond": "_dbg_reset_condition",
                       "dbg_stock": "_dbg_restock", "dbg_tacho": "_dbg_reset_tacho"}[action])()
        return True

    def _act_debug_1097(self, fid, action, arg):
        if not (action == "rinv_capture"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        ok = probe_dashboard.send_command("RINV capture")
        status(self.t("rinv_sent") if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1101(self, fid, action, arg):
        if not (action in ("post_debug", "post_on", "post_off", "post_status", "post_lut_apply")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        lut = str(s.get("post_lut") or "").strip().strip('"')
        try:
            lut_mix = max(0, min(100, int(s.get("post_lut_mix") if s.get("post_lut_mix") is not None else 100))) / 100
        except (TypeError, ValueError):
            lut_mix = 1.0
        # 0.74.23.3 / probe 0.8.80: the .cube LUT rides along with "on" (the probe keeps it until "lut off")
        lut_cmds = ([f"POST lut {lut}", f"POST set lut_mix={lut_mix:.2f}"] if lut else ["POST lut off"])
        # 0.74.23.4 / probe 0.8.81: the camera mode rides along too (mode, log curve, exposure, the game's auto
        # exposure under it, the bloom amount); ev is kept in tenths of a stop
        mode = "camera" if str(s.get("post_mode") or "grade") == "camera" else "grade"
        log = str(s.get("post_log") or "slog3")
        log = log if log in ("none", "slog3", "logc3", "logc4", "vlog") else "slog3"
        try:
            ev = max(-40, min(40, int(s.get("post_ev") or 0))) / 10
            bloom = max(0, min(300, int(s.get("post_bloom") if s.get("post_bloom") is not None else 100))) / 100
        except (TypeError, ValueError):
            ev, bloom = 0.0, 1.0
        auto = 1 if s.get("post_auto", True) else 0
        lut_cmds += [f"POST mode {mode}", f"POST set log={log} ev={ev:.2f} auto={auto} bloom={bloom:.2f}"]
        cmds = {"post_debug": lut_cmds + ["POST debug 1", "POST on"], "post_on": lut_cmds + ["POST debug 0", "POST on"],
                "post_lut_apply": lut_cmds + ["POST on"], "post_off": ["POST off"], "post_status": ["POST status"]}[action]
        ok = all(probe_dashboard.send_command(c) for c in cmds)
        status(self.t("post_sent", c=" / ".join(cmds)) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1126(self, fid, action, arg):
        if not (action in ("sky_info", "sky_box", "sky_var")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        n = int(s.get("sky_test_n") or 0)
        cmd = {"sky_info": "SKY info", "sky_box": f"SKY box {n}", "sky_var": f"SKY var {min(31, n)}"}[action]
        ok = probe_dashboard.send_command(cmd)
        status(self.t("sky_sent", c=cmd) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1135(self, fid, action, arg):
        if not (action in ("dtruck_read", "dtruck_fuel", "dtruck_repair", "dtruck_damage")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        status(self._dtruck(action))
        return True

    def _act_debug_1143(self, fid, action, arg):
        if not (action.startswith("dbgw_")):
            return False
        self._dbgw(fid, action)
        return True

    def _act_debug_1145(self, fid, action, arg):
        if not (action.startswith("dwalk_")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        w = action[6:]
        if w.startswith("lock") or w in ("wqinfo", "wqray", "modeshift", "moderaw"):     # 0.74.23.43 / core 0.9.5+
            cmd = {"wqinfo": "WQ info", "wqray": "WQ ray", "modeshift": "WQ mode shifted",
                   "moderaw": "WQ mode raw"}.get(w) or f"WALK camlock {w[4:]}"
            ok = probe_dashboard.send_command(cmd)
            self._log(f"Walk test: {cmd}" + ("" if ok else " (probe not connected)"))
            status(self.t("dwalk_sent", s=cmd) if ok else self.t("sky_no_probe"))
            return True
        if w == "wqlast":
            with probe_dashboard.lock:
                last = (probe_dashboard.state.get("wq_results") or [None])[-1]
            status(self.t("dphys_none") if last is None else str(last)[:700])
            return True
        if w in ("on", "off"):
            ok = probe_dashboard.send_command(f"WALK watch {1 if w == 'on' else 0}")
            status(self.t("dwalk_sent", s=self.t("dwalk_" + w)) if ok else self.t("sky_no_probe"))
        else:
            with probe_dashboard.lock:
                line = probe_dashboard.state.get("walk_line")
            status(line or self.t("dwalk_none"))
        return True

    def _act_debug_1167(self, fid, action, arg):
        if not (action.startswith("dspawn_")):
            return False
        self._dbg_spawn(fid, action[7:])
        return True

    def _act_debug_1169(self, fid, action, arg):
        if not (action in ("dcab_mark", "dcab_forget")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        if action == "dcab_forget":
            status(self.t("dcab_forgot", n=self.kit_marks_forget()))
        else:
            ok = self.kit_mark_ask(str(s.get("dcab_kind") or "fridge"))
            status(self.t("dcab_wait") if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1175(self, fid, action, arg):
        if not (action in ("flat_test_blow", "flat_test_leak", "flat_test_end")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from .flat_tyre import Flat
        if action == "flat_test_end":
            self.flat_end("ended by hand")
        else:
            with probe_dashboard_lock() as d:
                gt = d.get("game.time")
            import random as _rnd
            pct = s.get("flat_trailer_pct")
            trl = "trailer" if _rnd.random() * 100 < float(55 if pct is None else pct) else "truck"
            self.flat_end("a new test")
            self.flat_begin(Flat(trl, "blowout" if action == "flat_test_blow" else "leak",
                                 t0=float(gt) if isinstance(gt, (int, float)) else 0.0, leak_min=3))
        status(self.flat_status())
        return True

    def _act_debug_1189(self, fid, action, arg):
        if not (action.startswith("dtyre_")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        w = action[6:]
        if w == "last":
            with probe_dashboard.lock:
                last = (probe_dashboard.state.get("tyre_results") or [None])[-1]
            status(self.t("dphys_none") if last is None else str(last)[:600])
            return True
        snd = Path(__file__).resolve().parent / "assets" / "sounds" / "cab" / "tyre"
        try:
            ci = max(0, min(23, int(s.get("dtyre_cand") or 0)))
        except (TypeError, ValueError):
            ci = 0
        cmds = {"info": ["TYRE info"], "flat0": ["TYRE flat 0 0.85"], "flat2": ["TYRE flat 2 0.85"],
                "hard": ["TYRE flat 0 0.6"], "restore": ["TYRE restore"], "scan": ["TYRE scan"],
                "cand": ["TYRE restore", f"TYRE cand {ci} 0.6 0"],
                "truck": ["TYRE restore", "TYRE simflat truck 0 0.7"],          # 0.74.25.16: core 0.9.19
                "trailer": ["TYRE restore", "TYRE simflat trailer 0 0.7"],
                # 0.74.25.21 / core 0.9.23: the blowout - the pop at that wheel, the corner down, the thump rolling
                # (its pitch follows the speed: 1 / (2 pi r x 5 thumps a second as recorded), r 0.507 m)
                "blow_trk": ["TYRE restore", "TYRE simflat truck 0 0.75", f"SND play -1.00 -1.80 1.00 1.60 {snd / 'blowout.wav'}",
                             f"SND tyreloop -1.00 -1.80 1.00 1.20 0.0628 {snd / 'flat_loop.wav'}",
                             "FX bias -0.07", "FX drag 0.0300 20.12"],       # 0.74.25.37: pull left + drag (45 mph)
                "blow_trl": ["TYRE restore", "TYRE simflat trailer 0 0.75", f"SND play -1.30 -2.00 -9.50 1.80 {snd / 'blowout.wav'}",
                             f"SND tyreloop -1.30 -2.00 -9.50 1.40 0.0628 {snd / 'flat_loop.wav'}",
                             "FX bias -0.03", "FX drag 0.0240 20.12"],
                "flat_off": ["TYRE restore", "SND tyreloop off", "FX bias 0", "FX drag 0 0"]}[w]
        # 0.74.25.29: the wheel-speed buttons are gone - measured 2026-10-31 (core TYRE wtest): the speeds are an
        # output the physics recomputes, writing them neither pulls nor brakes the truck
        ok = all(probe_dashboard.send_command(c) for c in cmds)
        self._log("Tyre test: " + "; ".join(cmds) + ("" if ok else " (core not connected)"))
        status(self.t("dphys_sent", c="; ".join(cmds)) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1221(self, fid, action, arg):
        if not (action.startswith("dtour_")):
            return False
        self._dtour(fid, action[6:])
        return True

    def _act_debug_1223(self, fid, action, arg):
        if not (action.startswith("dfuel_")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        w = action[6:]
        if w == "last":
            with probe_dashboard.lock:
                last = (probe_dashboard.state.get("fuel_results") or [None])[-1]
            status(self.t("dphys_none") if last is None else str(last)[:600])
            return True
        cmds = {"info": ["FUEL info"], "minus": ["FUEL add -50", "FUEL info"], "plus": ["FUEL add 50", "FUEL info"]}[w]
        ok = all(probe_dashboard.send_command(c) for c in cmds)
        self._log("Fuel test: " + "; ".join(cmds) + ("" if ok else " (core not connected)"))
        status(self.t("dphys_sent", c="; ".join(cmds)) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1235(self, fid, action, arg):
        if not (action.startswith("dphys_")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        w = action[6:]
        if w == "last":
            with probe_dashboard.lock:
                last = (probe_dashboard.state.get("phys_results") or [None])[-1]
            status(self.t("dphys_none") if last is None else str(last)[:600])
            return True
        # strong on purpose (the maintainer: "max - we tweak after"); which way "slip factor" goes is what the test
        # tells, so both: x0.15 and x4
        try:
            pc = max(0, min(23, int(s.get("dphys_cand") or 0)))
        except (TypeError, ValueError):
            pc = 0
        cmds = {"info": ["PHYS info"], "scan": ["PHYS scan"],
                "cand_ice": ["PHYS restore", f"PHYS cand {pc} slip_lateral_factor 0.15", f"PHYS cand {pc} slip_longitudinal_factor 0.15"],
                "cand_brakes": ["PHYS restore", f"PHYS cand {pc} brake_torque_factor 0.25"],
                "ice": ["PHYS set slip_lateral_factor 0.15", "PHYS set slip_longitudinal_factor 0.15"],
                "ice_up": ["PHYS set slip_lateral_factor 4", "PHYS set slip_longitudinal_factor 4"],
                "brakes": ["PHYS set brake_torque_factor 0.25"],
                "restore": ["PHYS restore"]}[w]
        ok = all(probe_dashboard.send_command(c) for c in cmds)
        self._log("Physics test: " + "; ".join(cmds) + ("" if ok else " (probe not connected)"))
        status(self.t("dphys_sent", c="; ".join(cmds)) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_wind(self, fid, action, arg):
        """0.74.26 (the maintainer: "can we change the trees' sway?"): the climate's wind type, live (core WINDTYPE)."""
        if not action.startswith("dwind_"):
            return False
        from . import probe_dashboard
        w = action[6:]
        if w == "last":
            session = probe_dashboard.session
            last = None
            if session is not None:
                with session._lock:  # noqa: SLF001
                    last = session.last_events.get("spf.windtype")
            self.feature_status(fid, self.t("dphys_none") if last is None else str(last)[:900])
            return True
        cmd = "WINDTYPE " + w
        ok = probe_dashboard.send_command(cmd)
        self._log(f"Wind test: {cmd}" + ("" if ok else " (core not connected)"))
        self.feature_status(fid, self.t("dphys_sent", c=cmd) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1259(self, fid, action, arg):
        if not (action.startswith("dsnd_")):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        w = action[5:]
        cmd = {"info": "SND info", "watch_on": "SND watch 1", "watch_off": "SND watch 0"}.get(w)                 or "SND beep " + w.split("_", 1)[1]
        ok = probe_dashboard.send_command(cmd)
        status(self.t("dsnd_sent", c=cmd) if ok else self.t("sky_no_probe"))
        return True

    def _act_debug_1281(self, fid, action, arg):
        if not (action == "test_report"):
            return False
        self.test_report()
        return True

    def _dtruck(self, action: str) -> str:
        """0.74.1: the truck debug card (truck_state.py) on the newest save - single player, fail-closed, backed up."""
        from pathlib import Path

        from . import probe_dashboard, truck_state as ts
        from .save_editor_functional.parser import SaveEditorError
        if probe_dashboard.state.get("connected") and probe_dashboard.multiplayer():
            return self.t("unlock_mp")
        try:
            saves = self.api._saves()                     # newest first
        except Exception:  # noqa: BLE001
            saves = []
        if not saves:
            return self.t("unlock_nosave")
        game = Path(saves[0]["save"])
        s = self.settings
        try:
            if action == "dtruck_read":
                r = ts.read_truck(game)
                v = r["values"]
                fuel = v.get("fuel_relative")
                wear = [float(x) for k, x in v.items() if k != "fuel_relative" and x.replace(".", "", 1).isdigit()]
                return (f"{game.parent.name}: fuel {round(float(fuel) * 100) if fuel else '?'} %, "
                        f"worst wear {round(max(wear) * 100) if wear else 0} % ({r['format']})")
            if action == "dtruck_fuel":
                ts.set_fuel(game, float(s.get("dtruck_fuel") or 0) / 100)
                what = f"Fuel {int(s.get('dtruck_fuel') or 0)} %"
            elif action == "dtruck_repair":
                ts.repair(game)
                what = "Repair"
            else:
                ts.damage(game, float(s.get("dtruck_damage") or 0) / 100)
                what = f"Wear {int(s.get('dtruck_damage') or 0)} %"
        except (SaveEditorError, OSError, ValueError) as e:
            self._log(f"Truck debug: {type(e).__name__}: {e}")
            return str(e)
        self._log(f"Truck debug: {what} -> {game}")
        return self.t("dtruck_done", what=what, save=game.parent.name)

    def _base_try(self, fid: str):
        """Dev Tools > Debug: the latest Base build (NAS updates/base) with a copy of this data folder - this app
        closes, the Base one starts (one app at a time: the core talks to one). Back = start Trucker Life as usual."""
        from . import tiers, updater
        nas = Path(self.settings.get("update_nas_path") or updater.DEFAULT_NAS)
        dst = Path(self.data_dir).parent / "TruckerLifeBase"
        self.feature_status(fid, self.t("base_try_wait"))

        def job():
            return tiers.base_try_prepare(nas, Path(self.data_dir), dst)

        def done(res, exc):
            if exc is not None:
                self.feature_status(fid, self.t("base_try_fail", e=f"{type(exc).__name__}: {exc}"))
                return
            version, app, data = res
            import subprocess
            exe = Path(sys.executable)
            gui = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
            cmd = f'cmd /c ping -n 4 127.0.0.1 >nul & cd /d "{app}" & start "" "{gui}" -m companion.ade --data-dir "{data}" desktop'
            self._log(f"Base test: {version} from {app}, data copy {data}")
            subprocess.Popen(cmd, creationflags=0x00000008 | 0x08000000)
            self.root.after(300, getattr(self, "on_close", None) or self.root.destroy)
        self._run(job, done)

    def _devtools_open(self) -> str:
        """Start the Dev Tools window (devtools/devtools.py) with the same Python as the app."""
        import subprocess
        from . import edition
        if not edition.dev():
            return ""
        exe = Path(sys.executable)
        gui = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
        import os
        env = dict(os.environ)                         # 0.74.25.40: the window sees the app's own modules (pywebview):
        env["PYTHONPATH"] = os.pathsep.join(           # the maintainer's PC - "No module named 'webview'" in the child
            [p for p in sys.path if p and Path(p).is_dir()] + [env.get("PYTHONPATH", "")]).strip(os.pathsep)
        try:
            proc = subprocess.Popen([str(gui), str(edition.DEVTOOLS / "devtools.py"), str(self.data_dir)],
                                    cwd=str(edition.ROOT), env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self._log(f"Dev Tools: not started ({type(e).__name__}: {e})")
            return self.t("devtools_fail", e=f"{type(e).__name__}: {e}")
        self._log(f"Dev Tools: started with {gui.name} (pid {proc.pid})")

        def check():                                   # 0.74.25.39: it closed at once - the reason into the log
            code = proc.poll()
            if code is None:
                return
            tail = ""
            try:
                lines = (Path(self.data_dir) / "devtools.log").read_text(encoding="utf-8").splitlines()
                tail = lines[-1][:400] if lines else ""
            except OSError:
                pass
            self._log(f"Dev Tools: closed at once (exit {code}) {tail}".rstrip())
        if getattr(self, "root", None) is not None:
            self.root.after(5000, check)
        return self.t("devtools_started")

    def _dtour(self, fid: str, what: str):
        """0.74.25.50: Dev Tools > STATION TOUR - one stop per distinct gas station piece (station_tour.py)."""
        from . import probe_dashboard
        from .station_tour import Tour
        tour = getattr(self, "_tour", None)
        if tour is None:
            tour = self._tour = Tour(Path(self.data_dir))
        s = self.settings
        i = tour.clamp(s.get("dtour_i") or 1)
        if what in ("world", "wlast"):            # 0.74.25.51: core 0.9.39 WORLD - the pieces the game holds, live
            if what == "world":
                ok = probe_dashboard.send_command("WORLD near 150")
                self._log("Station tour: WORLD near 150" + ("" if ok else " (core not connected)"))
                self.feature_status(fid, self.t("dphys_sent", c="WORLD near 150") if ok else self.t("sky_no_probe"))
                return
            with probe_dashboard.lock:
                last = (probe_dashboard.state.get("world_results") or [None])[-1]
            self.feature_status(fid, self.t("dphys_none") if last is None else str(last)[:900])
            return
        if what == "last":
            with probe_dashboard.lock:
                lines = list(probe_dashboard.state.get("spawn_lines") or [])
            self.feature_status(fid, " | ".join(lines[-6:]) if lines else self.t("dspawn_none"))
            return
        if what in ("ok", "bad", "skip", "clear"):
            tour.mark(i, "" if what == "clear" else what)
            if what != "clear":
                i = tour.next_open(i)
        elif what in ("next", "prev"):
            i = tour.next_open(i, 1 if what == "next" else -1)
        s.set("dtour_i", i)
        text = tour.describe(i)
        if what == "go":
            cmd = tour.command(i)
            with probe_dashboard.lock:
                probe_dashboard.state["spawn_lines"] = []
            if not cmd or not probe_dashboard.send_command(cmd):
                self.feature_status(fid, self.t("sky_no_probe"))
                return
            self._log(f"Station tour: {cmd} - {text}")
            text = cmd + " - " + text
        self.feature_status(fid, text)

    def _dbg_spawn(self, fid: str, what: str):
        """0.70.2: run the game's "spawn (object) [params]" (objects 'vehicle' / 'event') and show what the game
        answers - its parameters are not documented; this finds them. Single player only."""
        import re
        import time
        from . import probe_dashboard
        if what == "custom":
            args = str(self.settings.get("dbg_spawn") or "").strip()
            if not re.fullmatch(r"(vehicle|event)( [A-Za-z0-9_.\-]{1,64}){0,6}", args):
                self.feature_status(fid, self.t("dspawn_bad"))
                return
        else:
            args = "" if what == "help" else what
        with probe_dashboard.lock:
            probe_dashboard.state["spawn_lines"] = []
        cmd = ("SPAWN " + args).strip()
        if not probe_dashboard.send_command(cmd):
            self.feature_status(fid, self.t("sky_no_probe"))
            return
        self.feature_status(fid, self.t("dspawn_wait", c=cmd))

        def work():
            time.sleep(6)
            with probe_dashboard.lock:
                return list(probe_dashboard.state.get("spawn_lines") or [])

        def done(lines, exc):
            text = " | ".join(lines[-8:]) if lines else self.t("dspawn_none")
            self._log(f"Spawn test '{cmd}': {text}")
            self.feature_status(fid, f"{cmd}: {text}")
        self._run(work, done)

    def _dbgw(self, fid: str, action: str):
        """0.69.12 debug tools: weather, alerts and skies on demand."""
        w = action[5:]
        if w in ("clear", "rain", "storm", "drizzle", "fog", "off"):
            self.dbg_weather(None if w == "off" else w)
            if w == "off":
                self.dbg_sky(None)
        elif w == "tstorm":
            self._alert_test()
        elif w == "tornado":
            self._alert_test_tornado()
        elif w == "goto":
            self._dbg_goto_hour(fid)
            return
        elif w == "alerts_off":
            self.sky_clear_alerts()
            self._tstorm_until = 0
        elif w in ("sky_a", "sky_b", "sky_off"):
            self.dbg_sky(w[-1] if w != "sky_off" else None)
        elif w in ("fade_in", "fade_out"):                # 0.73.6: the funnel appears / goes, step by step
            self.dbg_sky_fade(w == "fade_in")
        elif w in ("watch_on", "watch_off"):          # 0.69.20: let the game run its own weather and log the sky
            from . import probe_dashboard
            self._dbg_handsoff = w == "watch_on"
            if self._dbg_handsoff:
                self.dbg_weather(None)
                self.dbg_sky(None)
            probe_dashboard.send_command(f"SKY watch {1 if self._dbg_handsoff else 0}")
            self._log(f"Debug: sky watch {'on - the game runs its own weather' if self._dbg_handsoff else 'off'}")
        wx = self._dbg_wx_now() or self.t("dbgw_off")
        msg = self.t("dbgw_done", w=wx, s=getattr(self, "_sky_state", "?"))
        if w in ("sky_a", "sky_b", "fade_in", "fade_out", "tornado", "tstorm"):
            off = self.sky_mods_inactive()
            if off:                                       # 0.73.85: the skies mod is built but not enabled in game
                msg += " " + self.t("skies_inactive", m=", ".join(off))
            elif w in ("sky_a", "sky_b"):
                n = max(1, int(self.settings.get("sky_pairs") or 1))
                msg += " " + self.t("skies_pair", k=getattr(self, "_sky_pair", 0) % n + 1, n=n)
        self.feature_status(fid, msg)

    def _dbg_goto_hour(self, fid: str):
        """0.69.17 debug tools: move the game clock forward to the chosen hour (the probe's SKIP, at most 240 min per
        command - the same as the sleep). Only forward: 05:00 -> 12:00 is 7 h; 14:00 -> 12:00 is 22 h. Single player."""
        from . import probe_dashboard
        d = probe_dashboard.telemetry()
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)):
            self.feature_status(fid, self.t("sky_no_probe"))
            return
        hour = max(0, min(23, int(self.settings.get("dbg_hour") or 0)))
        left = int((hour * 60 - gt % 1440) % 1440)
        if left <= 0:
            return
        self._log(f"Debug: clock to {hour:02d}:00 ({left} game minutes)")
        self.feature_status(fid, self.t("dbgw_going", h=f"{hour:02d}:00", m=left))

        def step(rest):
            if rest <= 0:
                return
            n = min(240, rest)
            if probe_dashboard.send_command(f"SKIP {n}"):
                self.root.after(1500, lambda: step(rest - n))
        step(left)

    def _dbg_trigger(self, what: str) -> str:
        """One Debug button: set it off now, past the pauses between scenes. Returns the card's status line."""
        from . import probe_dashboard
        with probe_dashboard.lock:
            d = dict((probe_dashboard.state.get("data") or {}))
        gt = d.get("game.time")
        self._log(f"Debug: trigger {what}")
        scenes = {"speeding": ("speeding_stop", "result_ticket", {"speed": 72, "limit": 55}),
                  "roadside": ("roadside_inspection", "result_ticket", {}), "scale": ("scale_inspection", "result_ok", {}),
                  "hos": ("hos_violation", "result_ticket", {}), "gate_in": ("gate_checkin", None, {}),
                  "gate_out": ("gate_checkout", None, {}), "pretrip_seen": ("pretrip_seen", None, {})}
        if what in scenes or what == "knock":
            self._scene_quiet_until, self._scene_places = 0.0, {}       # past the pauses
            if what == "knock":
                ok = self.knock_now(d, bool(getattr(self, "_sleeping", False)), force=True)
                return self.t("dt_done") if ok or self.settings.get("knock_on") else self.t("dt_off")
            reason, result, kw = scenes[what]
            return self.t("dt_done") if self.scene_play(reason, result, **kw) else self.t("dt_off")
        needs = {"tired": "fatigue", "thirsty": "thirst", "hungry": "hunger", "stiff": "stretch"}
        if what in needs:
            if not self.needs.config.enabled:
                return self.t("dt_off")
            self.needs.level[needs[what]] = 95.0
            return self.t("dt_done")
        if what in ("skip30", "skip120"):
            n = 30 if what == "skip30" else 120
            return self.t("dt_done") if probe_dashboard.send_command(f"SKIP {n}") else self.t("sky_no_probe")
        if what == "sleep":
            self._sleep_start(1)
            return self.t("dt_sleep_note")
        if what == "pretrip":
            self._pretrip_start()
            return self.t("dt_done")
        if what in ("bump", "bump_hard"):
            self.announcer.play(["react_bump_hard" if what == "bump_hard" else "react_bump_rough"], force=True)
            return self.t("dt_done")
        if what in ("ice", "frost"):                    # 0.74.9: Debug > Road & grip - the warning + the driver
            self._toast(self.t("grip_" + what, t=0 if what == "ice" else 2), "road", "warn", self.t("grip_title"), "warn")
            self.announcer.play(["react_" + what], force=True)
            return self.t("dt_done")
        if what in ("slide_l", "slide_r", "gust_l", "gust_r"):
            cfg = self._grip_cfg()
            # 0.74.23.42 (the maintainer: "longer than 1 s - a click in the app pauses the game; and big / max intensity, we
            # tweak after"): the debug test is the probe's maximum, a slide 2.5 s and a gust 6 s; probe 0.9.4 starts
            # it 1 s after the game runs again, so it is never spent while the game is paused
            k = (-1.0 if cfg.invert else 1.0) * (-1.0 if what.endswith("_l") else 1.0)
            peak, secs = (0.5 * k, 2.5) if what.startswith("slide") else (0.45 * k, 6.0)
            if not probe_dashboard.send_command(f"FX steer {peak:.3f} {secs:.2f}"):
                return self.t("sky_no_probe")
            self.announcer.play(["react_slip" if what.startswith("slide") else "react_wind"], force=True)
            return self.t("dt_grip_fx", p=f"{peak:+.3f}", s=secs)
        if what == "grip_info":
            from .road_grip import crosswind
            g = getattr(self, "_grip", None)
            temp = self.temp_now(d) if hasattr(self, "temp_now") else d.get("world.temperature")
            w = self._grip_wind(d) or {}
            lat = crosswind(w.get("gust"), w.get("dir"), d.get("truck.heading"))
            return self.t("dt_grip_info", r=(g.road(gt, temp, d.get("world.rain")) if g and isinstance(gt, (int, float)) else None) or "dry/ok",
                          t=round(temp, 1) if isinstance(temp, (int, float)) else "?", g=w.get("gust", "?"),
                          dr=w.get("dir", "?"), x=round(lat), on="on" if self._grip_cfg().enabled else "off")
        if what == "spare":
            self._spare_apply(self._spare_cfg(), "dbg_tire", "Debug: right steer tire flat", 350)
            return self.spare_status()
        if what == "spare_pay":
            return self.t("spare_paid", n="", c=self.spare_settle("debug"))
        if what == "charge":
            if probe_dashboard.session is None:
                return self.t("sky_no_probe")
            self._ow_expense("misc", 500, "Debug charge", gt)
            return self.t("dt_charge_note")
        if what in ("wait_load", "wait_unload"):
            if not d.get("job.on"):
                return self.t("dt_no_job")
            self._wait_start(d, what == "wait_load")
            return self.t("dt_done")
        return "?"


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N, T
    return [
        (12, Feature("debug", "general", "dbg_card", "dbg_hint",
                fields=(B("s.scope_lab", "scope_lab"),        # 0.74.24: the lab (release_scope) shown again
                        T("s.diag_dir", "diag_dir", wide=True)),   # 0.74.25.5: the zip straight into a folder (a NAS)
                actions=(("base_try", "base_try"), ("diag_export", "export"), ("dbg_needs", "dbg_needs"), ("dbg_cond", "dbg_cond"),
                         ("dbg_stock", "dbg_stock"), ("dbg_tacho", "dbg_tacho")), status=True, debug=True)),
        (13, # 0.69.6: can a chosen sky be forced (tornado warnings)? Results in TruckerLifeCore.log ([sky] lines)
        # 0.69.12: everything the weather / sky features need, on demand (the player: "all we have to test")
        Feature("dbg_wx", "general", "dbgw_title", "dbgw_hint", fields=(N("s.dbg_hour", "dbgw_hour", 0, 23),),
                actions=(("dbgw_goto", "dbgw_goto"), ("dbgw_clear", "dbgw_clear"), ("dbgw_rain", "dbgw_rain"), ("dbgw_storm", "dbgw_storm"), ("dbgw_drizzle", "dbgw_drizzle"), ("dbgw_fog", "dbgw_fog"),
                         ("dbgw_off", "dbgw_off"), ("dbgw_tstorm", "dbgw_tstorm"), ("dbgw_tornado", "dbgw_tornado"),
                         ("dbgw_alerts_off", "dbgw_alerts_off"), ("dbgw_sky_a", "dbgw_sky_a"),
                         ("dbgw_sky_b", "dbgw_sky_b"), ("dbgw_fade_in", "dbgw_fade_in"), ("dbgw_fade_out", "dbgw_fade_out"),                          ("dbgw_watch_on", "dbgw_watch_on"), ("dbgw_watch_off", "dbgw_watch_off"),
                         ("dbgw_sky_off", "dbgw_sky_off"), ("sky_info", "sky_info")),
                status=True, debug=True, tags=("tornado", "rain", "clear", "weather", "alert", "sky"))),
        (14, # 0.70.3: walk-around phase A - where the camera is against the truck (read only)
        # 0.74.1: test the refuel / repair / damage flows (and the loyalty card) without driving to find that state
        Feature("dbg_truck", "general", "dtruck_title", "dtruck_hint",
                fields=(N("s.dtruck_fuel", "dtruck_n_fuel", 0, 100, 5, "%"), N("s.dtruck_damage", "dtruck_n_damage", 0, 100, 5, "%")),
                actions=(("dtruck_read", "dtruck_read"), ("dtruck_fuel", "dtruck_fuel"), ("dtruck_repair", "dtruck_repair"),
                         ("dtruck_damage", "dtruck_damage")), status=True, debug=True,
                tags=("fuel", "wear", "damage", "repair", "loyalty", "test", "save"))),
        (15, Feature("dbg_walk", "general", "dwalk_title", "dwalk_hint",
                actions=(("dwalk_on", "dwalk_on"), ("dwalk_show", "dwalk_show"), ("dwalk_off", "dwalk_off"),
                         # 0.74.23.43 / probe 0.9.5: W1 - one camera writer; W2 - the game's PhysX scene
                         ("dwalk_lock3", "dwalk_lock3"), ("dwalk_lock1", "dwalk_lock1"), ("dwalk_lock0", "dwalk_lock0"),
                         ("dwalk_wqinfo", "dwalk_wqinfo"), ("dwalk_wqray", "dwalk_wqray"), ("dwalk_wqlast", "dwalk_wqlast"),
                         ("dwalk_modeshift", "dwalk_modeshift"), ("dwalk_moderaw", "dwalk_moderaw")),
                status=True, debug=True, tags=("walk", "camera", "pre-trip", "free cam"))),
        (16, # 0.70.2: the game's own "spawn" console command - can the app put something into the world (a tornado)?
        Feature("dbg_spawn", "general", "dspawn_title", "dspawn_hint", fields=(T("s.dbg_spawn", "dspawn_args"),),
                actions=(("dspawn_help", "dspawn_help"), ("dspawn_vehicle", "dspawn_vehicle"),
                         ("dspawn_event", "dspawn_event"), ("dspawn_custom", "dspawn_custom")),
                status=True, debug=True, tags=("spawn", "tornado", "traffic", "road event"))),
        (17, # 0.70.1: the game's sound engine (probe 0.7.9 SND) - before the app's sounds go through the game
        # 0.74.22.2: F0 of the volumetric light plan - one frame of the game's drawing, read only (probe 0.8.77 RINV)
        Feature("dbg_gfx", "general", "dgfx_title", "dgfx_hint",
                fields=(T("s.post_lut", "post_lut", wide=True), N("s.post_lut_mix", "post_lut_mix", 0, 100, 5, "%"),
                        # 0.74.23.4 / probe 0.8.81: the camera mode (F3) - the HDR scene in, a log curve, the LUT as the tonemap
                        C("s.post_mode", "post_mode", ("grade", "camera"), "post_m_"),
                        C("s.post_log", "post_log", ("none", "slog3", "logc3", "logc4", "vlog"), "post_l_"),
                        N("s.post_ev", "post_ev", -40, 40, 5, "x0.1 EV"), B("s.post_auto", "post_auto"),
                        N("s.post_bloom", "post_bloom", 0, 300, 10, "%")),
                # 0.74.23.39 / probe 0.9.2: the phone in the vent, 24 s (here: debug cards show without the lab)
                actions=(("phone_screen_test", "phone_screen_test"), ("rinv_capture", "rinv_capture"),
                         ("post_debug", "post_debug"), ("post_on", "post_on"),
                         ("post_lut_apply", "post_lut_apply"), ("post_off", "post_off"), ("post_status", "post_status")),
                status=True, debug=True, tags=("graphics", "lighting", "render", "shader", "snowymoon", "volumetric"))),
        (18, Feature("dbg_snd", "general", "dsnd_title", "dsnd_hint",
                actions=(("dsnd_info", "dsnd_info"), ("dsnd_beep_left", "dsnd_beep_left"),
                         ("dsnd_beep_right", "dsnd_beep_right"), ("dsnd_beep_front", "dsnd_beep_front"),
                         ("dsnd_beep_back", "dsnd_beep_back"), ("dsnd_watch_on", "dsnd_watch_on"),
                         ("dsnd_watch_off", "dsnd_watch_off")),
                status=True, debug=True, tags=("sound", "fmod", "audio", "cb", "radio"))),
        (19, # 0.74.26 / core 0.9.47: the trees' sway - the climate's wind type, live (SPF Climate API WindType)
        Feature("dbg_wind", "general", "dwind_title", "dwind_hint",
                actions=(("dwind_info", "dwind_info"), ("dwind_0", "dwind_0"), ("dwind_1", "dwind_1"),
                         ("dwind_2", "dwind_2"), ("dwind_3", "dwind_3"), ("dwind_4", "dwind_4"),
                         ("dwind_restore", "dwind_restore"), ("dwind_last", "dwind_last")),
                status=True, debug=True, tags=("wind", "trees", "vegetation", "weather"))),
        (19, # 0.74.23.42 / probe 0.9.4: the game's own physics_data, live - the real-ice / weak-brakes test (Ghidra)
        Feature("dbg_phys", "general", "dphys_title", "dphys_hint",
                fields=(N("s.dphys_cand", "dphys_n_cand", 0, 23, 1, ""),),   # 0.74.25.22: core 0.9.24 PHYS scan
                actions=(("dphys_scan", "dphys_scan"), ("dphys_cand_ice", "dphys_cand_ice"), ("dphys_cand_brakes", "dphys_cand_brakes"),
                         ("dphys_info", "dphys_info"), ("dphys_ice", "dphys_ice"), ("dphys_ice_up", "dphys_ice_up"),
                         ("dphys_brakes", "dphys_brakes"),
                         ("dphys_restore", "dphys_restore"), ("dphys_last", "dphys_last")),
                status=True, debug=True, tags=("physics", "grip", "ice", "brakes", "ghidra"))),
        (20, # 0.74.25.3 / core 0.9.10: one wheel's radius, live - does the truck sink on a flat? (Ghidra)
        Feature("dbg_tyre", "general", "dtyre_title", "dtyre_hint",
                fields=(N("s.dtyre_cand", "dtyre_n_cand", 0, 23, 1, ""),),   # 0.74.25.14: core 0.9.17 TYRE scan
                actions=(("dtyre_blow_trk", "dtyre_blow_trk"), ("dtyre_blow_trl", "dtyre_blow_trl"), ("dtyre_flat_off", "dtyre_flat_off"),
                         ("dtyre_truck", "dtyre_truck"), ("dtyre_trailer", "dtyre_trailer"), ("dtyre_restore", "dtyre_restore"),
                         ("dtyre_last", "dtyre_last"), ("dtyre_info", "dtyre_info"), ("dtyre_scan", "dtyre_scan"),
                         ("dtyre_cand", "dtyre_cand")),
                status=True, debug=True, tags=("tyre", "tire", "flat", "puncture", "wheel", "ghidra"))),
        (21, # 0.74.25.48 / core 0.9.37: the tank, live (Ghidra) - take out / put in diesel, the base of a higher consumption
        Feature("dbg_fuel", "general", "dfuel_title", "dfuel_hint",
                actions=(("dfuel_info", "dfuel_info"), ("dfuel_minus", "dfuel_minus"), ("dfuel_plus", "dfuel_plus"),
                         ("dfuel_last", "dfuel_last")),
                status=True, debug=True, tags=("fuel", "diesel", "tank", "consumption", "ghidra"))),
        (22, # 0.74.25.50 / core 0.9.38: the station tour - teleport to every distinct gas station piece, tick it
        Feature("dbg_tour", "general", "dtour_title", "dtour_hint",
                fields=(N("s.dtour_i", "dtour_n_i", 1, 999, 1, ""),),
                actions=(("dtour_go", "dtour_go"), ("dtour_prev", "dtour_prev"), ("dtour_next", "dtour_next"),
                         ("dtour_ok", "dtour_ok"), ("dtour_bad", "dtour_bad"), ("dtour_skip", "dtour_skip"),
                         ("dtour_clear", "dtour_clear"), ("dtour_last", "dtour_last"),
                         ("dtour_world", "dtour_world"), ("dtour_wlast", "dtour_wlast")),
                status=True, debug=True, tags=("teleport", "gas", "station", "prefab", "shop", "map", "tour"))),
        (23, # 0.74.25.25 / core 0.9.26: mark a cab's fridge / microwave / table / bunk by looking at it
        Feature("dbg_cabpts", "general", "dcab_title", "dcab_hint",
                fields=(C("s.dcab_kind", "dcab_c_kind", ("fridge", "microwave", "couch", "bunk"), "dcab_k_"),),
                actions=(("dcab_mark", "dcab_mark"), ("dcab_forget", "dcab_forget")),
                status=True, debug=True, tags=("fridge", "microwave", "couch", "table", "bunk", "cab", "kitchen"))),
        (24, # 0.73.66: Debug phase 1 - everything we can set off, without waiting for the game (ROADMAP 6c)
        Feature("dbg_scenes", "general", "dts_title", "dts_hint",
                actions=(("dt_knock", "dt_knock"), ("dt_speeding", "dt_speeding"), ("dt_roadside", "dt_roadside"),
                         ("dt_scale", "dt_scale"), ("dt_hos", "dt_hos"), ("dt_gate_in", "dt_gate_in"),
                         ("dt_gate_out", "dt_gate_out"), ("dt_pretrip_seen", "dt_pretrip_seen"),
                         ("po_lights_test", "po_lights_test"), ("cb_test", "cb_test"),
                         ("test_report", "test_report"), ("test_cutoff", "test_cutoff"), ("test_highbeam", "test_highbeam")),
                status=True, debug=True, tags=("scene", "police", "knock", "guard", "cb", "trigger"))),
        (25, Feature("dbg_driver", "general", "dtd_title", "dtd_hint",
                actions=(("dt_tired", "dt_tired"), ("dt_thirsty", "dt_thirsty"), ("dt_hungry", "dt_hungry"),
                         ("dt_stiff", "dt_stiff"), ("dbg_needs", "dbg_needs"), ("test_needs", "test_needs"),
                         ("cond_test", "cond_test"), ("dt_sleep", "dt_sleep"), ("dt_pretrip", "dt_pretrip"),
                         ("dt_skip30", "dt_skip30"), ("dt_skip120", "dt_skip120"), ("test_react", "test_react"),
                         ("test_think", "test_think"), ("dt_bump", "dt_bump"), ("dt_bump_hard", "dt_bump_hard")),
                status=True, debug=True, tags=("needs", "sleep", "pre-trip", "time", "skip", "pothole", "trigger"))),
        (26, Feature("dbg_world", "general", "dtw_title", "dtw_hint",
                actions=(("dt_charge", "dt_charge"), ("test_charge", "test1"), ("pump_test", "pump_test"),
                         ("pump_test_join", "pump_test_join"), ("dt_wait_load", "dt_wait_load"),
                         ("dt_wait_unload", "dt_wait_unload"), ("waits_noload", "noload_btn"),
                         ("alert_test", "alert_test"), ("test_phone_open", "test_phone_open"),
                         ("test_phone_note", "test_phone_note"), ("test_phone_sms", "test_phone_sms"),
                         ("test_traffic", "test_traffic"), ("test_insp", "test_insp")),
                status=True, debug=True, tags=("money", "charge", "waits", "alert", "phone", "traffic", "trigger"))),
        (27, # 0.74.9 (the maintainer: "put the new functions in debug too - slides and wind"): road grip, crosswind, the spare
        Feature("dbg_grip", "general", "dtg_title", "dtg_hint",
                fields=(B("sys.steer_axis", "steer_axis_switch"),),     # 0.74.25.27: the steering-drift test
                actions=(("dt_grip_info", "dt_grip_info_btn"), ("dt_frost", "dt_frost"), ("dt_ice", "dt_ice"),
                         ("dt_slide_l", "dt_slide_l"), ("dt_slide_r", "dt_slide_r"), ("dt_gust_l", "dt_gust_l"),
                         ("dt_gust_r", "dt_gust_r"), ("dt_spare", "dt_spare"), ("dt_spare_pay", "dt_spare_pay")),
                status=True, debug=True, tags=("ice", "frost", "slide", "wind", "gust", "grip", "tire", "spare"))),
        (28, Feature("sky_test", "general", "sky_title", "sky_hint", fields=(N("s.sky_test_n", "sky_n", 0, 999),),
                actions=(("sky_info", "sky_info"), ("sky_box", "sky_box"), ("sky_var", "sky_var"), ("sky_hd", "sky_hd")), status=True,
                debug=True, tags=("tornado", "skybox", "skydome"))),
    ]
