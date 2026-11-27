"""0.69: reads and writes every setting of settings_schema, wherever it is kept, and runs what follows a change.

Store(app).get / set / default / restore work on the schema's "<store>.<name>" keys; set() checks the value like the old
v5 forms did (limits, choices, hotkeys) and saves the right file at once. SettingsMixin (on the app) is what v5 and the
web UIs call: set_value, restore_feature, run_action, feature_status. The UIs only draw.
"""
from __future__ import annotations

import inspect
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import settings_schema as ss


def _clamp(v, lo, hi):
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def clean(field: ss.Field, value):
    """The value as the field accepts it; None = refused."""
    k = field.kind
    if k == "bool":
        return bool(value) if isinstance(value, (bool, int)) else None
    if k in ("int", "num"):
        try:
            v = float(str(value).replace(",", "."))
        except (TypeError, ValueError):
            return None
        if v != v:                                      # NaN
            return None
        v = _clamp(v, field.lo, field.hi)
        if k == "int":
            return int(round(v))
        digits = max(0, len(f"{field.step:g}".partition(".")[2]))
        return round(v, digits)
    if k == "choice":
        for val, _lab in field.choices:
            if value == val or str(value) == str(val):
                return val
        return None
    if k == "order":                                    # 0.73.56: ["id", "-id", ...] - only known ids, each once
        if not isinstance(value, (list, tuple)):
            return None
        ids = [c[0] for c in field.choices]
        out, seen = [], set()
        for v in value:
            w = str(v).lstrip("-")
            if w in ids and w not in seen:
                seen.add(w)
                out.append(str(v) if str(v).startswith("-") else w)
        return out + [w for w in ids if w not in seen]
    if k == "multi":                                    # 0.74.26: the picked tags - only known ids, each once
        if isinstance(value, str):
            value = [v.strip().lower() for v in value.split(",")]
        if not isinstance(value, (list, tuple)):
            return None
        ids = [c[0] for c in field.choices]
        out = []
        for v in value:
            if str(v) in ids and str(v) not in out:
                out.append(str(v))
        return out
    if k in ("text", "key", "spfkey"):
        return None if value is None else str(value).strip()[:300]
    return None


# 0.74.26 (docs/MODULAR_BASE.md): where a setting lives, by its prefix ("needs.hunger", "credit.rate", ...). Base
# keeps its own stores here (s., tacho., vol., qg., in., kb., sys.); every addon registers its own from its actions_*
# module, so an app without an addon has none of its settings - and none of its code.
OBJ_STORES: dict = {}       # where -> (obj(app), fresh(), save(app, obj)): a config object edited field by field
DICT_STORES: dict = {}      # where -> fn(app) -> (current dict, defaults dict, the setting key that holds it)
SPECIAL_STORES: dict = {}   # where -> (get(app, name), default(name), set(app, name, value) -> error | None)
LIST_STORES: dict = {}      # setting -> (default list(), default for one item(item) | None, normalise(list))


BUILTIN_WHERE = ("s", "sys", "kb", "in")    # the host's own: settings.json, Windows switches, the keys, list items


def store_known(key: str) -> bool:
    """2026-11-05 (the maintainer, Base + Mechanical: the Pre-trip switch said "unknown setting"): a setting has somewhere to
    live - the host's own, or a store an addon that is here registered. A card or field whose store is missing belongs
    to an addon that is not here (Pre-trip's "duty." = Hours & Logbook): the Settings do not show it."""
    where = str(key or "").partition(".")[0]
    return where in BUILTIN_WHERE or where in OBJ_STORES or where in DICT_STORES or where in SPECIAL_STORES


def obj_store(where, obj, fresh, save):
    OBJ_STORES[where] = (obj, fresh, save)


def dict_store(where, fn):
    DICT_STORES[where] = fn


def special_store(where, get, default, set_):
    SPECIAL_STORES[where] = (get, default, set_)


def list_store(setting, default_list, default_item=None, normalise=None):
    LIST_STORES[setting] = (default_list, default_item, normalise)


def _tacho_save(a, obj):
    a.tacho.save(a.tacho_path)


def _tacho_fresh():
    from .tachograph import TachoConfig
    return TachoConfig()


