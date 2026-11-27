"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of the integrations with other mods (Base) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import settings_store

import time


class ModsActionsMixin:
    ACTION_HANDLERS = ((912, '_act_mods_912'), (915, '_act_mods_915'), (977, '_act_mods_977'), (979, '_act_mods_979'), (987, '_act_mods_987'), (989, '_act_mods_989'), (991, '_act_mods_991'), (993, '_act_mods_993'), (1005, '_act_mods_1005'), (1265, '_act_mods_1265'), (1267, '_act_mods_1267'), (1269, '_act_mods_1269'), (1298, '_act_mods_1298'),)

    APPLY = {"engine_smoke": "_apply_engine_smoke"}

    def _apply_engine_smoke(self, f, key, v):         # 0.74.23.9: the switch to the probe, MODGuard's dials to its file
        if hasattr(self, "_smoke_apply"):                # the engine smoke (lab)
            self._smoke_apply(key)

    def _act_mods_912(self, fid, action, arg):
        if not (action == "ms_set" and hasattr(self, "_ms_set")):
            return False
        self._ms_set(arg)
        return True

    def _act_mods_915(self, fid, action, arg):
        if not (action == "ms_restore" and hasattr(self, "_ms_restore")):
            return False
        self._ms_restore(arg)
        return True

    def _act_mods_977(self, fid, action, arg):
        if not (action == "smoke_build"):
            return False
        self._mod_apply("engine_smoke", "smoke_build")
        return True

    def _act_mods_979(self, fid, action, arg):
        if not (action == "smoke_install" and hasattr(self, "_smoke_install")):
            return False
        self._smoke_install()
        return True

    def _act_mods_987(self, fid, action, arg):
        if not (action == "smoke_mg_off" and hasattr(self, "_smoke_mg_off")):
            return False
        self._smoke_mg_off()
        return True

    def _act_mods_989(self, fid, action, arg):
        if not (action == "smoke_mg_on" and hasattr(self, "_smoke_mg_on")):
            return False
        self._smoke_mg_on()
        return True

    def _act_mods_991(self, fid, action, arg):
        if not (action in ("smoke_look_white", "smoke_look_blue", "smoke_look_black", "smoke_look_off")
                and hasattr(self, "_smoke_look")):
            return False
        self._smoke_look(action[11:])
        return True

    def _act_mods_993(self, fid, action, arg):
        if not (action == "smoke_repair" and hasattr(self, "_smoke_repair")):
            return False
        self._smoke_repair()
        return True

    def _act_mods_1005(self, fid, action, arg):
        if not (action == "mf_refresh" and hasattr(self, "_mods_status")):   # Mods found (dev)
            return False
        self._mods_status()
        return True

    def _act_mods_1265(self, fid, action, arg):
        if not (action == "cover_scan"):
            return False
        self.coverage_scan(manual=True)
        return True

    def _act_mods_1267(self, fid, action, arg):
        if not (action == "bundle_status"):
            return False
        self._bundle_status()
        return True

    def _act_mods_1269(self, fid, action, arg):
        if not (action == "bundle_build"):
            return False
        self._bundle_build()
        return True

    def _act_mods_1298(self, fid, action, arg):
        if not (action == "mod_scan" and hasattr(self, "_mod_scan_run")):   # the needs addon's
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        status(self.t("mods_scanning"))
        self._mod_scan_run(manual=True)
        return True

    def _bundle_build(self):
        """0.73.61 "Our mods": build every ticked part, take every unticked one out of zz_trucker_life.scs (the storm
        skies are their own file: built / removed the same way). ATS must be closed."""
        from . import mod_bundle as mb
        from . import our_mods as om
        from . import updater
        s = self.settings
        if updater.ats_running():
            self.feature_status("bundle", self.t("web_ats_running"))
            return
        self._our_mods_migrate()
        present = self._our_mods_present()
        # 2026-11-06 (Base): a part whose addon is not here is left as it is (None) - said in the status
        build = {
            "economy": (lambda: self._econ_build()) if hasattr(self, "_econ_build") else None,
            "traffic": lambda: self._traffic_mod_sync(),
            "parking": (lambda: self._parking_mod_sync()) if getattr(self, "parking", None) is not None else None,
            "lights": lambda: self._mod_apply("lights", "lights"),
            "rstop": lambda: self._mod_apply("rstop", "rstop"),
            "seat": lambda: self._mod_apply("seat", "seat"),
            # the Physics addon's own build (gamemods' _mod_apply has no "phys_build": it failed the part)
            "physics": (lambda: self._act_physics("physics", "phys_build", None)) if hasattr(self, "_act_physics") else None,
            "daylight": (lambda: (s.set("daylight_last", None), self._daylight_check(again=True)))
                        if hasattr(self, "_daylight_check") else None,
            "rain": lambda: self._mod_apply("rain_mod", "rain_apply"),
            "light": lambda: self._mod_apply("light_mod", "light_apply"),
            "used_fleet": (lambda: self._uf_action("uf_build")) if hasattr(self, "_uf_action") else None,
            "cargo": lambda: self._cargo_action("cargo_build"),
            "smoke": (lambda: self._mod_apply("engine_smoke", "smoke_build")) if hasattr(self, "_smoke_cfg") else None,
            "skies": (lambda: self.skies_build(manual=True)) if hasattr(self, "skies_build") else None,
        }
        made, gone = [], []
        for pid, f, key, _card in om.PARTS:
            if build.get(pid) is None:                        # its addon is not here: not built, not removed
                continue
            if s.get(key):
                made.append(self.t("om_" + pid))
                build[pid]()
            elif pid == "skies":
                self.skies_build(manual=True)                 # off: removes the sky mod(s) if there are any
            elif om.built(present, f):
                gone.append(self.t("om_" + pid))
                if pid == "cargo":
                    self._cargo_action("cargo_remove")
                else:
                    mb.removed(mb.MODS, f)
        self._log("Our mods: generate - " + (", ".join(made) or "-") + (" / out: " + ", ".join(gone) if gone else ""))
        self.feature_status("bundle", self.t("bundle_working", p=", ".join(made) or "-")
                            + (" " + self.t("om_removed", p=", ".join(gone)) if gone else ""))
        self._bundle_started, self._bundle_failed, self._bundle_done_ids = time.time(), {}, set()
        # 0.74.23.10 (the maintainer: "a progress bar, and a small log to see something happens"): the parts ticked, followed
        # every 0.7 s by their files; the app's own log lines since the start shown under the bar
        self._bundle_made = [pid for pid, _f, key, _c in om.PARTS if s.get(key) and build.get(pid) is not None]
        self._bundle_log_from = len(getattr(self, "_log_lines", []))
        self.root.after(700, self._bundle_progress)

    def _bundle_parts_done(self) -> tuple[list, list]:
        """(done, pending) part ids of this Generate: a part is done when its file is newer than the start (the skies:
        their own file), or when there was nothing to build for it (stop signs / air seat at the game's values)."""
        from . import mod_bundle as mb
        from . import our_mods as om
        started = getattr(self, "_bundle_started", 0) - 2
        d = mb.parts_dir()
        done, pending = [], []
        for pid, f, key, _card in om.PARTS:
            if pid not in getattr(self, "_bundle_made", []):
                continue
            try:
                if pid == "skies":                         # a new file, or the build said it is done (unchanged)
                    ok = "skies" in (getattr(self, "_bundle_done_ids", None) or ()) or                         any(p.stat().st_mtime >= started for p in mb.MODS.glob("zz_trucker_life_sky*.scs"))
                elif (pid == "rstop" and (self.settings.get("rstop_preset") or "game") == "game") or \
                     (pid == "seat" and (self.settings.get("seat_preset") or "game") == "game"):
                    ok = True
                else:
                    p = d / f
                    ok = p.is_file() and p.stat().st_mtime >= started
            except OSError:
                ok = False
            if not ok and pid in (getattr(self, "_bundle_failed", None) or {}):
                ok = True                                  # 0.74.23.17: finished - with an error (logged)
            (done if ok else pending).append(pid)
        return done, pending

    def _bundle_progress(self):
        from . import our_mods as om
        done, pending = self._bundle_parts_done()
        total = len(done) + len(pending)
        elapsed = time.time() - getattr(self, "_bundle_started", 0)
        lines = getattr(self, "_log_lines", [])[getattr(self, "_bundle_log_from", 0):]
        tail = [ln[:120] for ln in lines[-5:]]
        if pending and elapsed < 900:
            now = ", ".join(self.t("om_" + p) for p in pending[:3]) + (" …" if len(pending) > 3 else "")
            head = self.t("bundle_progress", bar=om.progress_bar(len(done), total), n=len(done), t=total,
                          pct=round(100 * len(done) / max(total, 1)), now=now)
            self.feature_status("bundle", "\n".join([head] + tail))
            self.root.after(700, self._bundle_progress)
            return
        if pending:
            self._log("Our mods: still building after 900 s - " + ", ".join(pending))
            self.feature_status("bundle", "\n".join([self.t("bundle_timeout", s=900, now=", ".join(self.t("om_" + p) for p in pending))] + tail))
            return
        failed = getattr(self, "_bundle_failed", None) or {}
        self._log(f"Our mods: generated {len(done)} parts in {elapsed:.0f} s" + (f"; FAILED: {failed}" if failed else ""))
        text = self.t("bundle_finished", n=len(done), s=round(elapsed))
        if failed:                                         # 0.74.23.17: said, not waited for
            text += "\n" + "; ".join(f"{self.t('om_' + p)}: {e}" for p, e in failed.items())
            self.feature_status("bundle", text)
            return                                         # the error stays on screen
        self.feature_status("bundle", text)
        self.root.after(1200, self._bundle_status)         # then the usual per-part list

    def _our_mods_present(self) -> set:
        from . import mod_bundle as mb
        try:
            return {f.name for f in mb.parts_dir().glob("*.scs")}
        except OSError:
            return set()

    def _our_mods_migrate(self):
        """Once: the new ticks start as the old Build-all would have built."""
        s = self.settings
        if s.get("our_mods_v1"):
            return
        from . import our_mods as om
        for k, v in om.first_ticks(s.get, self._our_mods_present()).items():
            if s.get(k) is None:
                s.set(k, v)
        s.set("our_mods_v1", True)

    def _bundle_status(self):
        """0.73.61: per part - in the mod (since when) / ticked but not generated yet / out."""
        import time as _t
        from . import mod_bundle as mb
        from . import our_mods as om
        self._our_mods_migrate()
        d = mb.parts_dir()
        rows, waiting = [], False
        building = time.time() - getattr(self, "_bundle_started", 0) < 900     # 0.74.15.2: a Generate is running
        for pid, f, key, _card in om.PARTS:
            p = d / f if f else None
            if pid == "skies":
                try:
                    have = any(mb.MODS.glob("zz_trucker_life_sky*.scs"))
                except OSError:
                    have = False
                when = self.t("om_own_file")
            else:
                have = p is not None and p.is_file()
                when = _t.strftime("%d.%m %H:%M", _t.localtime(p.stat().st_mtime)) if have else ""
            on = bool(self.settings.get(key))
            # 0.74.15.2: stop signs / air seat set to the game's own values have nothing to build (the maintainer saw
            # "ticked - press Generate" forever after Generate)
            same = (pid == "rstop" and (self.settings.get("rstop_preset") or "game") == "game") or \
                   (pid == "seat" and (self.settings.get("seat_preset") or "game") == "game")
            if on and not have and same:
                state = self.t("om_same")
            elif on and not have and building:
                state, waiting = self.t("om_building"), True
            else:
                state = (self.t("om_in", w=when) if have else self.t("om_todo")) if on else \
                    (self.t("om_out_todo") if have else self.t("om_out"))
            rows.append(f"{self.t('om_' + pid)}: {state}")
        self.feature_status("bundle", "\n".join(rows))
        if waiting:                                        # keep following until every ticked part is in
            self.root.after(15000, self._bundle_status)

    def _bundle_start(self):
        """At start, with ATS closed: the old single mods move into the one bundle (once)."""
        from . import mod_bundle as mb
        from . import updater
        from .edition import edition
        if edition() != "base":                          # 2026-11-06: the dev app's own one-time migrations
            self._keys_only(spf=not updater.ats_running())
            if hasattr(self, "_needs_by_choice"):        # the needs addon's
                self._needs_by_choice()
            if hasattr(self, "_sleep_ours"):                 # the Sleep anywhere addon
                self._sleep_ours()
            self._keys_fix_v2()
        if updater.ats_running():
            self.root.after(300000, self._bundle_start)
            return

        def work():
            moved = mb.adopt()
            if moved:
                mb.merge()
            return moved

        if self.settings.get("sky_on") is not False and hasattr(self, "skies_build"):   # the Skies addon
            self.root.after(5000, self.skies_build)          # 0.69.12: storm skies, rebuilt only when the game's changed

        def done(moved, exc):
            if exc:
                self._log(f"Mod bundle: {exc}")
            elif moved:
                self._log(f"Mod bundle: {', '.join(moved)} are now one mod, zz_trucker_life.scs - enable it in the Mod Manager")
                self._toast(self.t("bundle_moved"), "road", "info", self.t("bundle_title"), "warn")
            self._bundle_status()
        self._run(work, done)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, K, N
    return [
        (2, # 0.74.23.22: the cab kitchen (its own card since 2026-11-04)
        Feature("cab_kitchen", "general", "kit_title", "kit_hint", on="s.kitchen_on", fields=(
                K("s.kitchen_key", "kit_c_key"), N("s.kitchen_groceries", "kit_c_groceries", 0, 4),
                B("s.inv_cigs", "inv_c_cigs")),                                    # off: no cigarettes anywhere of ours
                tags=("kitchen", "fridge", "microwave", "food", "cab", "cigarettes"))),
        (36, # 0.74.23.18: every mod's settings in one place (mods_settings.py) - their own files, value by value
        Feature("mods_settings", "mods", "ms_card", "ms_hint", panel="modcfg", status=True,
                tags=("mods", "settings", "zeemods", "snowymoon", "modguard", "keys", "ini"))),
        (37, # 0.74.23.18: the Mods menu - every key of Zeemods / MotionCab on one held key
        Feature("mods_menu", "mods", "mm_card", "mm_hint", on="s.mods_menu_on",
                fields=(K("s.mods_menu_key", "rad_k"),),
                tags=("mods", "menu", "radial", "keys", "zeemods", "motioncab"))),
        (97, # 0.73.61 "Our mods": a tick per part of zz_trucker_life.scs (+ the skies), one Generate
        # 0.74.23.8: the other mods in the game folder; 0.73.60: our shared status file for other tools
        Feature("mods_found", "mods", "mf_card", "mf_hint", fields=(B("s.interop_on", "interop_c"),),
                actions=(("mf_refresh", "mf_refresh"),), status=True,
                tags=("snowymoon", "motioncab", "spf", "installed", "detect", "who does what", "compatibility"))),
        (99, # 0.74.23.9: the engine smoke - its colour by the engine's faults (engine_smoke.py), the part (smoke_mod.py)
        Feature("engine_smoke", "mods", "es_card", "es_hint", on="smoke.on", on_label="es_switch",
                fields=(C("smoke.fault", "es_fault", ("auto", "coolant", "oil", "fuel"), "es_fault_"),
                        N("smoke.wear_on", "es_wear_on", 5, 80, 1, "%"), N("smoke.wear_off", "es_wear_off", 0, 79, 1, "%"),
                        N("smoke.sustain_s", "es_sustain", 1, 10, 1, "s"),
                        B("smoke.normal", "es_normal"),
                        N("smoke.density", "es_density", 30, 250, 10, "%"), N("smoke.size", "es_size", 50, 200, 10, "%"),
                        N("smoke.rise", "es_rise", 30, 200, 10, "%"),
                        B("smoke.mg_smoke", "es_mg_smoke"), C("smoke.mg_model", "es_mg_model", ("real", "classic"), "es_mgm_"),
                        N("smoke.mg_threshold", "es_mg_threshold", 0, 100, 5, "%"), N("smoke.mg_gain", "es_mg_gain", 50, 500, 10, "%"),
                        B("smoke.mg_offline", "es_mg_offline")),
                actions=(("smoke_build", "es_build"), ("smoke_install", "es_install"), ("smoke_mg_off", "es_mg_off"),
                         ("smoke_mg_on", "es_mg_on"), ("smoke_look_white", "es_look_white"),
                         ("smoke_look_blue", "es_look_blue"), ("smoke_look_black", "es_look_black"), ("smoke_look_off", "es_look_off"),
                         ("smoke_repair", "es_repair")),
                apply="engine_smoke", mod=True, status=True,
                tags=("smoke", "exhaust", "damage", "wear", "fault", "modguard", "pm 389", "colour", "white", "blue", "black"))),
    ]
