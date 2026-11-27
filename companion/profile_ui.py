"""2026-11-06 (the maintainer: "all the addons ready for the next update"): the Save editor & new profile addon's web part,
moved word for word out of actions_profile.py - Start the game from the app, and carry the keys, the graphics settings
and the mod order of a profile to a new one (Save on the old profile, make the new one in game, play it once, Apply).
The old Tk save editor (money / XP) stays in actions_profile.py (dev)."""
from __future__ import annotations

import time


class ProfileSetupMixin:
    ACTION_HANDLERS = ((933, '_act_profile_933'),)

    def _act_profile_933(self, fid, action, arg):
        if not (action in ("start_game", "pcfg_save", "pcfg_apply")):
            return False
        self.feature_status(fid, self._profile_setup(action))
        return True

    def _profile_setup(self, action: str) -> str:
        """0.73.83: carry controls + graphics + mod order to a new ATS profile, and the Start-game button.
        Save snapshots the active (most-recently-played) profile; Apply writes it back to the active profile -
        so the flow is: Save on the old profile, make a new one in game, play it once, then Apply."""
        from pathlib import Path

        from . import autostart, profile_config as pc
        if action == "start_game":
            st = self._mods_stale() if hasattr(self, "_mods_stale") else None
            if st and time.time() - getattr(self, "_play_warned", 0) > 60:   # 0.74.9: old mods - warn once, 2nd press plays
                self._play_warned = time.time()
                self._web_mods = {"from": st[0], "to": st[1]}
                if hasattr(self, "_web_feed"):
                    self._web_feed(force=True)
                return self.t("np_play_mods", a=st[0], b=st[1])
            return {"started": self.t("np_play_started"), "running": self.t("np_play_running"),
                    "nosteam": self.t("np_play_nosteam")}[autostart.launch_game()]
        try:
            profs = pc.profiles(self.api.ats_dir)
        except Exception:  # noqa: BLE001
            profs = []
        if not profs:
            return self.t("np_none")
        active = Path(profs[0]["path"])
        tpl = Path(self.data_dir) / "profile_template"
        try:
            if action == "pcfg_save":
                r = pc.save_template(active, tpl)
                self._log(f"Profile setup saved from {r['from']}: {len(r['keys'])} keys, "
                          f"{len(r['cfg'])} cfg, mods={r['mods']}")
                key = "np_saved" if r["mods"] is not None else "np_saved_nomods"
                return self.t(key, name=r["from"], k=len(r["keys"]), c=len(r["cfg"]), m=r["mods"])
            if action == "pcfg_apply":
                if pc.read_template(tpl) is None:
                    return self.t("np_nothing")
                r = pc.apply_template(tpl, active)
                self._log(f"Profile setup applied to {profs[0]['name']}: {len(r['keys'])} keys, "
                          f"{len(r['cfg'])} cfg, mods={r['mods']}, backups={len(r['backups'])}")
                key = "np_applied" if r["mods"] is not None else "np_applied_nomods"
                return self.t(key, name=profs[0]["name"], k=len(r["keys"]), c=len(r["cfg"]), m=r["mods"])
        except (pc.ProfileConfigError, OSError) as e:
            self._log(f"Profile setup: {type(e).__name__}: {e}")
            return str(e)
        return ""


# this addon's Settings card (settings_schema loads it by name; a build without this module has none of it)
def cards() -> list:
    from .settings_schema import Feature
    return [
        (7, # 0.73.83: a new ATS profile starts with default controls, no mods and reset prefs - carry them over in one click
        Feature("newprofile", "general", "np_title", "np_hint",
                actions=(("start_game", "np_play"), ("pcfg_save", "np_save"), ("pcfg_apply", "np_apply")),
                status=True, tags=("profile", "new profile", "controls", "keys", "graphics", "mods",
                                   "play", "start game", "launch"))),
    ]
