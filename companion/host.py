"""0.74.26 (docs/MODULAR_BASE.md): the app host - AppHost and run(); desktop_ui.py adds every addon (dev), base_app.py
only Base's. ATS Trucker Life - standalone desktop window (tkinter), styled after the ATS in-game UI.

Tabs: LIVE (status, vehicle diagnostics, tachograph), LOGS, SETTINGS, SAVE EDITOR.
Everything heavy (save decoding, apply, rules I/O) runs on worker threads; the
Tk thread polls the live state once per second.
"""
from __future__ import annotations

import json
import math
import os
import queue
import random
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from .ui_util import atomic_write_json
from . import probe_dashboard
from .app_settings import Settings
from .hotkey import HotkeyListener
from .i18n import tr
from .tachograph import Tachograph
from .ui_util import dollars, on_a_monitor as _on_a_monitor   # noqa: F401 - 0.74.26: moved, still importable from here
from .voice import Announcer
from .settings_store import SettingsMixin
from .game_sound import GameSoundMixin           # 2026-11-10 (refactor): the 3D sound sink, moved
from .readiness import ReadyMixin                    # 2026-11-08: is the app ready for the game?
from .ui_web import WebUiMixin
from .app_keys import AppKeysMixin
from .promo_ui import PromoMixin
from .addons_ui import AddonsMixin


