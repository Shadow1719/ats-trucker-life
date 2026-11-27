"""Who else is in the game's plugins folder (Settings > Mods > "Mods found"): the plugins folder of the game in use and
the status line filled at start, so the card says the truth before any click (mods_detect.py does the scan)."""
from __future__ import annotations

from pathlib import Path

from . import mods_detect


class ModsFoundMixin:
    BOOT_STEPS = ((11000, "_mods_boot"),)             # host._addon_steps: who else is in the game folder

    def _mods_plugins(self):
        """The plugins folder of the game in use: where our core is installed first, else the Steam install's."""
        from . import game_plugins as gp
        probe = self.settings.get("probe_dir") or None
        try:
            if probe:
                p = Path(probe).parents[1]
                if p.name == "plugins" and p.is_dir():
                    return p
            return gp.plugins_dir(probe_dir=probe)
        except Exception:  # noqa: BLE001 - a status line never fails for this
            return None

    def _mods_status(self) -> str:
        return self.feature_status("mods_found", mods_detect.summary(mods_detect.scan(self._mods_plugins()), self.t("mf_none")))

    def _mods_boot(self):
        """At start: the status line filled; logged once when another plugin is there."""
        try:
            found = self._mods_status()
            if found != self.t("mf_none"):
                self._log("Mods in the game folder: " + found)
        except Exception as exc:  # noqa: BLE001 - never at the cost of the start
            self._log(f"Mods scan: {type(exc).__name__}: {exc}")
