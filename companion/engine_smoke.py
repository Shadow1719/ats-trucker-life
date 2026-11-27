"""0.74.23.9: the engine smoke, live (the maintainer 2026-10-28: "after X engine damage it starts smoking", "different smoke
colours", in-house). Three layers, one owner each:

* the SMOKE itself is drawn by the game's particle system from an exhaust locator (our mod part, smoke_mod.py);
* its RATE is MODGuard's when that free plugin is installed (load, turbo, wear - its own settings file
  `<plugins>/moddir.txt`, section [control], which it re-reads while running), else the hookup emits steadily;
* its COLOUR and OPACITY are ours: this module's fault model decides, the probe paints the sprite (smoke_tex.hpp,
  "SMOKE set r= g= b= a=").

The fault model (deterministic;  section 6 for the physics): the engine's wear (telemetry, 0..1) makes a
fault ELIGIBLE above `wear_on` and clears it below `wear_off` (hysteresis), after `sustain_s` seconds of readings. Which
fault develops is random in real life, so it is drawn ONCE when the fault latches (oil burning 50 %, fuel / injection
35 %, coolant 15 %) and kept until the repair (wear back under wear_off), never re-rolled per frame. Colour = the fault:
white = coolant, blue-grey = oil, charcoal = fuel. Severity grows with the wear above the threshold; black smoke needs
demand (throttle, smoothed: attack 0.5 s, release 2 s), coolant and oil smoke show a little at idle too; the engine off
= no smoke at once. The app sends the probe a new colour / opacity only when it changed."""
from __future__ import annotations

import random
import shutil
import time
from pathlib import Path

from .ini_text import ini_get, ini_section_of, ini_set

MARK = "Trucker Life"
COLOURS = {"coolant": (0.92, 0.92, 0.90), "oil": (0.55, 0.62, 0.78), "fuel": (0.10, 0.10, 0.10)}
OPACITY = {"coolant": 0.45, "oil": 0.35, "fuel": 0.55}
FAULT_ODDS = (("oil", 50), ("fuel", 35), ("coolant", 15))
DEFAULTS = {
    "on": False,              # the whole thing (the probe's swap follows it)
    "fault": "auto",          # auto = drawn when the fault latches; or forced: coolant / oil / fuel
    "wear_on": 25,            # % engine wear: a fault becomes possible
    "wear_off": 20,           # % engine wear: a repair clears it (below this)
    "sustain_s": 3,           # seconds of readings above wear_on before it latches
    "density": 100, "size": 100, "rise": 100,     # the part's generators (%), rebuilt with Generate
    "mg_smoke": True,         # MODGuard's [control] smoke= (its spawn control on/off)
    "mg_model": "real",       # MODGuard's smoke_model: real (load + turbo) / classic (pedal)
    "mg_threshold": 45,       # MODGuard's smoke_throttle_threshold (%)
    "mg_gain": 250,           # MODGuard's smoke_real_gain_pct
    "mg_offline": False,      # MODGuard's conflict_list_url= empty (no download at the game's start). Off by default
                              # since 0.74.23.11: that list is ITS safety net against plugins it clashes with
    "normal": True,           # the healthy engine's smoke too (start vapour, throttle puffs, a haze under load)
}
LIMITS = {"wear_on": (5, 80), "wear_off": (0, 79), "sustain_s": (1, 10), "density": (30, 250), "size": (50, 200),
          "rise": (30, 200), "mg_threshold": (0, 100), "mg_gain": (50, 500)}
MG_DLL = "MODGuard.dll"
MG_INI = "moddir.txt"
PM389 = "PM_389_Smoke.zip"
PACK_DIR = "smoke_system"     # under the app's data folder, from the smoke_system data pack


