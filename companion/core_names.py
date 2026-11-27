"""0.74.24 (the maintainer 2026-10-30: "rename the probe, both the names you see and the internal ones"): the in-game half of
Trucker Life is **Trucker Life Core**. One place for its names:

* the SPF plugin name = its folder = its DLL = its log: spfPlugins/TruckerLifeCore/TruckerLifeCore.dll,
  logs/TruckerLifeCore.log; SPF keeps its keys under "TruckerLifeCore.<group>" in config/settings.json and its on / off
  under settings.plugin_states.TruckerLifeCore in spfAssets/config/framework_settings.json;
* up to core 0.9.5 (app 0.74.23.43) it was "SPFProbe" - plugin_housekeeping.migrate_core moves such a folder over,
  keys and settings included, with ATS closed.
"""
from __future__ import annotations

from pathlib import Path

CORE = "TruckerLifeCore"                 # SPF plugin name, folder, DLL and log stem
CORE_DLL = CORE + ".dll"
CORE_LOG = CORE + ".log"
CORE_DISPLAY = "Trucker Life Core"
LEGACY = "SPFProbe"                      # the name up to core 0.9.5
LEGACY_DLL = LEGACY + ".dll"
LEGACY_LOG = LEGACY + ".log"


def core_folder(plugins_dir: Path) -> Path:
    """Where the core lives: the new folder, or - until the move happened - an old SPFProbe one."""
    new = Path(plugins_dir) / "spfPlugins" / CORE
    old = Path(plugins_dir) / "spfPlugins" / LEGACY
    return old if (not new.is_dir() and old.is_dir()) else new


def core_dll(folder: Path) -> Path:
    """The DLL in a core folder (either name)."""
    folder = Path(folder)
    for name in (CORE_DLL, LEGACY_DLL):
        if (folder / name).is_file():
            return folder / name
    return folder / CORE_DLL

