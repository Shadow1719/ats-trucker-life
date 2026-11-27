"""The app's side of TruckerLifeLook (our graphics plugin, a separate DLL): its weather file and the defroster.

the maintainer 2026-11-10: "aburul il putem face "dinamic" in functie de vremea (umiditate si temp) de afara si te pozitia geamului.
vreau sa aiba o utilitate si defrostul de pe geam ..." -> Look fogs / ices the glass from the outside air; it reads
    <game>/bin/win_x64/plugins/spfPlugins/TruckerLifeLook/look_weather.txt
"key = value" lines, written whole (a temporary file, then replaced), every 30 s and at once when the defroster flips:
    temp = -7.5        outside air, C (our temperature: live weather's when it is on, else the game's)
    dew = -9.4         dew point, C (MET Norway's / the model's current; left out when we have none - Look derives it)
    rain = 0.6         0..1, the game's rain now
    defrost = 1        0 / 1, the ring's "Defroster" (Look also has its own key, Ctrl+Alt+Home)
    time = 1794312345  unix seconds (Look ignores a file older than 30 min)
Nothing is written when Look is not installed (no folder)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from . import probe_dashboard

LOOK_DIR = "TruckerLifeLook"
FILE = "look_weather.txt"
EVERY = 30.0


def look_folder(probe_dir) -> Path | None:
    """Look's folder next to the core's (spfPlugins/TruckerLifeLook), or None when it is not installed."""
    if not probe_dir:
        return None
    p = Path(probe_dir).parent / LOOK_DIR
    return p if p.is_dir() else None


def weather_text(temp, dew, rain, defrost: bool, now: float) -> str:
    def num(v):
        return isinstance(v, (int, float)) and v == v and abs(v) < 200
    lines = []
    if num(temp):
        lines.append(f"temp = {float(temp):.1f}")
    if num(dew) and (not num(temp) or dew <= temp + 0.5):
        lines.append(f"dew = {float(dew):.1f}")
    r = float(rain) if num(rain) else 0.0
    lines.append(f"rain = {max(0.0, min(1.0, r)):.2f}")
    lines.append(f"defrost = {1 if defrost else 0}")
    lines.append(f"time = {int(now)}")
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, text: str) -> bool:
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


class LookLinkMixin:
    POLL_STEPS = (("look", "_look_tick", "after_web"),)

    def _look_dir(self):
        return look_folder(self.settings.get("probe_dir"))

    def look_installed(self) -> bool:
        return self._look_dir() is not None

    def _look_tick(self, force: bool = False):
        now = time.monotonic()
        if not force and now - getattr(self, "_look_at", -1e9) < EVERY:
            return
        self._look_at = now
        folder = self._look_dir()
        if folder is None:
            return
        d = probe_dashboard.telemetry()
        temp = self.temp_now(d) if hasattr(self, "temp_now") else d.get("world.temperature")
        om = getattr(self, "_om_last", None) or {}
        text = weather_text(temp, om.get("dew"), d.get("world.rain"), bool(self.settings.get("look_defrost")), time.time())
        if write_atomic(folder / FILE, text) and not getattr(self, "_look_said", False):
            self._look_said = True
            self._log(f"Look: the weather file for the glass ({folder / FILE}): " + " ".join(text.split("\n")[:3]))

    def look_defrost_toggle(self) -> bool:
        """The ring's "Defroster": on / off, the file at once (Look applies a change)."""
        on = not bool(self.settings.get("look_defrost"))
        self.settings.set("look_defrost", on)
        self._log(f"Look: defroster {'on' if on else 'off'}")
        self._look_tick(force=True)
        return True
