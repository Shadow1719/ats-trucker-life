"""2026-11-04 (the maintainer: "the Framework must be empty - every feature an addon, any of them removable"; then "a QoL
addon: small fixes that change nothing in the gameplay but bother you somewhere in your head"): the Quality of Life
addon, out of the host - each fix with its own switch. The game's own pop-ups switched off (quiet_game.POPUPS) and the closed-window option
g_cam_window_block, written into the game's config.cfg only while ATS is closed (the old files kept in the backups).
quiet_game.py itself (reading / writing config.cfg) stays in the Framework: the game settings and the save format use
it too. The host runs CLOSED_STEPS when the game is closed and CLOSED_WAIT_STEPS while it still runs."""
from __future__ import annotations


class QolMixin:
    def _quiet_status(self, text: str):
        if hasattr(self, "feature_status"):
            self.feature_status("quiet", text)
        lbl = getattr(self, "qg_msg", None)                     # the old Tk panel, when it is there
        if lbl is not None:
            try:
                lbl.configure(text=text)
            except Exception:  # noqa: BLE001 - a closed window
                pass

    def _quiet_waiting(self):
        self._quiet_status(self.t("qg_running"))

    def _quiet_apply(self):
        """The pop-up switches and the closed windows into the game's config (ATS closed)."""
        from . import quiet_game
        backup = self.data_dir / "backups" / "game_config"
        try:
            done, orig = quiet_game.apply(self.api.ats_dir, self.settings.get("quiet_game") or {},
                                          self.settings.get("quiet_orig") or {}, backup)
        except OSError as e:
            self._log(f"Quiet game: could not write the game config ({e})")
            return
        self.settings.set("quiet_orig", orig)
        if done:
            self._log(f"Quiet game: game config updated for {len(done)} profile(s)")
        try:                                                   # 0.74.23.39: closed windows stop the head
            wb = quiet_game.apply_window_block(self.api.ats_dir, self.settings.get("cam_window_block") is not False,
                                               backup)
        except OSError as e:
            self._log(f"Closed windows: could not write the game config ({e})")
            wb = []
        if wb:
            self._log(f"Closed windows: g_cam_window_block written for {len(wb)} profile(s)")
        self._quiet_status(self.t("qg_done"))

    CLOSED_STEPS = ("_quiet_apply",)
    CLOSED_WAIT_STEPS = ("_quiet_waiting",)


def cards() -> list:
    from .quiet_game import POPUPS
    from .settings_schema import B, Feature
    return [
        (9, Feature("quiet", "general", "qg_card", "qg_hint",
                    fields=tuple(B("qg." + k, v[2]) for k, v in POPUPS.items()), apply="quiet", mod=True, status=True)),
        (92, # 0.74.23.39 (the maintainer: "g_cam_window_block - stop you putting your head out of a closed window. That's all.")
         Feature("window_block", "cab", "wb_card", "wb_hint", on="s.cam_window_block", apply="quiet", mod=True,
                 tags=("window", "head", "shoulder", "look", "camera", "g_cam_window_block"))),
    ]