# v5 "Night cab" palette (graphite, amber instruments) - the same values as ui_v5, so the old pages match the new ones
BG, PANEL, CARD, FIELD, BORDER = "#0d1014", "#0d1014", "#1a2029", "#222a35", "#2a3340"
INK, MUTED, GOLD, GOLD_HI = "#e8ecf1", "#8794a3", "#f2ae2e", "#ffc65a"
SLATE, SLATE_HI, ORANGE = "#2a3340", "#36414f", "#f2ae2e"
OK, WARN, BAD, IDLE = "#4cc38a", "#e9a23b", "#ec5b52", "#3a4350"
UPDATE_RECHECK_MS = 3 * 3600 * 1000                     # 2026-11-05: the update check again every 3 h
_LOG_LOCK = threading.RLock()                          # 0.74.25.35: _log from any thread
DAYS = {"en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "ro": ["Lun", "Mar", "Mie", "Joi", "Vin", "Sâm", "Dum"]}


def game_clock(minutes, lang="en") -> str:
    if not isinstance(minutes, (int, float)):
        return "–"
    m = int(minutes)
    return f"{DAYS[lang][(m // 1440) % 7]} {(m % 1440) // 60:02d}:{m % 60:02d}"


def _touch(path) -> None:
    """0.74.23.17 (the maintainer: "Generate never finishes"): a part whose content did not change is not rewritten - its time
    is set to now, so Our mods > Generate counts it as done instead of waiting for it forever."""
    try:
        if Path(path).is_file():
            os.utime(path, None)
    except OSError:
        pass


from .diagnostics import (CRASH_EXES, crash_lines, export_diagnostics, send_diagnostics,  # noqa: E402,F401 - 2026-11-10: moved
                          windows_crashes)


def start_after_exit(exe) -> None:
    """Start ``exe`` about 8 s from now, after this app has exited (close_for_restart exits within 4 s). Hidden: a
    console child of a DETACHED cmd opened its own window (the ping the maintainer saw), so only CREATE_NO_WINDOW."""
    import subprocess
    subprocess.Popen(f'cmd /c ping -n 9 127.0.0.1 >nul & start "" "{exe}"', creationflags=0x08000000)


def updater_ats_closed() -> bool:
    """0.74.24: at start with ATS closed the components check (and the core folder's rename) runs at once."""
    try:
        from . import updater
        return not updater.ats_running()
    except Exception:  # noqa: BLE001
        return False


class AppHost(SettingsMixin, WebUiMixin, AppKeysMixin, PromoMixin, AddonsMixin, ReadyMixin, GameSoundMixin):
    """0.74.26 (docs/FRAMEWORK.md): the app itself - the window, the poll, the tachograph, the log, the Addons tab.
    Every feature is an addon that plugs in on top: the dev app has all of them (desktop_ui.DesktopApp), the Framework
    the ones installed and on (feature_addons.compose). Nothing here may call a feature without hasattr first."""
    def __init__(self, root: tk.Tk, api, paths: dict | None = None):
        self.root, self.api, self.paths = root, api, paths or {}
        self._tk_thread = threading.current_thread()       # 0.74.25.35: the thread Tk belongs to (see _log)
        self._log_lines: list[str] = []
        self.data_dir = Path(self.paths.get("data", Path.home()))
        self.settings = Settings(self.data_dir / "settings.json")
        self.lang = "en"            # 0.64.2 (the player's call): English everywhere; the Romanian texts stay, hidden
        self.tacho_path = self.data_dir / "tachograph.json"
        self.tacho = Tachograph.load(self.tacho_path)
        if hasattr(self, "_duty_init"):
            self._duty_init()                                  # 0.57: duty status, pre-trip, yard, PC
        if hasattr(self, "_live_init"):
            self._live_init()                              # 0.59: live weather + radar map
        if hasattr(self, "_gw_init"):
            self._gw_init()                                # 0.61: the game's weather through the probe
        if hasattr(self, "_needs_init"):                         # 0.74.26: the needs addon's own objects
            if hasattr(self, "_needs_init"):
                self._needs_init()
        if hasattr(self, "_parking_init"):                         # 0.74.26: the hours addon's own objects
            if hasattr(self, "_parking_init"):
                self._parking_init()
        from .migrations import startup_migrations       # 2026-11-10 (refactor): the *_v1 migrations, moved
        if startup_migrations(self.settings):
            self._sky_16k_rebuild = True
        if hasattr(self, "_radial_key"):              # 2026-11-04: the ring is the Radio addon's
            from .radial_ui import add_cab_light_to_ring, add_defrost_to_ring, add_dial_to_ring, add_laptop_to_ring
            add_dial_to_ring(self.settings)          # 0.73.88: next / previous station in the actions ring
            add_laptop_to_ring(self.settings)        # 0.74.25.32: the app page over the game
            add_cab_light_to_ring(self.settings)     # 2026-11-07 LAB: the cab light
            add_defrost_to_ring(self.settings)       # 2026-11-10: TruckerLifeLook's defroster
        if hasattr(self, "_loyalty_init"):                         # 0.74.26: the economy addon's own objects
            if hasattr(self, "_loyalty_init"):
                self._loyalty_init()
        if hasattr(self, "_ow_init"):                         # 0.74.26: the law addon's own objects
            if hasattr(self, "_ow_init"):
                self._ow_init()
        if hasattr(self, "_surfaces_init"):                         # 0.74.26: the mechanical addon's own objects
            if hasattr(self, "_surfaces_init"):
                self._surfaces_init()
        self.sounds_dir = self.data_dir / "sounds"
        if hasattr(self, "_tacho_voice_set"):
            self._tacho_voice_set(init=True)          # 0.74.26: the Tachograph addon's voice (tacho_ui.py)
        self.announcer = Announcer(self.sounds_dir, chime=bool(self.settings.get("speed_chime")),
                                   fallback=Path(__file__).resolve().parent / "assets" / "needs")
        self.announcer.on_play = lambda what: self.root.after(0, lambda: self._log(f"Sound: {what}"))   # 0.69.12
        self.announcer.tacho_dir = getattr(self, "_tacho_dir", None)
        self.announcer.gate = lambda: bool(probe_dashboard.state.get("connected"))   # 0.74.25.55: silent without the game
        self.announcer.sink = self._game_sound_sink        # 2026-11-09: 3D, mono, one place (RULES 4.9)
        from .release_scope import lab_shown                 # dev 2026-11-07: the waiting screens' pictures (LAB)
        probe_dashboard.skip_picture_gate = lambda: lab_shown(self.settings)
        try:                                          # 2026-11-04: the loaded addons' own sounds (a paid addon's folder)
            from .feature_addons import FINDER
            self.announcer.extra_dirs = [d / "assets" / "needs" for d in FINDER.dirs if (d / "assets" / "needs").is_dir()]
        except ImportError:
            pass
        self.root.after(1000, self._old_act_sounds_migration)    # after __init__: it logs (0.63.5.2)
        if hasattr(self, "_bundle_start"):
            self.root.after(6000, self._bundle_start)                # 0.69: one generated mod (mod_bundle)
        if hasattr(self, "_skies_start"):
            self.root.after(11000, self._skies_start)                # 2026-11-06: the Skies addon without Game mods
        if hasattr(self, "_bank_trust_tick"):
            self.root.after(20000, self._bank_trust_tick)            # 0.69: the bank's trust from the Ledger
        self.root.after(12000, self.coverage_scan)               # 0.69.9: which mod covers which part of the map
        if hasattr(self, "_phone_keys_migration"):
            self.root.after(3000, self._phone_keys_migration)
        if hasattr(self, "_apply_driver_voice"):
            self._apply_driver_voice()
        self.root.after(4000, self._rename_migration)
        self.announcer.volumes = dict(self.settings.get("volumes") or {})
        if hasattr(self, "_cb_init"):                         # 0.74.26: the cb addon's own objects
            if hasattr(self, "_cb_init"):
                self._cb_init()
        if hasattr(self, "_old_voices_out"):
            self.root.after(1500, self._old_voices_out)              # 0.74.18, once; after __init__: it logs
        self.root.after(1200, self._tiers_enforce)               # 0.74.25.29: a Base build - addons it lacks off
        from .region import Whereabouts
        from . import city_table                # the dev catalog, else a table made on this PC from its own game files
        try:
            cities = city_table.load(self.data_dir)
        except Exception:  # noqa: BLE001 - no table: no regions
            cities = {}
        self.where = Whereabouts(cities)

        def _cities_ready(fresh):                # from the reading thread, once: one attribute swap
            self.where = Whereabouts(fresh)
        city_table.refresh(self.data_dir, cities, on_ready=_cities_ready)
        self._tests: dict[str, float] = {}
        self.cb_busy = False
        self.cb_lines: list[str] = []
        self._cb_counts: dict = {}
        self._cb_pos = None
        self._cb_session = None
        self._cb_gt = None             # last game time seen, and the real time it last moved
        self._cb_gt_moved = 0.0
        self._needs_fresh = False
        self.hotkey = HotkeyListener()
        self._tacho_hotkey_start()             # FW-04: only with the Tachograph addon (app_keys)
        self.jobs: queue.Queue = queue.Queue()
        self.charger = None
        self.truck = None
        self.rules = None
        self.cab = {"key": None, "cab": "unknown", "source": None, "parts": {}, "model": None,
                    "seen": None, "busy": False, "tick": 0}
        self._speeding = False
        self._last_tacho = None

        root.title("ATS Trucker Life")
        root.geometry("1320x820")
        self._restore_window()
        root.minsize(900, 600)
        root.configure(bg=BG)
        self._style()
        if self.settings.get("on_top"):
            root.attributes("-topmost", True)
        if self.settings.get("phone_web"):
            if hasattr(self, "_phone_web_start"):
                root.after(3000, self._phone_web_start)
        if hasattr(self, "_fuel_week_check"):
            root.after(8000, self._fuel_week_check)
        if hasattr(self, "_lights_check"):
            root.after(20000, self._lights_check)
        root.after(12000, self._game_version_check)     # 0.73.98 / 0.74.9: a new game version -> the "old mods" banner
        root.after(9000, self._exe_brand)
        if hasattr(self, "_fleet_tick"):
            root.after(15000, self._fleet_tick)              # 0.74.11: Fleet F1 - the game's fleet from the newest save               # 0.74.9: runtime\TruckerLife.exe (our name + icon in Task Manager)
        if hasattr(self, "_daylight_check"):
            root.after(20000, self._daylight_check)
        if hasattr(self, "_physics_tick"):
            root.after(33000, self._physics_tick)            # 0.74.26: the brakes on the physics in use (physics_ui.py)
        if hasattr(self, "_game_settings_tick"):
            root.after(40000, self._game_settings_tick)      # 0.74.26: Trucker Life's game settings (game_settings.py)
        if hasattr(self, "_visuals_tick"):
            root.after(42000, self._visuals_tick)            # 0.74.26: Light & visuals - ReShade + its packs (visuals_ui.py)
        root.after(36000, self._free_addons_tick)                   # 0.74.26: the free addons in / out of the game (free_addons.py)
        root.after(48000, self._licence_tick)                       # the paid addons' licences refreshed (licences.py)
        root.after(60000, self._addon_update_tick)                  # 2026-11-04: each addon updated on its own
        if getattr(self, "_sky_16k_rebuild", False):
            root.after(20000, self._sky_16k_tick)                    # 0.74.25.77: the 16K storm skies in, ATS closed
        root.after(12000, self._update_check)
        root.after(UPDATE_RECHECK_MS, self._update_recheck)          # 2026-11-05: an app left open sees new releases too
        root.after(5000, self._apps_version_sync)                    # 2026-11-05: Windows > Apps shows this version
        root.after(15000, self._ensure_packs)
        root.after(6000, self._ready_tick)                           # 2026-11-08: is the app ready for the game?
        root.after(1500 if updater_ats_closed() else 17000, self._components_tick)   # 0.74.24: the core rename first
        if hasattr(self, "_mod_scan_run"):
            root.after(40000, self._mod_scan_run)           # 0.73.37: the mods' cab objects, new ones reported
        for delay, meth in self._addon_steps("BOOT_STEPS"):   # OSS-11: steps the closed addons declare
            root.after(delay, getattr(self, meth))
        root.after(2000, self._app_keys_tick)              # 0.73.34: the app's keys come first
        if hasattr(self, "_cb_nas_sync"):
            root.after(20000, self._cb_nas_sync)
        if hasattr(self, "_parking_mod_sync"):
            root.after(25000, self._parking_mod_sync)
        if hasattr(self, "_traffic_mod_sync"):
            root.after(27000, self._traffic_mod_sync)
        root.after(29000, self._quiet_sync)
        if hasattr(self, "_mc_walk_early"):           # 2026-11-04: MotionCab is the Walking addon's
            root.after(1500, self._mc_walk_early)              # 0.74.25.54: MotionCab's cabin walk on, before the game
        root.after(300, self._poll)
        root.after(200, self._drain_jobs)

    # -- window position (kept between runs; second monitor included) ---------------
    def _restore_window(self):
        w = self.settings.get("window") or {}
        geo = w.get("geometry")
        import re as _re
        # Tk writes positions as "+X+Y"; left of / above the main monitor X or Y is negative: "+-1380"
        m = _re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geo or "")
        if not m or not _on_a_monitor(int(m.group(3)), int(m.group(4)), int(m.group(1)), int(m.group(2))):
            return                                   # monitor gone or nothing saved: default place
        self.root.geometry(geo)
        if w.get("zoomed"):
            self.root.after(50, lambda: self.root.state("zoomed"))
        self._window_saved = dict(w)

    def _remember_window(self):
        if getattr(self, "_hosted", False):          # 0.73.80: the WebView2 window owns the geometry, not hidden Tk
            return
        try:
            zoomed = self.root.state() == "zoomed"
            if not zoomed and self.root.state() == "normal":
                self._normal_geometry = self.root.geometry()
            geo = getattr(self, "_normal_geometry", None) or self.root.geometry()
        except tk.TclError:
            return
        w = {"geometry": geo, "zoomed": zoomed}
        if w != getattr(self, "_window_saved", None):
            self._window_saved = w
            self.settings.set("window", w)

    def t(self, _name, **kw):
        return tr(_name, self.lang, **kw)

    # -- look ---------------------------------------------------------------
    def _style(self):
        from tkinter import font as tkfont
        families = set(tkfont.families(self.root))
        family = next((f for f in ("Bahnschrift", "Segoe UI", "DejaVu Sans") if f in families), "TkDefaultFont")
        self.font = (family, 10)
        self.font_big = (family, 17, "bold")
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", font=self.font, background=PANEL, foreground=INK, bordercolor=BORDER,
                    lightcolor=PANEL, darkcolor=PANEL, troughcolor=FIELD, focuscolor=GOLD)
        s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        s.configure("TNotebook.Tab", padding=(26, 9), font=(family, 11, "bold"), background=SLATE, foreground=INK,
                    borderwidth=0)
        s.map("TNotebook.Tab", background=[("selected", GOLD), ("active", SLATE_HI)], foreground=[("selected", "#ffffff")])
        s.configure("TFrame", background=PANEL)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=PANEL, foreground=INK)
        s.configure("Card.TLabel", background=CARD, foreground=INK)
        s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=(family, 9))
        s.configure("CardBig.TLabel", background=CARD, foreground=INK, font=self.font_big)
        s.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
        s.configure("H.TLabel", background=PANEL, foreground=INK, font=(family, 12, "bold"))
        s.configure("CardH.TLabel", background=CARD, foreground=INK, font=(family, 12, "bold"))
        s.configure("Accent.TLabel", background=CARD, foreground=ORANGE, font=(family, 11, "bold"))
        s.configure("TButton", padding=(14, 7), background=SLATE, foreground=INK, borderwidth=0)
        s.map("TButton", background=[("active", SLATE_HI), ("disabled", CARD)], foreground=[("disabled", MUTED)])
        s.configure("Go.TButton", font=(family, 10, "bold"), background=GOLD, foreground="#14171c")
        s.map("Go.TButton", background=[("active", GOLD_HI), ("disabled", CARD)])
        for name, bg in (("TCheckbutton", PANEL), ("Card.TCheckbutton", CARD), ("Card.TRadiobutton", CARD),
                         ("TRadiobutton", PANEL)):
            s.configure(name, background=bg, foreground=INK, indicatorbackground=FIELD, indicatorforeground=ORANGE)
            s.map(name, background=[("active", bg)])
        s.configure("TEntry", fieldbackground=FIELD, foreground=INK, insertcolor=INK)
        s.configure("TSpinbox", fieldbackground=FIELD, foreground=INK, background=SLATE, arrowcolor=INK, insertcolor=INK)
        s.configure("TCombobox", fieldbackground=FIELD, foreground=INK, background=SLATE, arrowcolor=INK)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", INK)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", INK)])
        s.configure("Treeview", rowheight=24, background=CARD, fieldbackground=CARD, foreground=INK, borderwidth=0)
        s.map("Treeview", background=[("selected", GOLD)], foreground=[("selected", "#14171c")])
        s.configure("Treeview.Heading", font=(family, 10, "bold"), background=SLATE, foreground=INK, borderwidth=0)
        s.configure("Vertical.TScrollbar", background=BORDER, troughcolor=CARD, arrowcolor=INK, bordercolor=CARD,
                    lightcolor=BORDER, darkcolor=BORDER, gripcount=0)
        # a scrollbar with nothing to scroll is "disabled": keep it dark instead of the default light grey
        s.map("Vertical.TScrollbar", background=[("disabled", CARD), ("active", SLATE_HI)],
              arrowcolor=[("disabled", BORDER)], troughcolor=[("disabled", CARD)])
        for name, color in (("Tacho", ORANGE), ("Over", BAD), ("Dmg", BAD), ("DmgOk", OK)):
            s.configure(f"{name}.Horizontal.TProgressbar", troughcolor=FIELD, background=color, bordercolor=CARD,
                        lightcolor=color, darkcolor=color, thickness=10)
        s.configure("Vol.Horizontal.TScale", troughcolor=FIELD, background=GOLD, bordercolor=CARD, lightcolor=GOLD,
                    darkcolor=GOLD, sliderthickness=16)
        s.map("Vol.Horizontal.TScale", background=[("active", GOLD_HI)])
        s.configure("Sub.TNotebook", background=PANEL, borderwidth=0)
        s.configure("Sub.TNotebook.Tab", padding=(16, 6), font=(family, 10, "bold"), background=CARD, foreground=MUTED,
                    borderwidth=0)
        s.map("Sub.TNotebook.Tab", background=[("selected", SLATE_HI), ("active", SLATE)],
              foreground=[("selected", INK), ("active", INK)])
        s.configure("TPanedwindow", background=BG)
        s.configure("Sash", sashthickness=8, gripcount=0, background=BG)
        self.root.option_add("*TCombobox*Listbox.font", self.font)
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", INK)
        self.root.option_add("*TCombobox*Listbox.selectBackground", GOLD)

    def _feed_add(self, text, style="info"):
        """The home page's recent lines (ui_state "feed"; it was the old Tk UI's feed until 2026-11-10)."""
        lines = getattr(self, "_feed_lines", [])
        lines.append((time.strftime("%H:%M"), text, style))
        self._feed_lines = lines[-5:]

    def _log(self, text):
        """Any thread may log (0.74.25.35): the list and the file under a lock; the Log tab only from Tk's own thread -
        a line from another thread waits for the next poll (Tk is not thread-safe)."""
        line = f"{datetime.now():%H:%M:%S}  {text}"
        with _LOG_LOCK:
            self._log_lines = (getattr(self, "_log_lines", []) + [line])[-300:]
            try:                                     # 0.46.2: also on disk, so a remote test can read it
                f = self.data_dir / "activity.log"
                if f.is_file() and f.stat().st_size > 2_000_000:
                    f.replace(f.with_suffix(".old.log"))
                with open(f, "a", encoding="utf-8") as fh:
                    fh.write(f"{datetime.now():%Y-%m-%d} {line}\n")
            except (OSError, AttributeError):
                pass
            if threading.current_thread() is not getattr(self, "_tk_thread", threading.current_thread()):
                self.__dict__.setdefault("_log_wait", []).append(line)
                return
        self._log_show(line)

    def _log_show(self, line: str):
        if hasattr(self, "log_text"):
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

    def _log_drain(self):
        """From the poll (Tk's thread): the lines other threads logged, into the Log tab."""
        with _LOG_LOCK:
            wait, self._log_wait = getattr(self, "_log_wait", []), []
        for line in wait:
            self._log_show(line)

    def _toast(self, text, cat=None, icon="bolt", title=None, style="info"):
        self._log(text)
        self._feed_add(text, style)
        if cat:
            if hasattr(self, "_phone_note"):
                self._phone_note(cat, icon, title or text, text if title else "", style)

    # -- LIVE ---------------------------------------------------------------

    def _services_tick(self, d):
        """2026-11-05: once a second, each addon's own tick - the service book (Mechanical), grip, the spare, flats,
        insurance. They rode on Duty's tick (Hours & Logbook), so in Base the Mechanical addon never ran."""
        if hasattr(self, "_maint_tick"):
            self._maint_tick(d)                               # 0.65: service book
        if hasattr(self, "_grip_tick") and not d.get("game.paused"):
            self._grip_tick(d)                                # 0.74.0: cold roads, slides, crosswind
        if hasattr(self, "_spare_tick"):
            self._spare_tick(d)                               # 0.73.95: old tires paid at a service
        if hasattr(self, "_flat_tick"):
            self._flat_tick(d)                                # 0.74.25.22: flat tyres on the road
        if hasattr(self, "_wash_tick"):
            self._wash_tick(d)                                # 2026-11-07 (LAB): the truck wash on foot
        if hasattr(self, "_adr_tick"):
            self._adr_tick(d)                                 # dev 2026-11-07 (LAB): the ADR course at the agency
        if hasattr(self, "_ins_tick"):
            self._ins_tick(d)                                 # 0.74.14: the monthly insurance premium

    def _update_tacho(self, d):
        self._services_tick(d)
        working = self._duty_tick(d) if hasattr(self, "_duty_tick") else False   # 0.74.26: no duty addon - never on duty
        speed = d.get("truck.speed")
        if getattr(self, "duty", None) is not None and self.duty.config.enabled:
            # 0.65.4: driving under Personal Conveyance is off duty and a yard move is on duty - neither counts as
            # driving time (the driving / duty counters kept running in PC, a test PC 2026-10-15)
            moving_as = self.duty.status_now(speed, bool(d.get("job.on")))
            if moving_as in ("pc", "yard"):
                speed = 0.0
        self.tacho.update(d.get("game.time"), speed, bool(d.get("game.paused")), working=working)
        st = self.tacho.status()
        if not st.get("known"):
            return
        speed, limit = d.get("truck.speed"), d.get("truck.navigation.speed.limit")
        speeding = self.tacho.speeding(speed, limit)
        if hasattr(self, "_tacho_speak"):
            self._tacho_speak(st, speeding, limit)    # 0.74.26: the Tachograph addon - the warnings, in its voice
        self._speeding, self._last_tacho = speeding, st
        if hasattr(self, "_update_needs"):
            self._update_needs(d, st)
        if hasattr(self, "_cb_tick"):
            self._cb_tick(d, st)
        if hasattr(self, "_traffic_tick"):
            self._traffic_tick(d)
        if hasattr(self, "_inspection_tick"):
            self._inspection_tick(d, st)
        if hasattr(self, "_reaction_tick"):
            self._reaction_tick(d)
        if hasattr(self, "_think_tick"):
            self._think_tick(d)
        if hasattr(self, "_condition_tick"):
            self._condition_tick(d)
        if hasattr(self, "_parking_tick"):
            self._parking_tick(d)
        if hasattr(self, "_loyalty_tick"):
            self._loyalty_tick(d)
        if hasattr(self, "_ledger_tick"):
            self._ledger_tick(d)
        if hasattr(self, "_overweight_tick"):
            self._overweight_tick(d)
        if hasattr(self, "_surface_tick"):
            self._surface_tick(d)
        if hasattr(self, "_long_stop_tick"):
            self._long_stop_tick(d)
        if hasattr(self, "_waits_tick"):
            self._waits_tick(d)                                   # 0.73.18: the dock
        if hasattr(self, "_scenes_tick"):
            self._scenes_tick()                                   # 0.73.19: police / gate scenes
        if hasattr(self, "_bump_tick"):
            self._bump_tick(d)                                    # 0.73.20: jolts from the road (probe 0.8.7)
        if hasattr(self, "_knock_tick"):
            self._knock_tick(d)                                   # 0.73.22: a knock on the window
        self._tacho_ticks = getattr(self, "_tacho_ticks", 0) + 1
        if self._tacho_ticks % 60 == 0:
            self.tacho.save(self.tacho_path)


    # -- CB radio ---------------------------------------------------------------
    _CB_EVENTS = {"player.fined": "fine", "player.tollgate.paid": "toll", "player.use.ferry": "ferry",
                  "player.use.train": "ferry", "job.delivered": "delivery", "derived_refuel": "refuel"}


    def _game_version_check(self):
        """0.73.98 (the maintainer: "mods built on 1.60 > the game goes to 1.61 > the app sees another version, says the game
        changed > deletes the old mods > builds the new ones with exactly the same settings"). The generated parts are
        copies of the game's own files (traffic_rules.sii, physics.sii, the semaphore profiles...) of the version they
        were made on; kept over a newer game they can break it (the 1.61 crash at one IL intersection).
        0.74.9 (the maintainer: "not at startup, it is too much - when you press play, or a pop-up like the update"): at start
        only the cheap version compare - outdated mods raise a banner (Rebuild now / Later); the Start-game button
        with outdated mods shows the banner again instead of launching. Nothing is deleted or built until the player
        says so (_mods_rebuild: every part and the bundle deleted, then the same "generate" as Settings > Game mods)."""
        st = self._mods_stale() if hasattr(self, "_mods_stale") else None
        self._web_mods = {"from": st[0], "to": st[1]} if st else None
        if st:
            self._log(f"Game updated {st[0]} -> {st[1]}: the generated mods are outdated (banner: Rebuild now / Later)")
            if hasattr(self, "_web_feed"):
                self._web_feed(force=True)

    def _exe_brand(self):
        from . import exe_brand
        from .ade import VERSION
        threading.Thread(target=lambda: exe_brand.ensure(VERSION, self._log), daemon=True).start()


    # -- updates from GitHub releases (0.38) ------------------------------------------
    def _updater(self):
        from . import updater
        from .ade import VERSION
        from .autostart import app_root
        from .edition import edition
        base = edition() == "base"                       # 0.74.26: Base = signed releases only
        local = (self.settings.get("update_nas_path") or updater.DEFAULT_NAS) if self.settings.get("update_channel") == "test" and not base else None
        auth = None
        if base:                                         # 2026-11-05: our own store; the dev tier gets the test channel
            from . import early_access
            data = self._addons_data() if hasattr(self, "_addons_data") else self.data_dir
            dev = early_access.dev(data)
            auth = early_access.load(data).get("token") if early_access.valid(data) else None   # 2026-11-09: the public channel asks for a paying patron's too
            repo = updater.releases_url("test" if dev else "public")
        else:
            repo = self.settings.get("update_repo") or updater.DEFAULT_REPO
        return updater.Updater(app_root(), self.data_dir, VERSION, repo,
                               local_dir=local, auth=auth)

    def _apps_version_sync(self):
        """The compiled app: its version in Windows > Apps (compiled_update.sync_apps_version)."""
        from . import compiled_update as cu
        if not cu.is_compiled():
            return
        import sys
        from pathlib import Path
        exe = Path(sys.executable).name
        try:
            ver = (cu.dist_root() / cu.VERSION_FILE).read_text(encoding="utf-8").strip()
            if ver and cu.sync_apps_version(cu.dist_root(), ver, exe=exe):
                self._log(f"Windows > Apps: version {ver}")
        except Exception as e:  # noqa: BLE001 - only a label in the Apps list
            self._log(f"Windows > Apps version not updated: {e}")
        import threading                                  # 2026-11-05: shortcuts on an old EXE name -> this one

        def links():
            n = cu.retarget_shortcuts(cu.dist_root(), exe)
            if n:
                self._log(f"Shortcuts now start {exe}: {n}")
        threading.Thread(target=links, daemon=True).start()

    def _update_recheck(self):
        """2026-11-05 (the maintainer: .92 came only when he restarted the app): the start check again every few hours, while
        nothing is being installed and no banner is waiting already."""
        try:
            if not getattr(self, "_upd_busy", False) and not getattr(self, "_web_update", None):
                self._update_check()
        finally:
            self.root.after(UPDATE_RECHECK_MS, self._update_recheck)

    def _update_check(self, manual=False):
        """At start (switch update_check) or on the button: is there a newer release? Auto-install if switched on."""
        if not manual and not self.settings.get("update_check"):
            return
        self._upd_msg(self.t("upd_checking"))

        def done(rel, exc):
            self._upd_rel = rel
            if exc:
                self._upd_msg(self.t("upd_fail", e=exc))
                self._log(f"Update check failed: {exc}")
                return
            if not rel:
                from . import updater as _upd
                self._upd_msg(self.t("upd_members" if _upd.Updater.members_only else "upd_none"))
                self._web_update = None
                return
            self._upd_msg(self.t("upd_found", v=rel["version"]) + (f"\n{rel['notes'][:400]}" if rel["notes"] else ""))
            self._log(f"Update available: {rel['version']} (Settings > Updates)")
            from . import updater
            if self.settings.get("update_auto") and not manual and not updater.ats_running():   # never under the game
                self._update_install()
            else:                                            # 0.73.82: a banner at startup - version + notes + Update now
                self._web_update = {"version": rel["version"], "notes": (rel.get("notes") or "")[:600]}
                if hasattr(self, "_web_feed"):
                    self._web_feed(force=True)
        self._run(lambda: self._updater().latest(), done)

    def _update_list(self):
        """0.74.20: the channel's versions for Settings > Updates (any one can be installed, older ones too)."""
        self._upd_msg(self.t("upd_checking"))

        def done(rows, exc):
            if exc:
                self._upd_msg(self.t("upd_fail", e=exc))
                return
            self._upd_versions = rows or []
            self._upd_msg(self.t("upd_listed", n=len(self._upd_versions)))
        self._run(lambda: self._updater().versions(), done)

    def version_rows(self):
        from .ade import VERSION
        rows = getattr(self, "_upd_versions", None)
        if rows is None:
            return None
        return {"current": VERSION, "install": self.t("upd_this"), "rows": [
            {"version": r["version"], "date": r.get("date") or "", "notes": (r.get("notes") or "")[:240],
             "current": r["version"].split(".")[:3] == VERSION.split(".")[:3]} for r in rows]}

    def _update_pick(self, version: str):
        """Install the chosen version - newer or OLDER (a downgrade after a broken update)."""
        rel = next((r for r in getattr(self, "_upd_versions", None) or [] if r["version"] == version), None)
        if rel is None:
            self._upd_msg(self.t("upd_none"))
            return
        self._log(f"Update: version {version} chosen by hand")
        self._upd_rel = rel
        self._update_install()

    def _update_install(self):
        rel = getattr(self, "_upd_rel", None)
        if not rel:
            self._upd_msg(self.t("upd_none"))
            return
        if getattr(self, "_upd_busy", False):                # 0.74.9: Update now + Install update (or a double click)
            return                                           # ran twice at once -> "file already exists" (WinError 183)
        self._upd_busy = True
        self._web_update = None                              # 0.73.82: hide the startup banner while it installs
        self._upd_msg(self.t("upd_installing", v=rel["version"]))

        def done(res, exc):
            self._upd_busy = False
            if exc:
                self._upd_msg(self.t("upd_fail", e=exc))
                self._log(f"Update {rel['version']} not installed: {exc}")
                return
            self._log(f"Updated to {res['version']}: {res['files']} files, core: {res['probe']}, backup {res['backup']}")
            self._upd_msg(self.t("upd_done", v=res["version"]))
            from . import updater
            from .autostart import app_root
            if res.get("swap"):                                # 0.74.25.49: the compiled build - the folder swap
                import subprocess                             # script waits for us to exit, then starts the new one
                self._log(f"Update: the compiled build swaps its folder after the app closes (assets {res.get('assets')})")
                # 0.74.25.88: a hidden console (CREATE_NO_WINDOW, not DETACHED - that gave every tool in the script
                # its own visible window), no handles of ours, and run from the data folder (never from the folder
                # it moves)
                subprocess.Popen(["cmd", "/c", res["swap"]], creationflags=0x08000000, cwd=str(Path(res["swap"]).parent),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True)
            else:
                updater.restart_later(app_root() / "run.bat")
            self.close_for_restart(800)
        self._run(lambda: self._updater().install(rel), done)

    def _relaunch(self):
        """0.73.80: close the app and start it again (used when the skin crosses the v5 / webview boundary)."""
        import subprocess
        try:
            from . import updater
            from .autostart import app_root
            run_bat = app_root() / "run.bat"
            if run_bat.is_file() and not getattr(sys, "frozen", False):
                updater.restart_later(run_bat)
            else:                                    # frozen EXE (or no run.bat): relaunch this executable after we exit
                start_after_exit(sys.executable)
        except Exception as e:  # noqa: BLE001
            self._log(f"Relaunch failed: {type(e).__name__}: {e}")
            return
        self.close_for_restart()

    def close_for_restart(self, delay_ms: int = 300):
        """2026-11-04 (the maintainer: "Restart now" left the app open and a ping window on screen): the web window can keep
        the process alive after on_close, and the next start then finds this one still running (single instance) and
        quits. So: the clean close first, and a hard exit a few seconds later in any case."""
        import os
        import threading
        threading.Timer(4.0, lambda: os._exit(0)).start()
        self.root.after(delay_ms, getattr(self, "on_close", None) or self.root.destroy)


    def _old_act_sounds_migration(self):
        """0.63.5: <data>/sounds still held the first generated act_*.wav (water, snack, food - one sounded metallic);
        they won over the recorded clips bundled in assets/needs. Moved once to backups (never deleted)."""
        import re
        import shutil
        import time
        if self.settings.get("old_act_sounds_v1"):
            return
        bundled = Path(__file__).resolve().parent / "assets" / "needs"
        names = {re.sub(r"_\d+$", "", p.stem) for p in bundled.glob("act_*.*")}
        old = [p for p in self.sounds_dir.glob("act_*.*") if re.sub(r"_\d+$", "", p.stem) in names]
        if old:
            dest = self.data_dir / "backups" / f"sounds_old_act_{time.strftime('%Y%m%d-%H%M%S')}"
            try:
                dest.mkdir(parents=True, exist_ok=True)
                for p in old:
                    shutil.move(str(p), str(dest / p.name))
                self._log(f"Old driver action sounds moved to {dest} ({len(old)})")
            except OSError as e:
                self._log(f"Old driver action sounds: {e}")
                return
        self.settings.set("old_act_sounds_v1", True)

    def _sky_16k_tick(self):
        """0.74.25.77: the storm skies rebuilt from the 16K folder once, the first time ATS is closed (every minute)."""
        if not hasattr(self, "skies_build"):
            return
        if updater_ats_closed():
            self._log("Storm skies: the 16K upscales folder is set - rebuilding the skies")
            self.skies_build(manual=True)
            return
        self.root.after(60000, self._sky_16k_tick)

    def _ensure_packs(self):
        """Content packs of this version (the recorded driver voice ...), when an older updater did not bring them."""
        def done(got, exc):
            if exc:
                self._log(f"Content packs: not checked ({exc})")
            elif got:
                self._log(f"Content packs installed: {', '.join(got)}")
                if hasattr(self, "_apply_driver_voice"):
                    self._apply_driver_voice()
                if hasattr(self, "_parking_reload"):            # sleep_spots.json may have just arrived
                    self._parking_reload()
                if hasattr(self, "_surfaces_init"):
                    self._surfaces_init()
                if any("sky" in g for g in got) and hasattr(self, "skies_build"):
                    if hasattr(self, "skies_build"):
                        self.skies_build()                           # 0.74.6: the 16K sky came: into the storm skies now
        if self.settings.get("update_check") and not getattr(sys, "frozen", False):
            self._run(lambda: self._updater().ensure_packs(), done)

    CORE_OWNER: str | None = None           # 0.74.26: "base" / "dev" (BaseApp / DesktopApp) - whose core goes in

    def _core_is_mine(self) -> bool:
        """0.74.26: the core in the game is this app's (core_swap.py's mark; none = the dev app's)."""
        if not self.CORE_OWNER:
            return True
        from . import core_swap
        from .autostart import PROBE_REL, find_ats_dir
        ats = find_ats_dir()
        if ats is None:
            return False
        owner = core_swap.read_owner(ats / PROBE_REL).get("owner") or "dev"
        return owner == self.CORE_OWNER

    def _core_swap(self):
        """0.74.26 (docs/MODULAR_BASE.md): Base and dev on one PC - this app's own core in the game (ATS closed);
        the other app's kept outside the game until it starts again (core_swap.py)."""
        import os
        if not self.CORE_OWNER or os.environ.get("TL_NO_CORE_SWAP"):
            return
        from . import core_swap, updater
        from .autostart import PROBE_REL, find_ats_dir
        try:
            ats = find_ats_dir()
            if ats is None:
                return
            from . import core_fetch
            own = core_fetch.own_core(self.data_dir)      # inside the app (dev addon), else the downloaded one
            if self.CORE_OWNER == "base" and not core_swap.SHIPPED.is_file():
                # 0.74.26: the closed core is not in the installer - fetched now when missing, else checked for a
                # newer one every 6 hours (a Framework update brings its core this way). 2026-11-04: with a paid
                # licence or the dev tier, the FULL core from the licence server instead (core_fetch.download_full)
                full = self._full_core_token()
                if full:
                    self._core_fetch_full_start(full, every=1800 if own is None else 6 * 3600)
                else:
                    self._core_fetch_start(every=1800 if own is None else 6 * 3600)
            if core_swap.ensure(ats / PROBE_REL, self.CORE_OWNER, own, updater.ats_running, log=self._log,
                                kept_first=self.CORE_OWNER == "dev"):
                self.settings.set("probe_dir", str(ats / PROBE_REL))
                from .autostart import refresh_autostart       # our core in: the start with ATS is ours now too
                if refresh_autostart(ats / PROBE_REL):
                    self._log("Start with ATS: pointed at this app")
        except Exception as e:  # noqa: BLE001 - never stops the app; tried again next minute
            self._log(f"Core swap: {e}")

    def _full_core_token(self):
        """2026-11-04 (step 4): a token that gets this PC the full core - the dev tier's early token, else any paid
        addon's licence token (offline-checked). None = the release's (Base) core."""
        try:
            from . import early_access, licences, modules
            d = self._addons_data() if hasattr(self, "_addons_data") else self.data_dir
            if early_access.dev(d):
                return early_access.load(d).get("token")
            for aid in modules.PAID:
                if licences.valid(d, aid) is not None:
                    return (licences.load(d).get(aid) or {}).get("token")
        except Exception:  # noqa: BLE001 - no licence state readable: the Base core
            return None
        return None

    def _core_fetch_full_start(self, token: str, every: float = 1800):
        import time
        if getattr(self, "_core_fetching", False) or time.monotonic() - getattr(self, "_core_fetch_at", -1e9) < every:
            return
        self._core_fetching, self._core_fetch_at = True, time.monotonic()

        def work():
            from . import core_fetch, licences
            try:
                got = core_fetch.download_full(self.data_dir, token, licences.machine_hash(),
                                               log=lambda m: self.root.after(0, lambda: self._log(m)))
                if got is not None:      # 2026-11-08 (phone with 2 pages): into the game now, not at the next minute's tick
                    self.root.after(0, self._core_swap)
            except Exception as e:  # noqa: BLE001 - tried again later; the game keeps the core it has
                msg = f"Core: the full core not downloaded ({type(e).__name__}: {e})"
                self.root.after(0, lambda: self._log(msg))
            finally:
                self._core_fetching = False
        threading.Thread(target=work, daemon=True).start()

    def _core_fetch_start(self, every: float = 1800):
        """0.74.26 (the maintainer 2026-11-03: "the core stays closed"): the core from the newest signed release
        (core_fetch.py), in the background, at most once per `every` seconds. The next swap (ATS closed) puts it in."""
        import time
        if getattr(self, "_core_fetching", False) or time.monotonic() - getattr(self, "_core_fetch_at", -1e9) < every:
            return
        self._core_fetching, self._core_fetch_at = True, time.monotonic()

        def work():
            import json
            from . import core_fetch, updater
            from .release_manifest import core_from
            try:
                u = self._updater()                     # 2026-11-05: the same channel as the app's updates
                token = u._token()
                rel = json.loads(u.fetch(u._api("/latest"), token, "application/vnd.github+json"))
                info = core_from(rel, lambda url, tok, accept: updater._get(url, tok, accept), token)
                if core_fetch.needed(self.data_dir, info):
                    core_fetch.download(self.data_dir, info, lambda url: updater._get(url, token, "application/octet-stream"),
                                        log=lambda m: self.root.after(0, lambda: self._log(m)))
                elif info is None:
                    self.root.after(0, lambda: self._log("Core: the newest release carries no core yet"))
            except Exception as e:  # noqa: BLE001 - tried again later; the game keeps the core it has
                msg = f"Core: not downloaded ({type(e).__name__}: {e})"
                self.root.after(0, lambda: self._log(msg))
            finally:
                self._core_fetching = False
        threading.Thread(target=work, daemon=True).start()

    def _components_tick(self):
        """0.73.31: SPF 1.2.5 + MotionCab (switch cam_motioncab) in the game's plugin folder, kept like the probe.
        Checked every minute; done as soon as ATS is closed (the game holds the DLLs while it runs)."""
        self.root.after(60000, self._components_tick)
        if getattr(self, "_components_busy", False):
            return
        from . import updater
        from .autostart import find_probe_dir
        from .spf_components import Components
        self._core_swap()
        pdir = find_probe_dir(remembered=self.settings.get("probe_dir"))
        if pdir is None:
            return
        plugins = Path(pdir).parents[1]
        if Path(pdir).name == "SPFProbe" and not updater.ats_running():     # 0.74.24: the probe is Trucker Life Core
            from .plugin_housekeeping import migrate_core
            try:
                if migrate_core(plugins, updater.ats_running, log=self._log):
                    pdir = find_probe_dir()
                    if pdir is not None:
                        self.settings.set("probe_dir", str(pdir))
            except Exception as e:  # noqa: BLE001 - never stops the app; tried again next minute
                self._log(f"core rename: {e}")
            if pdir is None:
                return
        if not getattr(self, "_tidied", False) and not updater.ats_running():   # 0.73.78: clean our leftovers, once
            self._tidied = True
            from .plugin_housekeeping import tidy
            try:
                tidy(plugins, log=self._log)
            except Exception as e:  # noqa: BLE001 - housekeeping never stops the app
                self._log(f"housekeeping: {e}")
        comp = Components(plugins, self.data_dir, updater.ats_running, log=self._log)
        # 2026-11-04: MotionCab only with the Walking addon (its helpers come with it); SPF itself always
        want = hasattr(self, "_mc_walk_early") and self.settings.get("cam_motioncab") is not False
        if not comp.todo(want):
            return
        if updater.ats_running():
            if not getattr(self, "_components_said", False):
                self._components_said = True
                self._log(f"Components: {', '.join(comp.todo(want))} - when the game is closed")
            return
        self._components_busy = True

        def done(got, exc):
            self._components_busy = False
            if exc:
                self._log(f"Components: not installed ({exc})")
            elif got:
                self._log(f"Components installed: {', '.join(got)}")
                self._toast(self.t("comp_done", w=", ".join(got)), "road", "bolt", self.t("cam_card"), "info")
        self._run(lambda: comp.ensure(want), done)


    def _prompt_style_tick(self):
        """0.78.2: Settings > General's prompt look -> the core (each game connection, and when it changes)."""
        if not probe_dashboard.state.get("connected"):
            self._prompt_style_sent = None
            return
        v = str(self.settings.get("prompt_style") or "3")
        if v != getattr(self, "_prompt_style_sent", None) and probe_dashboard.send_command(f"PROMPTSTYLE {v}"):
            self._prompt_style_sent = v

    def _after_unpause(self, fn, tries: int = 20):
        """0.74.25.12: the ring paused the game itself - its pick runs once the game runs again (3 s at most)."""
        with probe_dashboard.lock:
            paused = bool((probe_dashboard.state.get("data") or {}).get("game.paused"))
        if not paused or tries <= 0 or not hasattr(self, "root"):
            return fn()
        self.root.after(150, lambda: self._after_unpause(fn, tries - 1))

    def _upd_msg(self, text):
        self.feature_status("updates", text)


    def _game_date(self):
        """The in-game date of the app's calendar (profile creation + days played), None when unknown."""
        if hasattr(self, "_ledger_profile"):                 # the ledger (Real Economy) knows the profile
            try:
                lg = self._ledger_profile(force=getattr(self, "ledger", None) is None)
            except Exception:  # noqa: BLE001 - no profile / ledger yet
                lg = None
            return self._ledger_today(lg) if lg is not None else None
        # 0.74.26: without the ledger (Base) - the profile played last, checked every 2 minutes, and the game's clock
        from .game_calendar import active_profile, date_for
        now = time.monotonic()
        if now - getattr(self, "_gd_checked", -1e9) > 120:
            self._gd_checked = now
            try:
                info = active_profile(self.api.ats_dir)
            except OSError:
                info = None
            self._gd_created = (info or {}).get("created") or getattr(self, "_gd_created", None)
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        return date_for(getattr(self, "_gd_created", None), gt if isinstance(gt, (int, float)) else
                        self.settings.get("last_game_time"))


    # -- test buttons (Settings) --------------------------------------------------
    def _start_test(self, key: str, seconds: float, msg_widget=None):
        import time as _time
        from datetime import datetime, timedelta
        self._tests[key] = _time.monotonic() + seconds
        if key == "needs" and hasattr(self, "needs"):
            self.needs.test_until = self._tests[key]
        if key == "cb" and hasattr(self, "cb"):
            self.cb.next_at = _time.monotonic() + 2
        if msg_widget is not None:
            msg_widget.configure(text=self.t("test_on", t=(datetime.now() + timedelta(seconds=seconds)).strftime("%H:%M")))
        self._log(f"Test mode: {key} for {int(seconds)} s")


    def _speed_text(self, mps):
        if not isinstance(mps, (int, float)):
            return "–"
        return (f"{abs(mps) * 2.23694:.0f} mph" if self.settings.get("fuel_unit") == "gal"
                else f"{abs(mps) * 3.6:.0f} km/h")

    # -- LOGS ---------------------------------------------------------------

    # -- SETTINGS -----------------------------------------------------------


    def _preset_target(self):
        from .presets import Target
        cfg = lambda name: getattr(getattr(self, name, None), "config", None)      # noqa: E731 - None: addon absent
        return Target(self.settings, cfg("needs"), cfg("condition"), cfg("parking"))

    def _preset_save(self, touched):
        if "needs" in touched and hasattr(self, "needs"):
            self.needs.save(self.needs_path)
        if "cond" in touched and hasattr(self, "condition"):
            self.settings.set("condition_cfg", self.condition.config_dict())
        if "park" in touched and hasattr(self, "parking"):
            self.settings.set("parking_cfg", self.parking.config_dict())


    def _fit_wrap_later(self, body):
        """v5: the long hints were written for a 900 px wrap; the settings column is narrower, so they were cut on the
        right. Wrap every multi-line label to the space it really has (once the resizing settles)."""
        job = getattr(body, "_wrap_job", None)
        if job:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        body._wrap_job = self.root.after(120, lambda: self._fit_wrap(body))

    def _fit_wrap(self, body):
        body._wrap_job = None
        try:
            width, left = body.winfo_width(), body.winfo_rootx()
        except tk.TclError:
            return
        if width < 100:
            return

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, (ttk.Label, tk.Label)):
                    try:
                        if not hasattr(c, "_wrap0"):
                            c._wrap0 = int(str(c.cget("wraplength")) or 0)
                        if c._wrap0 > 0:
                            room = width - (c.winfo_rootx() - left) - 36
                            c.configure(wraplength=max(220, min(c._wrap0, room)))
                    except (tk.TclError, ValueError):
                        pass
                walk(c)
        walk(body)


    def _rename_migration(self):
        """0.25: ATS Driver Expenses -> ATS Trucker Life. Old shortcut and autostart follow the new name."""
        def work():
            from . import shortcut
            from .autostart import refresh_autostart
            done = []
            if shortcut.migrate():
                done.append("desktop shortcut")
            # 0.74.26: only while this app's own core is in the game - else the start with ATS would be written to the
            # other app's core (and kept with it); the core swap points it here once our core is in (_core_swap)
            if self._core_is_mine() and refresh_autostart(self.settings.get("probe_dir") or None):
                done.append("start with ATS")
            return done

        def finished(done, exc):
            if done:
                self._log("Renamed to ATS Trucker Life: updated " + ", ".join(done) + ".")
        self._run(work, finished)

    def _probe_dir(self):
        from .autostart import find_probe_dir
        with probe_dashboard.lock:
            probe_log = (probe_dashboard.state.get("data") or {}).get("bank.log")
        found = find_probe_dir(probe_log, self.settings.get("probe_dir") or None)
        if found and str(found) != self.settings.get("probe_dir"):
            self.settings.set("probe_dir", str(found))
        return found


    def _quiet_sync(self):
        """The addons' game-file changes, run while ATS is closed - each addon declares its own CLOSED_STEPS (the
        Quiet game switches, the phone mod, MotionCab's cabin walk...); while ATS runs, CLOSED_WAIT_STEPS and a new
        look every 5 minutes. 2026-11-04 (the maintainer: "the Framework must be empty"): the host names none of them."""
        if getattr(self, "_qg_job", None):
            try:
                self.root.after_cancel(self._qg_job)
            except tk.TclError:
                pass
        self._qg_job = None
        from . import updater
        if updater.ats_running():
            for meth in self._addon_steps("CLOSED_WAIT_STEPS"):
                getattr(self, meth)()
            self._qg_job = self.root.after(300000, self._quiet_sync)
            return
        for meth in self._addon_steps("CLOSED_STEPS"):
            try:
                getattr(self, meth)()
            except Exception as e:  # noqa: BLE001 - one addon's failure never stops the others
                self._log(f"Game files ({meth}): {type(e).__name__}: {e}")


    # economy / price profile


    # driver needs


    def _open_sounds(self):
        self.sounds_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            import os
            os.startfile(str(self.sounds_dir))


    # -- polling ------------------------------------------------------------
    SLOW_TICK_S = 0.15                                        # a part slower than this is reported once a minute

    def _poll(self):
        import time as _time
        t0 = _time.perf_counter()
        try:
            self._poll_step("state", self._poll_once)
            self._poll_step("log", self._log_drain)
            last = getattr(self, "_v5_last", None)
            if last:
                self._poll_step("trail", self._trail_tick, last[0])   # 0.69: the roads you drove (trail.py)
            if hasattr(self, "_live_tick"):
                self._poll_step("live", self._live_tick)
            if hasattr(self, "_glare_tick"):
                self._poll_step("glare", self._glare_tick)        # 0.78.0: the low sun ahead (sun_glare.py)
            if hasattr(self, "_radio_tick"):
                # 0.74.26 (docs/FRAMEWORK.md): its own step - it used to ride on the weather's tick
                self._poll_step("radio", self._radio_tick)        # 0.72: the local radio follows the truck
            from . import feature_addons
            self._poll_step("addons_core", feature_addons.core_off_tick, self)   # the core told what is off
            from . import game_compat
            self._poll_step("compat", game_compat.tick, self)   # 0.77.0: what is off on this ATS build, said once
            self._poll_step("prompt_style", self._prompt_style_tick)   # 0.78.2: the prompts' look to the core
            self._poll_step("web", self._web_feed)
            self._addon_poll("after_web")                      # OSS-11: steps the closed addons declare
            if hasattr(self, "_kit_tick"):
                self._poll_step("kitchen", self._kit_tick)        # 0.74.23.22: the cab kitchen's points, food, cooking
            elif hasattr(self, "_door_tick"):
                self._poll_step("door", self._door_tick)          # 0.74.26: Base - the door / Get up / Sit down (cab_door.py)
            if hasattr(self, "_foot_tick"):
                self._poll_step("foot_fuel", self._foot_tick)          # 2026-11-09: refuel on foot
            if hasattr(self, "_shop_doors_tick"):
                self._poll_step("shop_doors", self._shop_doors_tick)   # 0.74.25.55: [F] Shop at the doors
            if hasattr(self, "_shop_poll"):
                self._poll_step("shop_menu", self._shop_poll)          # 0.74.25.58: the shop menu's clicks
            if hasattr(self, "_screen_tick"):
                self._poll_step("screen", self._screen_tick)      # 0.74.25.32: the in-game page's hidden Edge
            self._addon_poll("after_screen")
            if hasattr(self, "_smoke_tick"):
                self._poll_step("smoke", self._smoke_tick)        # 0.74.23.9: the engine smoke's fault model -> the probe
            if hasattr(self, "_rs_tick"):
                self._poll_step("reshade", self._rs_tick)
            self._poll_step("promo", self._promo_tick)        # 0.74.26: Patreon / Discord / YouTube pop-ups         # 0.74.23.38: ReShade - the looks' block
        finally:
            self._poll_report(_time.perf_counter() - t0)
            self.root.after(1000, self._poll)

    def _addon_steps(self, kind: str) -> list:
        """OSS-11: the steps an addon's mixin declares (BOOT_STEPS: (delay ms, method), POLL_STEPS: (name, method,
        slot), STOP_STEPS: (method, kwargs)), so the Framework runs them without naming any closed feature."""
        out = []
        for cls in type(self).__mro__:
            for step in cls.__dict__.get(kind, ()):
                if step not in out:
                    out.append(step)
        return out

    def _addon_poll(self, slot: str):
        for name, meth, where in self._addon_steps("POLL_STEPS"):
            if where == slot:
                self._poll_step(name, getattr(self, meth))

    def _poll_step(self, name: str, fn, *args):
        """One part of the 1 s poll (0.74.25.35): a part that fails is logged once per new error and never stops the
        parts after it; its time is kept for the once-a-minute slow report."""
        import time as _time
        t0 = _time.perf_counter()
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001 - one part failing never stops the others
            errs = self.__dict__.setdefault("_poll_errs", {})
            msg = f"{type(e).__name__}: {e}"
            if errs.get(name) != msg:
                errs[name] = msg
                import traceback
                where = traceback.extract_tb(e.__traceback__)[-1]
                self._log(f"Poll {name}: {msg} ({Path(where.filename).name}:{where.lineno})")
        finally:
            dt = _time.perf_counter() - t0
            worst = self.__dict__.setdefault("_poll_worst", {})
            if dt > worst.get(name, 0.0):
                worst[name] = dt

    def _poll_report(self, total: float):
        """Once a minute: the parts of the poll that took longer than SLOW_TICK_S (the window freezes while they run)."""
        self._poll_n = getattr(self, "_poll_n", 0) + 1
        worst = self.__dict__.setdefault("_poll_worst", {})
        if total > worst.get("(all)", 0.0):
            worst["(all)"] = total
        if self._poll_n % 60:
            return
        slow = sorted(((v, k) for k, v in worst.items() if v > self.SLOW_TICK_S and k != "(all)"), reverse=True)
        if slow:
            self._log("Slow poll (worst in the last minute): " + ", ".join(f"{k} {v * 1000:.0f} ms" for v, k in slow)
                      + f"; the whole poll {worst['(all)'] * 1000:.0f} ms")
        worst.clear()

    def _poll_once(self):
        with probe_dashboard.lock:
            st = json.loads(json.dumps(probe_dashboard.state, default=str))
            results = probe_dashboard.state.pop("charge_results", [])
        d = st.get("data") or {}
        mp = probe_dashboard.multiplayer() if st.get("connected") else None
        self._v5_last = (d, st, mp)
        if mp != getattr(self, "_mp_logged", None):
            self._mp_logged = mp
            if st.get("connected"):
                self._log(f"Multiplayer: {mp} - all game writes off" if mp else "Single player - game writes allowed")
        status, cands = d.get("bank.status"), d.get("bank.candidates") or []

        self.truck = d.get("truck.id") or self.truck
        pl = d.get("player.status")                  # 0.38: probe 0.5.9 read-only player finder (sleep / driving time)
        if hasattr(self, "_paint_check"):
            self._paint_check(d)
        seen = (pl, d.get("player.last_sleep_time"))
        if pl and seen != getattr(self, "_player_seen", None):
            if getattr(self, "_player_seen", None) is not None:
                self._log(f"Player finder: {pl} ({d.get('player.detail') or ''}); last_sleep_time {d.get('player.last_sleep_time')}, "
                          f"driving_time {d.get('player.driving_time')}, since_break {d.get('player.since_break')}, "
                          f"on_break {d.get('player.on_break')}, game time {d.get('game.time')}")
            self._player_seen = seen
        if st.get("last_error") and st["last_error"] != getattr(self, "_last_err", None):
            self._last_err = st["last_error"]
            self._toast(st["last_error"])
        if hasattr(self, "_charge_tick"):
            self._poll_step("charge", self._charge_tick, results, status, cands)
        if hasattr(self, "_cab_tick"):                     # the cab type and its stock (Driver's needs & Cab life)
            self._poll_step("cab", self._cab_tick, d.get("game.time"))
        self._poll_step("tacho", self._update_tacho, d)
        if hasattr(self, "_free_tick"):
            self._poll_step("free", self._free_tick, d)
        if hasattr(self, "_shop_tick"):
            self._poll_step("shop", self._shop_tick, d)
        if hasattr(self, "_phone_tick"):
            self._poll_step("phone", lambda: self._phone_tick(d, self._last_tacho or {}))
        if hasattr(self, "_job_note_tick"):
            self._poll_step("job_note", self._job_note_tick, d)
        if hasattr(self, "_pending_tick"):
            self._poll_step("pending", self._pending_tick)
        self._eco_ticks = getattr(self, "_eco_ticks", 0) + 1
        if self._eco_ticks % 5 == 0:          # window moved / resized: remember it
            self._remember_window()
        if self._eco_ticks % 60 == 0:
            if hasattr(self, "_apply_economy"):
                self._apply_economy()
        if self.hotkey.poll() and hasattr(self, "_announce_today"):
            self._announce_today()                    # the Tachograph addon: "how much is left today"


    def _run(self, work, done):
        def worker():
            try:
                self.jobs.put((done, work(), None))
            except Exception as exc:  # shown to the user, never swallowed
                self.jobs.put((done, None, exc))
        threading.Thread(target=worker, daemon=True).start()

    def _drain_jobs(self):
        """The background jobs' answers, on the UI thread. 2026-11-05 (the maintainer: "Export diagnostics still says Packing"):
        one answer that raised stopped this loop for good - every later job (the export, the update check) waited
        for ever. Now an answer that fails is logged and shown, and the loop always goes on."""
        try:
            for _ in range(50):
                try:
                    done, result, exc = self.jobs.get_nowait()
                except queue.Empty:
                    break
                try:
                    done(result, exc)
                except Exception as e:  # noqa: BLE001 - one bad answer must not stop the others
                    import traceback
                    self._log(f"A background job's answer failed: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                    try:
                        self._toast(f"{type(e).__name__}: {e}")
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            self.root.after(150, self._drain_jobs)

    def export_diag(self, say=None):
        with probe_dashboard.lock:
            state = json.loads(json.dumps(probe_dashboard.state, default=str))
        dest = Path.home() / "Desktop"
        if not dest.is_dir():
            dest = self.data_dir
        own = str(self.settings.get("diag_dir") or "").strip()   # 0.74.25.5: a folder of your own (e.g. a network share)
        if own:
            try:
                Path(own).mkdir(parents=True, exist_ok=True)
                dest = Path(own)
            except OSError as e:
                self._log(f"Diagnostic: {own} not reachable ({e}) - the Desktop instead")

        def done(result, exc):
            if exc:
                (say or self._toast)(str(exc)); return
            (say or self._toast)(self.t("diag_done", p=result) if say else str(result))
            if sys.platform == "win32" and not own:
                import subprocess
                subprocess.Popen(["explorer", "/select,", str(result)])
        self._run(lambda: export_diagnostics(self.paths, state, dest), done)

    def send_diag(self, say=None):
        """0.76.0 (the maintainer: "can it put the logs straight in Discord?"): Send to Trucker Life support - the same zip as
        Export diagnostics, uploaded once the player confirmed (the caller asks); the zip is not kept on the PC. The
        answer is a ticket code the player posts in #bug-reports."""
        from . import ade
        with probe_dashboard.lock:
            state = json.loads(json.dumps(probe_dashboard.state, default=str))
        out = Path(self.data_dir) / "diag_send"
        say = say or self._toast

        token = None                                     # 2026-11-09: the dev tier sends without the hourly / daily limit
        try:
            from . import early_access
            data = self._addons_data() if hasattr(self, "_addons_data") else self.data_dir
            if early_access.valid(data) and early_access.dev(data):
                token = early_access.load(data).get("token")
        except Exception:  # noqa: BLE001 - no token = the normal limit
            token = None

        def work():
            z = export_diagnostics(self.paths, state, out)
            try:
                return send_diagnostics(z, ade.VERSION, token=token)
            finally:
                try:
                    z.unlink()
                except OSError:
                    pass

        def done(result, exc):
            r = result if isinstance(result, dict) else {}
            if not exc and r.get("ok") and r.get("code"):
                self._log(f"Diagnostics sent to support: {r['code']}")
                say(self.t("diag_sent", c=r["code"]))
                return
            say(self.t({"rate_limited": "diag_wait", "too_big": "diag_big"}.get(r.get("error"), "diag_fail")))
        self._run(work, done)


def _hide_own_console():
    """Hide the console window of a double-clicked frozen EXE, not a console the user opened."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        kernel32, user32 = ctypes.windll.kernel32, ctypes.windll.user32
        pids = (ctypes.c_uint * 8)()
        if kernel32.GetConsoleProcessList(pids, 8) <= 2:
            user32.ShowWindow(kernel32.GetConsoleWindow(), 0)
    except Exception:
        pass


def _windows_certificates() -> None:
    """0.74.26 (the maintainer's PC, Base: "certificate verify failed: unable to get local issuer certificate" for the wind /
    temperature): HTTPS checked by Windows itself, as the browser does (missing intermediates fetched) - truststore
    for every connection of the app; without it, Python's own check as before."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - not installed / not possible: Python's default check
        pass


def run(*, rules_path: Path | None, store_path: Path | None, sessions_dir: Path, ats_dir: Path, log_path: Path,
        app_cls=None) -> int:
    app_cls = app_cls or AppHost
    _hide_own_console()
    _windows_certificates()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None or getattr(sys, "frozen", False):
        sys.stdout = sys.stderr = log
    # 0.74.26: Base passes no rules / store (Real Economy's): the session then only reads the game
    ns = type("Args", (), dict(rules=str(rules_path) if rules_path else None, store=str(store_path) if store_path else None,
                               sessions_dir=str(sessions_dir), no_record=False))()
    probe_dashboard.session = probe_dashboard.make_session(ns)
    threading.Thread(target=probe_dashboard.receiver, daemon=True).start()
    threading.Thread(target=probe_dashboard.dev_inbox, args=(log_path.parent,), daemon=True).start()
    api = _api(rules_path, ats_dir)
    if sys.platform == "win32":
        import ctypes
        try:  # own taskbar icon/grouping instead of python's; the single-instance mutex is taken in ade.cmd_desktop
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ATSDriverExpenses.Companion")
            from . import instance
            if instance._handle is None:      # started without ade.cmd_desktop (tests, tools)
                instance.acquire()
        except Exception:
            pass
    paths = {"log": log_path, "rules": rules_path, "store": store_path,
             "sessions": sessions_dir, "data": log_path.parent,
             "trucks": log_path.parent / "trucks_seen.csv"}
    if _want_hosted(log_path.parent):                # 0.73.80: one in-app WebView2 window, Tk is the hidden engine
        return _run_hosted(api, paths, log, log_path, app_cls)
    root, app, _ = _build_app(api, paths, log, log_path, app_cls)
    root.withdraw()                                  # webview unavailable: v6 / v7 open in an Edge window (fallback)
    root.after(200, app._web_start)
    root.mainloop()
    return 0


class _GameOnlyApi:
    """0.74.26: Base's stand-in for ui_api.UiApi (the rules editor - Real Economy's): only where the game is."""

    def __init__(self, ats_dir):
        self.ats_dir = Path(ats_dir)


def _api(rules_path, ats_dir):
    if rules_path is None:                                 # Base: no rules to edit
        return _GameOnlyApi(ats_dir)
    import importlib
    try:
        UiApi = importlib.import_module(".ui_api", __package__).UiApi        # Real Economy's rules editor
    except ImportError:
        return _GameOnlyApi(ats_dir)
    return UiApi(rules_path=rules_path, ats_dir=ats_dir, port=0, get_session=lambda: probe_dashboard.session)


def _build_app(api, paths, log, log_path, app_cls=None):
    """Build the Tk root and the DesktopApp. Call on the thread that will run root.mainloop()."""
    root = tk.Tk()
    assets = Path(__file__).resolve().parent / "assets"
    try:
        if sys.platform == "win32" and (assets / "icon.ico").is_file():
            root.iconbitmap(default=str(assets / "icon.ico"))
        elif (assets / "icon.png").is_file():
            root.iconphoto(True, tk.PhotoImage(file=str(assets / "icon.png")))
    except tk.TclError:
        pass

    def report(exc_type, exc, tb):
        import traceback
        traceback.print_exception(exc_type, exc, tb, file=log)
        messagebox.showerror("ATS Trucker Life", f"{exc_type.__name__}: {exc}\n\n{log_path}")
    root.report_callback_exception = report
    app = (app_cls or AppHost)(root, api, paths=paths)

    def on_close():
        try:
            app.tacho.save(app.tacho_path)
            if hasattr(app, "duty"):
                app.duty.save(app.duty_path)
            if hasattr(app, "_pretrip_key"):
                app._pretrip_key.stop()
            if hasattr(app, "radio_stop"):
                app.radio_stop()                     # 0.72: the local radio's player thread
            if hasattr(app, "needs"):
                app.needs.save(app.needs_path)
            app._remember_window()
            app.hotkey.stop()
            for meth, kw in app._addon_steps("STOP_STEPS"):    # OSS-11
                getattr(app, meth)(**kw)
            app._web_stop(show_tk=False)
            print(json.dumps(probe_dashboard.session.close(), default=str), file=log)
        finally:
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", on_close)
    app.on_close = on_close                          # 0.38: the updater closes the app cleanly before the restart
    return root, app, on_close


def _want_hosted(data_dir: Path) -> bool:
    """True when a web skin is active and we should host it in one in-app WebView2 window."""
    if os.environ.get("ATS_NO_WINDOWS") == "1":
        return False
    if os.environ.get("ATS_NO_HOSTED") == "1":       # escape hatch: the old separate-window path
        return False
    from .ui_web import WEB_SKINS
    try:
        st = json.loads((Path(data_dir) / "settings.json").read_text(encoding="utf-8"))
        skin = st.get("ui_skin") or "v6"
    except (OSError, ValueError):
        skin = "v6"
    if skin == "v5":                                 # 0.73.80: v5 is retired - it migrates to v6, so host it now
        skin = "v6"
    if skin not in WEB_SKINS:
        return False
    try:
        import webview  # noqa: F401
        import webview.platforms.edgechromium  # noqa: F401  - WebView2 backend must import
    except Exception:                                # noqa: BLE001 - no pywebview / no WebView2: fall back
        return False
    return True


def _run_hosted(api, paths, log, log_path, app_cls=None) -> int:
    """0.73.80: Tk runs as a hidden engine on a background thread; one WebView2 window is the only visible window."""
    import webview
    ready = threading.Event()
    box: dict = {}

    def engine():
        try:
            root, app, on_close = _build_app(api, paths, log, log_path, app_cls)
            app._hosted = True
            root.withdraw()                          # hidden engine - no Tk window ever shows
            skin = app._web_skin()
            if skin not in ("v6", "v7"):
                skin = "v6"
            srv = app._web_engine(skin)
            app._web_shown = skin if srv else None
            box.update(root=root, app=app, on_close=on_close,
                       url=(srv.url(skin) if srv else None))
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc(file=log)
            box["error"] = f"{type(e).__name__}: {e}"
        finally:
            ready.set()
        if box.get("root") is not None:
            box["root"].mainloop()

    t = threading.Thread(target=engine, name="tk-engine", daemon=True)
    t.start()
    if not ready.wait(30) or not box.get("url"):
        err = box.get("error") or "the UI engine did not start"
        log.write(f"Hosted UI failed ({err}) - falling back to the Tk window\n")
        os.environ["ATS_NO_HOSTED"] = "1"            # let a plain Tk/web-window run instead of a dead process
        root, app, _ = _build_app(api, paths, log, log_path, app_cls)
        root.withdraw()                              # 2026-11-10: no v5 any more - the web UI in an Edge window
        root.after(200, app._web_start)
        root.mainloop()
        return 0

    app, root = box["app"], box["root"]
    if sys.platform == "win32":                      # 0.74.9: the taskbar groups us as ourselves, not as "Python"
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TruckerLife.ATS")
        except (OSError, AttributeError):
            pass
    size = _hosted_size(app)
    win = webview.create_window("ATS Trucker Life", box["url"], width=size[0], height=size[1],
                                min_size=(900, 640), background_color="#090B10")
    app._webview_window = win
    done = {"v": False}

    def closed():
        if done["v"]:
            return
        done["v"] = True
        app._host_closing = True                     # the Tk-thread watch loop runs on_close (after() is not thread-safe)
    win.events.closed += closed
    ico = Path(__file__).resolve().parent / "assets" / "icon.ico"   # 0.74.9: our icon on the window and the taskbar
    # a profile on disk (pywebview's default is in memory only): the map's tiles stay cached from one start to the next
    # (the maintainer: "a cache problem"), like the Edge-window profile ui_web.py already keeps
    store = Path(app.data_dir) / "webview"
    webview.start(gui="edgechromium", icon=str(ico) if ico.is_file() else None,   # blocks until the window closes
                  private_mode=False, storage_path=str(store))
    t.join(timeout=6)
    return 0


def _hosted_size(app) -> tuple[int, int]:
    w = app.settings.get("window") or {}
    import re as _re
    m = _re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", w.get("geometry") or "")
    if m:
        return max(900, int(m.group(1))), max(640, int(m.group(2)))
    return 1440, 900