def _volumes(a):
    from .voice import VOLUME_KEYS
    s = a.settings
    cur = {k: 100 for k in VOLUME_KEYS}
    cur.update(s.get("volumes") or {})
    return cur, {k: 100 for k in VOLUME_KEYS}, "volumes"


def _quiet(a):
    from .quiet_game import POPUPS
    s = a.settings
    return {k: bool((s.get("quiet_game") or {}).get(k)) for k in POPUPS}, {k: False for k in POPUPS}, "quiet_game"


obj_store("tacho", lambda a: a.tacho.config, _tacho_fresh, _tacho_save)
dict_store("vol", _volumes)
dict_store("qg", _quiet)


class Store:
    def __init__(self, app):
        self.app = app

    # -- the stores ----------------------------------------------------------------------------------------------
    def _obj(self, where):
        r = OBJ_STORES.get(where)
        return r[0](self.app) if r else None

    @staticmethod
    def _fresh(where):
        r = OBJ_STORES.get(where)
        return r[1]() if r else None

    def _save_obj(self, where, obj):
        r = OBJ_STORES.get(where)
        if r:
            r[2](self.app, obj)

    @staticmethod
    def _get_path(obj, path):
        for p in path:
            obj = obj[int(p)] if isinstance(obj, list) else obj.get(p) if isinstance(obj, dict) else getattr(obj, p)
        return obj

    @staticmethod
    def _set_path(obj, path, value):
        for p in path[:-1]:
            obj = obj[int(p)] if isinstance(obj, list) else obj.get(p) if isinstance(obj, dict) else getattr(obj, p)
        last = path[-1]
        if isinstance(obj, list):
            obj[int(last)] = value
        elif isinstance(obj, dict):
            obj[last] = value
        else:
            setattr(obj, last, value)

    def _dict_store(self, where):
        """(current dict, defaults dict, setting key) of the dict-like stores."""
        r = DICT_STORES.get(where)
        return r(self.app) if r else None

    # -- public --------------------------------------------------------------------------------------------------
    def get(self, key):
        where, _, name = key.partition(".")
        a, s = self.app, self.app.settings
        if where == "s":
            from .app_settings import DEFAULTS
            v = s.get(name)
            return DEFAULTS.get(name) if v is None else v
        obj = self._obj(where)
        if obj is not None:
            return self._get_path(obj, name.split("."))
        ds = self._dict_store(where)
        if ds is not None:
            return ds[0].get(name, ds[1].get(name))
        if where == "in":
            lst, item = self._list(name)
            return item in lst
        if where in SPECIAL_STORES:
            return SPECIAL_STORES[where][0](a, name)
        if where == "kb":
            return self._kb()[tuple(name.split(".", 1))]
        if where == "sys":
            if name == "autostart":
                from .autostart import autostart_enabled
                probe = a._probe_dir()
                return autostart_enabled(probe) if probe else bool(s.get("start_with_ats"))
            if name == "shortcut":
                from . import shortcut
                return shortcut.exists()
            if name == "steer_axis":                         # 0.74.25.27: on = the core registers its steering axis
                probe = a._probe_dir()
                return not (bool(probe) and (Path(probe) / "no_steering_axis.txt").is_file())
            if name == "game_plugins":
                from . import game_plugins as gp
                p = gp.plugins_dir(probe_dir=s.get("probe_dir") or None)
                return bool(p) and gp.state(p) in ("on", "mixed")
        return None

    def default(self, key):
        where, _, name = key.partition(".")
        if where == "s":
            from .app_settings import DEFAULTS
            extra = {"lights_factor": 1.3}
            return DEFAULTS.get(name, extra.get(name))
        fresh = self._fresh(where)
        if fresh is not None:
            return self._get_path(fresh, name.split("."))
        ds = self._dict_store(where)
        if ds is not None:
            return ds[1].get(name)
        if where == "in":
            from .app_settings import DEFAULTS
            setting, _, item = name.partition(".")
            base = DEFAULTS.get(setting) or []
            r = LIST_STORES.get(setting)
            if r and r[1]:                                # e.g. econ_modules: the opt-in modules default to off
                return r[1](item)
            return (not base) or item in base             # cargo_families: empty = all of them
        if where in SPECIAL_STORES:
            return SPECIAL_STORES[where][1](name)
        if where == "kb":
            from . import keybinds as kbm
            return {(g, act): d for g, act, d, _l in kbm.ACTIONS}[tuple(name.split(".", 1))]
        return None

    def _list(self, name):
        setting, _, item = name.partition(".")
        cur = self.app.settings.get(setting)
        if not cur:
            if setting in LIST_STORES:                     # e.g. econ_modules: the same set Generate builds
                cur = LIST_STORES[setting][0]()
            else:
                from .app_settings import DEFAULTS
                cur = list(DEFAULTS.get(setting) or [])
        return list(cur), item

    def _kb(self):
        a = self.app
        if getattr(a, "_kb_keys", None) is None:
            from . import keybinds as kbm
            a._kb_path = kbm.settings_path(a._probe_dir())
            a._kb_keys = kbm.read(a._kb_path)
        return a._kb_keys

    def set(self, key, value, field: ss.Field | None = None):
        """Write one value (already cleaned by clean()); returns an error text or None."""
        self.rev = getattr(self, "rev", 0) + 1         # 0.74.25.35: ui_state.settings_values() builds again
        where, _, name = key.partition(".")
        a, s = self.app, self.app.settings
        if where == "s":
            s.set(name, value)
            return None
        obj = self._obj(where)
        if obj is not None:
            self._set_path(obj, name.split("."), value)
            self._save_obj(where, obj)
            return None
        ds = self._dict_store(where)
        if ds is not None:
            cur, _d, setting = ds
            cur[name] = value
            s.set(setting, cur)
            return None
        if where == "in":
            lst, item = self._list(name)
            setting = name.partition(".")[0]
            if value and item not in lst:
                lst.append(item)
            if not value and item in lst:
                lst.remove(item)
            r = LIST_STORES.get(setting)
            if r and r[2]:
                lst = r[2](lst)
            s.set(setting, lst)
            return None
        if where in SPECIAL_STORES:
            return SPECIAL_STORES[where][2](a, name, value)
        if where == "kb":
            keys = self._kb()
            keys[tuple(name.split(".", 1))] = value
            return self.kb_save()
        if where == "sys":
            return a._sys_switch(name, bool(value))
        return "unknown setting"

    def kb_save(self):
        from . import keybinds as kbm
        from . import updater
        a, keys = self.app, self._kb()
        if not a._kb_path:
            return a.t("kb_noprobe")
        if kbm.conflicts(keys):
            return a.t("kb_conflict")
        if updater.ats_running():
            return a.t("kb_running")
        try:
            kbm.write(a._kb_path, keys)
        except OSError as e:
            return str(e)
        a._log("Keys saved: " + ", ".join(f"{act}={kbm.label(k)}" for (g, act), k in keys.items()))
        if hasattr(a, "_live_keys_draw"):
            a._live_keys_draw()
        return None


