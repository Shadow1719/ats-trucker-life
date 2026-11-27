"""0.74.26 (docs/MODULAR_BASE.md): the settings-side code of Sleep anywhere (free addon) - moved out of settings_store.py
word for word, so an app without this mixin has none of it."""
from __future__ import annotations


class SleepActionsMixin:

    def _sleep_ours(self):
        """0.74.23.33 (the maintainer: "X > sleep opens the vanilla radio and does not sleep"): the ring's sleep sent another
        plugin's rest key, which reached the game's radio. Once: our own sleep anywhere (the hours dial), on; MotionCab's
        stand-up (no key any more) out of the X ring."""
        if self.settings.get("sleep_ours_v1"):
            return
        from .edition import edition
        if edition() == "base":                          # 0.74.26: no sleep in Base
            return
        try:
            self.set_value("sleep", "duty.sleep_enabled", True)
        except Exception as e:  # noqa: BLE001
            self._log(f"Sleep: not switched on ({type(e).__name__}: {e})")
        items = self.settings.get("radial_x_items")
        if isinstance(items, list):
            self.settings.set("radial_x_items", [i for i in items if str(i).lstrip("-") != "mc_seat"])
        self.settings.set("sleep_ours_v1", True)
        self._log("Sleep: ours (the hours dial) - MotionCab's seat item out of the ring")


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, Feature, K, N
    return [
        (30, Feature("sleep", "driver", "sleep_card", "sleep_hint", on="duty.sleep_enabled",
                fields=(N("duty.sleep_hours", "duty_n_sleep_hours", 1, 14), K("duty.sleep_key", "duty_n_sleep_key"),
                        B("s.sleep_menu", "sleep_c_menu"),    # 0.74.16: ONE sleep menu - ours, also at the game's sleep spots
                        B("s.sleep_motel_room", "sleep_c_motel"),   # 0.74.17: a motel = a paid room (sleep_place.py)
                        N("s.sleep_motel_usd", "sleep_n_motel", 0, 500, 5, "$")),
                tags=("bunk", "rest"))),
    ]