def settings(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for k, d in DEFAULTS.items():
        v = raw.get(k, d)
        if isinstance(d, bool):
            out[k] = bool(v)
        elif k in LIMITS:
            try:
                out[k] = min(max(int(float(v)), LIMITS[k][0]), LIMITS[k][1])
            except (TypeError, ValueError):
                out[k] = d
        elif k == "fault":
            out[k] = v if v in ("auto", "coolant", "oil", "fuel") else "auto"
        elif k == "mg_model":
            out[k] = v if v in ("real", "classic") else "real"
    if out["wear_off"] >= out["wear_on"]:
        out["wear_off"] = max(LIMITS["wear_off"][0], out["wear_on"] - 5)
    return out


def draw_fault(rng=None) -> str:
    """Which fault develops: a weighted draw, once per latch."""
    r = (rng or random).uniform(0, 100)
    acc = 0
    for name, odds in FAULT_ODDS:
        acc += odds
        if r < acc:
            return name
    return FAULT_ODDS[-1][0]


class Model:
    """The fault's state: fed one reading a second; says the colour and opacity to paint."""

    def __init__(self, cfg: dict, state: dict | None = None, rng=None):
        self.cfg = cfg
        st = state or {}
        self.fault = st.get("fault") if st.get("fault") in COLOURS else None
        self.since = float(st.get("since") or 0)
        self.above_s = 0.0
        self.demand = 0.0
        self.rng = rng
        self.was_on, self.started, self.cold_s, self.cold_a, self.puff, self.last_t = False, None, None, 0.0, 0.0, 0.0

    def state(self) -> dict:
        return {"fault": self.fault, "since": self.since}

    def feed(self, wear, throttle, engine_on: bool, dt: float = 1.0, now: float | None = None) -> tuple:
        """One reading. Returns (r, g, b, alpha): alpha 0 = nothing to paint."""
        now = time.time() if now is None else now
        cfg = self.cfg
        w = None if wear is None else min(max(float(wear), 0.0), 1.0)
        on_at, off_at = cfg["wear_on"] / 100.0, cfg["wear_off"] / 100.0
        if w is None:                                      # no telemetry: nothing changes, nothing painted
            return (0.5, 0.5, 0.5, 0.0)
        if self.fault and w < off_at:                      # repaired
            self.fault, self.since, self.above_s = None, 0.0, 0.0
        if not self.fault:
            if w >= on_at:
                self.above_s += dt
                if self.above_s >= cfg["sustain_s"]:
                    self.fault = cfg["fault"] if cfg["fault"] != "auto" else draw_fault(self.rng)
                    self.since = now
            else:
                self.above_s = 0.0
        # demand: the throttle smoothed, attack 0.5 s, release 2 s
        t = 0.0 if throttle is None else min(max(float(throttle), 0.0), 1.0)
        k = (1 - 0.5 ** (dt / 0.5)) if t > self.demand else (1 - 0.5 ** (dt / 2.0))
        self.demand += (t - self.demand) * k
        healthy = self._normal(w, t, engine_on, dt, now)
        if not self.fault or not engine_on:
            if cfg.get("normal") and not self.fault:
                return healthy
            return COLOURS.get(self.fault or "oil") + (0.0,)
        sev = min(max((w - on_at) / max(1.0 - on_at, 1e-6), 0.0), 1.0)
        sev = 0.25 + 0.75 * sev                             # a latched fault is visible from the start
        inten = sev * self.demand if self.fault == "fuel" else sev * (0.35 + 0.65 * self.demand)
        return COLOURS[self.fault] + (round(OPACITY[self.fault] * inten, 3),)


    def _normal(self, w: float, t: float, engine_on: bool, dt: float, now: float) -> tuple:
        """0.74.23.18: a healthy diesel's smoke (ours does all of it). White vapour for a
        while after a start (longer on a worn engine), a grey puff when the throttle jumps (turbo lag), a thin haze
        under load that grows with the wear below the fault threshold. The amounts are drawn from ranges per start /
        per puff - real engines never smoke the same twice."""
        rng = self.rng or random
        if not engine_on:
            self.was_on, self.puff, self.last_t = False, 0.0, 0.0
            return (0.5, 0.5, 0.5, 0.0)
        if not self.was_on:
            self.was_on, self.started = True, now
            self.cold_s = rng.uniform(60, 180) * (1 + w)
            self.cold_a = rng.uniform(0.12, 0.22)
        self.puff *= 0.5 ** (dt / 0.8)                     # the last puff fades, then a new jump puffs at full
        if t - self.last_t > 0.35:
            self.puff = max(self.puff, rng.uniform(0.08, 0.16))
        self.last_t = t
        el = now - (self.started if self.started is not None else now)
        cold = self.cold_a * max(0.0, 1 - el / self.cold_s) if self.cold_s else 0.0
        haze = self.demand * (0.01 + 0.08 * min(w / max(self.cfg["wear_on"] / 100.0, 1e-6), 1.0))
        grey = max(self.puff, haze)
        if cold >= grey:
            return (0.90, 0.90, 0.88, round(cold, 3))
        return (0.32, 0.32, 0.32, round(grey, 3))


# -- MODGuard (optional): its presence, its settings file, the install of its files from our data pack --------------
def modguard(plugins: Path | None) -> dict:
    """{"dll": Path|None, "ini": Path|None} in the game's plugins folder."""
    if not plugins:
        return {"dll": None, "ini": None}
    dll = Path(plugins) / MG_DLL
    ini = Path(plugins) / MG_INI
    return {"dll": dll if dll.is_file() else None, "ini": ini if ini.is_file() else None}


MG_KEYS = (("mg_smoke", "control", "smoke"), ("mg_model", "control", "smoke_model"),
           ("mg_threshold", "control", "smoke_throttle_threshold"), ("mg_gain", "control", "smoke_real_gain_pct"),
           ("mg_offline", "control", "conflict_list_url"))


def mg_value(key: str, cfg: dict) -> str:
    if key == "mg_smoke":
        return "1" if cfg["mg_smoke"] else "0"
    if key == "mg_model":
        return cfg["mg_model"]
    if key == "mg_threshold":
        return f"{cfg['mg_threshold'] / 100.0:.2f}"
    if key == "mg_gain":
        return str(int(cfg["mg_gain"]))
    return ""                                              # mg_offline: the URL emptied


def mg_plan(text: str, cfg: dict) -> tuple[str, list]:
    """MODGuard's file with our settings in it (only the lines that differ); a line we add carries our mark."""
    changed = []
    for key, sec, name in MG_KEYS:
        if key == "mg_offline" and not cfg["mg_offline"]:
            continue                                       # we never put a URL back
        want = mg_value(key, cfg)
        sec_now = ini_section_of(text, name) or sec
        have = ini_get(text, sec_now, name)
        if have is not None and have.strip() == want:
            continue
        text = ini_set(text, sec_now, name, want, mark=MARK)
        changed.append(name)
    return text, changed


def mg_write(ini: Path, cfg: dict) -> list:
    raw = ini.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    new, changed = mg_plan(text, cfg)
    if changed:
        backup = ini.with_name(ini.name + ".tl-backup")
        if not backup.exists():
            backup.write_bytes(raw)
        ini.write_bytes(new.encode("utf-8"))
    return changed


def zeemods(plugins: Path | None) -> Path | None:
    """0.74.23.11 (the maintainer, the first night: "no sound at all... it clashes with ZeeMods"): ZeeMods' audio plugin, which
    works the game's FMOD like MODGuard does - the two cannot share it. Any plugin DLL named after ZeeMods."""
    if not plugins or not Path(plugins).is_dir():
        return None
    for p in sorted(Path(plugins).glob("*.dll")):
        if "zee" in p.name.lower():
            return p
    return None


def install(pack_dir: Path, plugins: Path, mods: Path) -> dict:
    """MODGuard.dll into the plugins folder (not next to ZeeMods' audio plugin), PM_389_Smoke.zip into the mod folder,
    from the data pack's folder. Nothing is overwritten; what is already there stays."""
    out = {"dll": None, "mod": None, "missing": [], "zeemods": zeemods(plugins)}
    for name, dst_dir, key in ((MG_DLL, plugins, "dll"), (PM389, mods, "mod")):
        src = Path(pack_dir) / name
        if not src.is_file():
            out["missing"].append(name)
            continue
        dst = Path(dst_dir) / name
        if dst.is_file():
            out[key] = "present"
            continue
        if key == "dll" and out["zeemods"]:
            out[key] = "skipped_zeemods"
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        out[key] = "installed"
    return out


def mg_off(plugins: Path) -> dict:
    """MODGuard out of the game's way, nothing deleted: its DLL renamed to MODGuard.dll.off (the game loads only *.dll)
    and its settings file put back as it was before we first wrote it."""
    out = {"dll": None, "ini": None}
    dll = Path(plugins) / MG_DLL
    if dll.is_file():
        off = dll.with_name(MG_DLL + ".off")
        if off.exists():
            off.unlink()
        dll.rename(off)
        out["dll"] = "off"
    elif dll.with_name(MG_DLL + ".off").is_file():
        out["dll"] = "already off"
    ini = Path(plugins) / MG_INI
    backup = ini.with_name(ini.name + ".tl-backup")
    if backup.is_file():
        shutil.copyfile(backup, ini)
        backup.unlink()
        out["ini"] = "restored"
    return out


def mg_on(plugins: Path) -> bool:
    """The DLL back (MODGuard.dll.off -> MODGuard.dll)."""
    off = Path(plugins) / (MG_DLL + ".off")
    dll = Path(plugins) / MG_DLL
    if off.is_file() and not dll.exists():
        off.rename(dll)
        return True
    return False


class EngineSmokeMixin:
    """The app's half: the model fed from the poll, the probe told, MODGuard's file kept to our dials."""

    def _smoke_cfg(self) -> dict:
        return settings(self.settings.get("engine_smoke_cfg"))

    # 0.74.23.41 (an audit): a latched fault belongs to ONE truck of one profile - engine_smoke_state is
    # {vehicle id: state} (maintenance.vehicle_id); another truck starts clean, the first one keeps its fault
    def _smoke_vid(self) -> str:
        from .maintenance import vehicle_id
        lg = getattr(self, "ledger", None)
        cab = getattr(self, "cab", None) or {}
        return vehicle_id(lg.profile if lg is not None else None,
                          (getattr(self, "_fleet", None) or {}).get("player_truck"), cab.get("model"))

    def _smoke_states(self) -> dict:
        st = self.settings.get("engine_smoke_state") or {}
        if "fault" in st:                                  # one global state (before 0.74.23.41): this truck's now
            st = {self._smoke_vid(): st}
        return dict(st)

    def _smoke_state(self) -> dict:
        return self._smoke_states().get(self._smoke_vid()) or {}

    def _smoke_store(self, state: dict) -> None:
        st = self._smoke_states()
        st[getattr(self, "_smoke_m_vid", None) or self._smoke_vid()] = state
        self.settings.set("engine_smoke_state", st)

    def _smoke_model(self) -> Model:
        m = getattr(self, "_smoke_m", None)
        cfg = self._smoke_cfg()
        vid = self._smoke_vid()
        if m is None or vid != getattr(self, "_smoke_m_vid", None):
            m = self._smoke_m = Model(cfg, self._smoke_states().get(vid))
            self._smoke_m_vid = vid
            self._smoke_sent = None
        else:
            m.cfg = cfg
        return m

    def _smoke_send(self, line: str) -> bool:
        from . import probe_dashboard
        try:
            return bool(probe_dashboard.send_command(line))
        except Exception:  # noqa: BLE001 - the probe may be away
            return False

    def _smoke_tick(self):
        """From the poll, once a second."""
        cfg = self._smoke_cfg()
        if not cfg["on"]:
            if getattr(self, "_smoke_sent", None) is not None:
                self._smoke_send("SMOKE off")
                self._smoke_sent = None
            return
        d = (getattr(self, "_v5_last", None) or ({},))[0] or {}
        m = self._smoke_model()
        before = m.state()
        rgba = m.feed(d.get("truck.wear.engine"), d.get("truck.input.throttle"), d.get("truck.engine.enabled") is not False)
        after = m.state()
        if after != before:
            self._smoke_store(after)
            if after["fault"] and not before["fault"]:
                self._log(f"Engine smoke: a fault latched - {after['fault']} (engine wear {round(float(d.get('truck.wear.engine') or 0) * 100)} %)")
            elif before["fault"] and not after["fault"]:
                self._log("Engine smoke: repaired - the smoke clears")
        sent = getattr(self, "_smoke_sent", None)
        now = time.monotonic()
        if sent is None:
            self._smoke_send("SMOKE on")
        if sent is None or max(abs(a - b) for a, b in zip(sent[0], rgba)) > 0.02 or now - sent[1] > 20:
            if self._smoke_send(f"SMOKE set r={rgba[0]:.2f} g={rgba[1]:.2f} b={rgba[2]:.2f} a={rgba[3]:.2f}"):
                self._smoke_sent = (rgba, now)

    def _smoke_apply(self, key=None):
        """After a change on the card: the switch to the probe, MODGuard's dials into its file."""
        cfg = self._smoke_cfg()
        if key in (None, "smoke.on"):
            self._smoke_sent = None                        # the next tick sends on / off and the colour
            if not cfg["on"]:
                self._smoke_send("SMOKE off")
        if key is None or str(key).startswith("smoke.mg_"):
            self._smoke_mg_write(cfg)
        if key == "smoke.fault" and getattr(self, "_smoke_m", None) is not None and self._smoke_m.fault and cfg["fault"] != "auto":
            self._smoke_m.fault = cfg["fault"]            # a forced colour takes over a latched fault
            self._smoke_store(self._smoke_m.state())
        return self.feature_status("engine_smoke", self._smoke_status())

    def _smoke_plugins(self):
        return self._mods_plugins() if hasattr(self, "_mods_plugins") else None

    def _smoke_mg_write(self, cfg: dict) -> str:
        mg = modguard(self._smoke_plugins())
        if not mg["ini"]:
            return ""
        try:
            changed = mg_write(mg["ini"], cfg)
        except OSError as exc:
            self._log(f"Engine smoke: MODGuard's file: {exc}")
            return str(exc)
        if changed:
            self._log("Engine smoke: MODGuard's " + ", ".join(changed) + " written (it re-reads its file while running)")
        return ", ".join(changed)

    def _smoke_status(self) -> str:
        cfg = self._smoke_cfg()
        mg = modguard(self._smoke_plugins())
        m = getattr(self, "_smoke_m", None)
        st = self._smoke_state()
        parts = [self.t("es_on") if cfg["on"] else self.t("es_off")]
        if st.get("fault"):
            parts.append(self.t("es_fault_" + st["fault"]))
        else:
            parts.append(self.t("es_no_fault"))
        if m is not None and getattr(self, "_smoke_sent", None):
            parts.append(self.t("es_paint", a=round(self._smoke_sent[0][3] * 100)))
        zee = zeemods(self._smoke_plugins())
        if mg["dll"] and zee:
            parts.append(self.t("es_mg_zee", z=zee.name))          # both on FMOD: the sound goes - say it loud
        else:
            parts.append(self.t("es_mg_yes") if mg["dll"] else self.t("es_mg_no"))
        return " · ".join(parts)

    def _smoke_mg_off(self) -> str:
        plugins = self._smoke_plugins()
        if not plugins:
            return self.feature_status("engine_smoke", self.t("es_no_game"))
        try:
            r = mg_off(plugins)
        except OSError as exc:
            return self.feature_status("engine_smoke", str(exc))
        self._log(f"Engine smoke: MODGuard {r['dll'] or 'not there'}, its file {r['ini'] or 'untouched'}")
        return self.feature_status("engine_smoke", self.t("es_mg_off_done") + " " + self._smoke_status())

    def _smoke_mg_on(self) -> str:
        plugins = self._smoke_plugins()
        if not plugins:
            return self.feature_status("engine_smoke", self.t("es_no_game"))
        ok = mg_on(plugins)
        self._log("Engine smoke: MODGuard " + ("back on" if ok else "not switched (no .off file, or the DLL is there)"))
        return self.feature_status("engine_smoke", self._smoke_status())

    def _smoke_repair(self) -> str:
        m = self._smoke_model()
        m.fault, m.since, m.above_s = None, 0.0, 0.0
        self._smoke_store(m.state())
        self._smoke_sent = None
        self._log("Engine smoke: fault cleared by hand")
        return self.feature_status("engine_smoke", self._smoke_status())

    def _smoke_look(self, preset: str) -> str:
        """A look at one colour in the game, now (a test: the model takes over at the next tick with smoke on)."""
        self._smoke_send("SMOKE on")
        self._smoke_send("SMOKE preset " + preset)
        self._smoke_sent = ((0, 0, 0, -1), time.monotonic())   # forces a resend when the model speaks again
        return self.feature_status("engine_smoke", self.t("es_look", p=preset))

    def _smoke_install(self) -> str:
        plugins = self._smoke_plugins()
        if not plugins:
            return self.feature_status("engine_smoke", self.t("es_no_game"))
        from .economy_mod import MODS
        pack = Path(self.data_dir) / PACK_DIR if hasattr(self, "data_dir") else None
        if not pack or not pack.is_dir():
            return self.feature_status("engine_smoke", self.t("es_no_pack"))
        r = install(pack, plugins, MODS)
        if r["missing"]:
            return self.feature_status("engine_smoke", self.t("es_no_pack"))
        self._log(f"Engine smoke: MODGuard {r['dll']}, PM 389 Smoke {r['mod']}" + (f" (ZeeMods: {r['zeemods'].name})" if r["zeemods"] else ""))
        mg = modguard(plugins)
        if mg["ini"]:
            self._smoke_mg_write(self._smoke_cfg())
        if r["dll"] == "skipped_zeemods":
            return self.feature_status("engine_smoke", self.t("es_installed_zee", mod=r["mod"], z=r["zeemods"].name))
        return self.feature_status("engine_smoke", self.t("es_installed", dll=r["dll"], mod=r["mod"]))


# 0.74.26 (docs/MODULAR_BASE.md): the engine smoke's settings store - next to it since 2026-11-06 (it was in
# actions_mods.py, which made the Game mods addon carry the whole smoke)
def _smoke(a):
    return settings(a.settings.get("engine_smoke_cfg")), dict(DEFAULTS), "engine_smoke_cfg"


def _register_store():
    from . import settings_store
    settings_store.dict_store("smoke", _smoke)


_register_store()
