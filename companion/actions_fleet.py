"""0.74.26 (docs/MODULAR_BASE.md): the settings side of the fleet addon."""
from __future__ import annotations



class FleetActionsMixin:
    """2026-11-10: its old Tk fleet tab went with v5; the fleet card (cards()) stays."""

# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, Feature, K
    return [
        (32, # 0.74.11: Fleet F1 - the game's fleet in a window over the game (fleet_ui.py, probe fleet.hpp)
        Feature("fleet", "general", "fleet_title", "fleet_hint", on="s.fleet_overlay",
                fields=(K("s.fleet_key", "fleet_k"), B("s.fleet_pause", "fleet_c_pause")),
                tags=("fleet", "drivers", "company", "garage", "hired", "my drivers"))),
    ]
