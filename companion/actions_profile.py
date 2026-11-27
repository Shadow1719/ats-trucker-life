"""0.74.26 (docs/MODULAR_BASE.md): the old Tk save editor (dev; the new profile / Start game: profile_ui.py since 2026-11-06) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations




class ProfileActionsMixin:
    """2026-11-10: its old Tk save editor tab went with v5; the unlocks card (cards()) stays."""

# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, Feature
    return [
        (57, Feature("unlocks", "money", "unlocks_card", "unlocks_hint",
                fields=(B("s.unlock_cities", "unlock_cities"), B("s.unlock_dealers", "unlock_dealers"),
                        B("s.unlock_skills", "unlock_skills")),
                actions=(("unlock_apply", "unlock_apply"),), status=True, debug=True)),  # 0.73.82: save editor - unlock a profile
    ]