class SettingsMixin:
    """The app side of Settings, shared by v5 and the web UIs."""

    def settings_store(self) -> Store:
        st = getattr(self, "_settings_store", None)
        if st is None:
            st = self._settings_store = Store(self)
            try:                                       # 0.74.23.24: each card gets the level its values match, once
                from . import feature_levels as fl
                fl.first_run(self.settings, st)
                from . import release_scope as rs     # 0.74.24: the confirmed-only version - the lab switched off
                off = rs.apply(self.settings, st)
                if off and hasattr(self, "_log"):
                    self._log("Confirmed-only version: lab features switched off - " + ", ".join(off))
            except Exception as e:  # noqa: BLE001 - never in the way of Settings
                if hasattr(self, "_log"):
                    self._log(f"Settings levels: {type(e).__name__}: {e}")
        return st

    def feature_status(self, fid: str, text: str | None = None):
        """Set (text) or read a feature's status line; the UIs show it."""
        sts = getattr(self, "_fstatus", None)
        if sts is None:
            sts = self._fstatus = {}
        if text is None:
            return sts.get(fid, "")
        sts[fid] = text
        self._fstatus_rev = getattr(self, "_fstatus_rev", 0) + 1
        watch = getattr(self, "_fstatus_watch", {})
        for cb in list(watch.get(fid, [])):
            try:
                cb(text)
            except Exception:  # noqa: BLE001 - a closed widget
                watch[fid].remove(cb)
        return text

    def set_value(self, fid: str, key: str, value):
        """One value from any UI. Returns (ok, value now, error text)."""
        f = ss.by_id().get(fid)
        if f is None:                                   # 0.74.26: a Base card hidden from Settings (the map's buttons)
            from . import tiers
            f = None if tiers.locked(fid) else ss.by_id_all().get(fid)
        if f is None:
            return False, None, "unknown"
        field = next((x for x in f.fields if x.key == key), None)
        if field is None and key == f.on:
            field = ss.B(key, f.on_label or "v5_on")
        if field is None:
            return False, None, "unknown"
        v = clean(field, value)
        if v is None:
            return False, self.settings_store().get(key), self.t("set_bad", v=value)
        st = self.settings_store()
        err = st.set(key, v, field)
        if err:
            self.feature_status(fid, err)
        self._log(f"Settings: {key} = {v}")
        self._settings_apply(f, key, v)
        return err is None, st.get(key), err

    def restore_feature(self, fid: str):
        f = ss.by_id().get(fid)
        if f is None:
            return
        st = self.settings_store()
        keys = ([f.on] if f.on else []) + [x.key for x in f.fields]
        for k in keys:
            if k.startswith("sys."):
                continue
            d = st.default(k)
            if d is None:
                continue
            if k.startswith("s.") and k[2:] in ("ui_skin",):
                continue
            st.set(k, d)
        if fid == "phone_cab":
            places = dict(self.settings.get("hud_cab_places") or {})
            places.pop((self.cab.get("key") if hasattr(self, "cab") else None) or "default", None)
            self.settings.set("hud_cab_places", places)
        if fid == "season":
            self.settings.set("season_cfg", None)
        self._log(f"Settings: {self.t(f.title)} - defaults")
        self._settings_apply(f, None, None)
        self.feature_status(fid, self.t("set_done"))

    # -- 0.74.23.24: Easy / Medium / Real / Custom per card, and every card at once (feature_levels) --------------------
    def feature_level(self, fid: str, level: str):
        from . import feature_levels as fl
        f = ss.by_id().get(fid)
        if f is None or not fl.has_levels(f) or level not in fl.ALL:
            return
        if fl.set_level(self.settings, self.settings_store(), f, level):
            self._settings_apply(f, None, None)
        self._log(f"Settings: {self.t(f.title)} - {level}")

    def all_levels(self, level: str):
        from . import feature_levels as fl
        if level not in fl.LEVELS:
            return
        for f in fl.set_all(self.settings, self.settings_store(), level):
            self._settings_apply(f, None, None)
        self._log(f"Settings: every gameplay card - {level}")
        if hasattr(self, "traffic") and hasattr(self, "_traffic_reset"):
            self._traffic_reset()

    # -- after a change --------------------------------------------------------------------------------------------
    def _later(self, name, ms, fn):
        jobs = getattr(self, "_set_jobs", None)
        if jobs is None:
            jobs = self._set_jobs = {}
        if jobs.get(name):
            try:
                self.root.after_cancel(jobs[name])
            except Exception:  # noqa: BLE001
                pass
        jobs[name] = self.root.after(ms, fn)

    def _settings_apply(self, f: ss.Feature, key, v):
        s, what = self.settings, f.apply
        if what == "skin" and key:
            from .ui_web import WEB_SKINS
            if v in WEB_SKINS:
                self._web_start(v)
        elif what == "general":
            self.root.attributes("-topmost", bool(s.get("on_top")))
        elif what == "quiet":
            self._quiet_sync()
        elif what == "tacho":
            new = self.tacho.config.hotkey or "`"
            if key == "tacho.hotkey" and getattr(self, "_hotkey_now", None) != new \
                    and hasattr(self, "_announce_today"):        # FW-04: only with the Tachograph addon here
                if self.hotkey.start(new):
                    self._hotkey_now = new
                else:
                    self.feature_status("tacho", self.t("key_bad", e=self.hotkey.error))
        elif what == "voice":
            if key is None and hasattr(self, "_apply_driver_voice"):     # the driver's voice: the needs addon
                self._apply_driver_voice()
            vols = self.settings_store()._dict_store("vol")[0]
            self.announcer.volumes = vols
            self.announcer.chime = bool(s.get("speed_chime"))
        else:
            # 0.74.26 (docs/MODULAR_BASE.md): an addon's card - its mixin's APPLY table names the method
            for k in type(self).__mro__:
                name = k.__dict__.get("APPLY", {}).get(what)
                if name:
                    getattr(self, name)(f, key, v)
                    break


    def _sys_switch(self, what, on):
        """Settings > General > Start-up: start with ATS / the desktop shortcut (Windows, not a setting file)."""
        if what == "autostart":
            from .autostart import set_autostart
            probe = self._probe_dir()
            if probe is None:
                return self.t("autostart_none")
            try:
                target = set_autostart(probe, on)
            except OSError as exc:
                return str(exc)
            self.settings.set("start_with_ats", on)
            self.feature_status("startup", str(target) if on else "")
            self._log(f"Start with ATS: {'on' if on else 'off'} ({target})")
            return None
        if what == "shortcut":
            from . import shortcut

            def done(r, exc):
                self.feature_status("startup", self.t("shortcut_err", e=exc) if exc else (str(r) if on else ""))
                if not exc:
                    self._log(f"Desktop shortcut: {'created ' + str(r) if on else 'removed'}")
            self._run(lambda: shortcut.create() if on else shortcut.remove(), done)
            return None
        if what == "steer_axis":                            # 0.74.25.27: the core's steering axis (read at ATS start)
            probe = self._probe_dir()
            if probe is None:
                return self.t("autostart_none")
            marker = Path(probe) / "no_steering_axis.txt"
            try:
                if on and marker.exists():
                    marker.unlink()
                elif not on:
                    marker.write_text("Trucker Life: the core does not register its steering axis (no road-effect pulls)\n",
                                      encoding="utf-8")
            except OSError as exc:
                return str(exc)
            self._log(f"Core steering axis: {'on' if on else 'off'} at the next ATS start ({marker})")
            self.feature_status("dbg_grip", self.t("steer_axis_note"))
            return None
        if what == "game_plugins":                          # 0.73.85: our SPF files in the game folder, on / off
            from . import autostart, game_plugins as gp
            p = gp.plugins_dir(probe_dir=self.settings.get("probe_dir") or None)
            if p is None:
                return self.t("gp_noats")
            if autostart.game_running():
                return self.t("gp_running")
            try:
                moved = gp.enable(p) if on else gp.disable(p)
            except gp.GamePluginsError as exc:
                self._log(f"Game plugins: {exc}")
                return str(exc)
            self._log(f"Game plugins {'ON' if on else 'OFF'}: {', '.join(moved) or 'nothing to move'} ({p})")
            self.feature_status("game_plugins", self.t("gp_on" if on else "gp_off"))
            return None
        return "unknown"


    def _tiers_enforce(self):
        """0.74.25.29: a Base build - the switches of the addons this PC does not own stay off."""
        from . import tiers
        on = tiers.base_first_run(self.settings)                       # 0.74.26: Base's own features on, once
        if on:
            self._log("Base: first start - on: " + ", ".join(on))
        off = tiers.enforce(self.settings_store(), ss.features())
        if off:
            self._log("Base: addon switches held off - " + ", ".join(off))
        back = tiers.restore_held_once(self.settings_store(), ss.features())   # 0.80.0: the ones held off by mistake
        if back:
            self._log("Base: addon switches put back on (held off by mistake before 0.80.0) - " + ", ".join(back))


    def run_action(self, fid: str, action: str, arg=None):
        self._act_rev = getattr(self, "_act_rev", 0) + 1       # 0.74.25.35: the page's values build again
        """A feature's button, from any UI (arg: the chain / service item of a panel button)."""
        s = self.settings
        if action.startswith("promo_") and hasattr(self, "promo_open"):
            self.promo_open(action[6:])
            return
        if action == "classic_panel":
            from . import settings_schema as ss
            from .ui_web import WEB_SKINS
            f = ss.by_id().get(fid)
            if f and f.panel in ("prices", "tags", "truck") and self._web_skin() in WEB_SKINS:
                self._panel_open(f.panel)                   # 0.69: its own window, the look stays
                return
            self._log(f"Settings: no editor for the {fid} card (the old Tk window is gone, 2026-11-10)")
            return
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        stamp = lambda: self.t("test_on", t=time.strftime("%H:%M", time.localtime(time.time() + 300)))  # noqa: E731
        for _, name in self._action_handlers():                        # 0.74.26: the mixins' own buttons
            if getattr(self, name)(fid, action, arg):
                return
        if action == "start_game":                     # 0.74.26: Base's top-bar button (dev: the profile addon's first)
            from . import autostart
            status({"started": self.t("np_play_started"), "running": self.t("np_play_running"),
                    "nosteam": self.t("np_play_nosteam")}[autostart.launch_game()])
        elif action == "kb_save":
            status(self.settings_store().kb_save() or self.t("kb_saved"))
        elif action == "diag_export":
            status(self.t("diag_busy"))
            self.export_diag(lambda text: self.feature_status(fid, text))
        elif action == "diag_send":
            # 0.76.0: the web card asks first and sends arg "confirmed"; any other caller asks here
            if arg != "confirmed":
                from tkinter import messagebox
                if not messagebox.askokcancel(self.t("diag_send_t"), self.t("diag_send_b")):
                    return
            status(self.t("diag_sending"))
            self.send_diag(lambda text: self.feature_status(fid, text))
        elif action == "upd_check":
            self._update_check(manual=True)
        elif action == "upd_install":
            self._update_install()
        elif action == "upd_list":
            self._update_list()
        elif action == "upd_pick":
            self._update_pick(str(arg or ""))
        elif action in ("tacho_usa", "tacho_eu"):
            from .tachograph import PRESETS
            for k, v in PRESETS["USA" if action == "tacho_usa" else "EU"].items():
                setattr(self.tacho.config, k, v)
            self.tacho.save(self.tacho_path)
            status(self.t("tacho_saved"))
        elif action == "open_sounds":
            self._open_sounds()
        elif action == "map_open":
            self._map_open()
        elif action == "alert_test" and hasattr(self, "_alert_test"):
            self._alert_test()
        else:
            status("?")

    @classmethod
    def _action_handlers(cls):
        """Every (order, method) the app's mixins declare in ACTION_HANDLERS, in the order run_action had them."""
        got = cls.__dict__.get("_ah_cache")
        if got is None:
            got = sorted(h for k in inspect.getmro(cls) for h in k.__dict__.get("ACTION_HANDLERS", ()))
            cls._ah_cache = got
        return got


    # -- 0.69: the truck on the real map (geo_calib) and the roads you drove (trail) -------------------------------------
    def truck_ll(self, position):
        """[lat, lon] of a game position on the real map: corrected by the game's own cities (Settings > Weather >
        Radar map), else the plain ATS projection."""
        from .radar_weather import ats_latlon
        if self.settings.get("map_calib") is False:
            return ats_latlon(position)
        import time as _t
        cal = getattr(self, "_calib", None)
        if cal is None:
            from .geo_calib import Calibration
            cal = self._calib = Calibration(self.data_dir)
            self._calib_at = -1e9
        if _t.monotonic() - self._calib_at > 30:
            self._calib_at = _t.monotonic()
            cal.refresh()
        try:
            return cal.latlon(position)
        except (TypeError, ValueError, IndexError):
            return ats_latlon(position)

    def _trail_tick(self, d):
        if self.settings.get("map_trail") is False:
            return
        sp = d.get("truck.speed")
        if not isinstance(sp, (int, float)) or abs(sp) < 1:
            return
        tr = getattr(self, "_trail", None)
        if tr is None:
            from .trail import Trail
            tr = self._trail = Trail(self.data_dir / "trail.json")
        lg = getattr(self, "ledger", None)
        pl = d.get("truck.world.placement")
        game = (pl[0], pl[2]) if isinstance(pl, (list, tuple)) and len(pl) >= 3 else None
        tr.add(self.truck_ll(pl), getattr(lg, "profile", None), game=game)

    def trail_points(self, km=None):
        tr = getattr(self, "_trail", None)
        if tr is None or self.settings.get("map_trail") is False:
            return []
        # 0.69.13: placed with the calibration of now; remembered per point until the calibration changes (a local fit
        # per point is ~0.2 ms, the maps ask every second)
        key = (self.settings.get("map_calib") is not False, getattr(getattr(self, "_calib", None), "stamp", None))
        if getattr(self, "_trail_memo_key", None) != key:
            self._trail_memo_key, self._trail_memo = key, {}
        memo = self._trail_memo

        def project(x, z):
            q = memo.get((x, z))
            if q is None:
                q = memo[(x, z)] = self.truck_ll([x, 0.0, z])
            return q
        return tr.recent(float(km or self.settings.get("map_trail_km") or 500), project=project)

    def coverage_scan(self, manual=False):
        """0.69.9: which archive covers which map sectors (map_coverage); only new / changed archives are read."""
        from .map_coverage import Coverage
        cov = getattr(self, "_coverage", None)
        if cov is None:
            cov = self._coverage = Coverage(self.data_dir)

        def done(res, exc):
            if exc:
                self.feature_status("map_cover", str(exc))
                return
            top = ", ".join(f"{n} ({k})" for n, k in res["archives"][:6])
            self.feature_status("map_cover", self.t("cover_now", s=res["sectors"], a=len(res["archives"]), t=top or "-"))
            if res["read"] or manual:
                self._log(f"Map coverage: {res['read']} archive(s) read, {res['kept']} kept; {top}")
        self._run(cov.scan, done)

    def map_area(self, position):
        """The archive that defines the map under the truck (base map / a DLC / a map mod), None when not known."""
        cov = getattr(self, "_coverage", None)
        if cov is None or not isinstance(position, (list, tuple)) or len(position) != 3:
            return None
        if all(isinstance(v, (int, float)) for v in position) and abs(position[0]) + abs(position[2]) < 1.0:
            return None                                 # (0, 0) while the world loads (in Kansas: "dlc_ks" for a moment)
        try:
            name = cov.owner(float(position[0]), float(position[2]))
        except (TypeError, ValueError):
            return None
        if name and name != getattr(self, "_area_last", None):
            self._area_last = name
            self._log(f"Map area: {name}")
        return name


    def _keys_only(self, spf: bool):
        """0.74.23.29 (the maintainer: "we use ONLY F, [ ], - =, I; the rest in the rings"): once - our settings at once, the SPF
        keys (ours, MotionCab's) only with the game closed."""
        from . import keys_only as ko
        if not self.settings.get("keys_only_v1"):
            changed = ko.apply_settings(self.settings)
            self.settings.set("keys_only_v1", True)
            if changed:
                self._log("Keys: only F, [ ], - =, I, Z, X are ours now - cleared / set: " + ", ".join(changed))
        if spf and not self.settings.get("keys_only_spf_v1"):
            try:
                from .autostart import find_probe_dir
                done = ko.apply_spf(find_probe_dir(remembered=self.settings.get("probe_dir")))
            except Exception as e:  # noqa: BLE001
                self._log(f"Keys: SPF keys not cleared ({type(e).__name__}: {e})")
                return
            self.settings.set("keys_only_spf_v1", True)
            self._kb_keys = None
            self._log(f"Keys: SPF bindings taken away - {done} (PageUp is the game's again)")


    def _keys_fix_v2(self):
        """0.74.23.36 (the maintainer: "I cannot open the inventory, Z, X, R long, and PageUp still does not work"): once - R is
        the radio's on / off again; MotionCab is no longer loaded (SPF puts its default keys back - PageUp, "consume
        always" - whenever its key file differs, so emptying them never held); the inventory, the rings and the radio
        are public (release_scope)."""
        if self.settings.get("keys_fix_v2"):
            return
        if not self.settings.get("radio_key"):
            self.settings.set("radio_key", "r")
        # MotionCab stays: its PageUp is set in SPF's own menu (MotionCab > stand / sit > Consume policy: Never, or
        # remove the binding there) - what SPF's menu saves is kept, a key file written by us is put back by SPF
        self.settings.set("keys_fix_v2", True)
        self._log("Keys: R is the radio's on / off again")


class probe_dashboard_lock:
    """0.74.25.22: `with probe_dashboard_lock() as d:` - the telemetry data, read under the lock."""
    def __enter__(self):
        from . import probe_dashboard
        with probe_dashboard.lock:
            return dict(probe_dashboard.state.get("data") or {})

    def __exit__(self, *a):
        return False
