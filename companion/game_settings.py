"""0.74.26 (the maintainer 2026-11-02: "the app sets the game's gameplay settings that are about realism and change how our mods
behave - the same for everybody who plays Trucker Life; if a player changes them afterwards, that is his business"):
Trucker Life's game settings, taken from the maintainer's test profile ("the maintainer TEST", ATS 1.61.3.18).

Only the realism / behaviour settings - never the personal ones (units, language, camera, HUD, mirrors, the shifter
layout, the map zoom). Each profile gets them ONCE per BASELINE_VERSION, with ATS closed (the game rewrites its config
when it exits), the old file kept in <data>/backups/game_config. A profile made later gets them at the next check.
What the player changes afterwards stays: nothing is written again until BASELINE_VERSION changes, and a new
version writes only the settings it ADDS (SINCE), never the ones a profile already had (the maintainer 2026-11-03: "if I
change something, does the app put it back at the next start?" - no)."""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from .quiet_game import read_values, set_value

BASELINE_VERSION = 1
# var: (the profile file it lives in, Trucker Life's value) - the maintainer's test profile, 2026-11-02
BASELINE = {
    # the game's own fatigue / break rules stay off: Trucker Life's tachograph and needs do that
    "g_fatigue": ("config.cfg", "0"),
    "g_mandatory_break": ("config.cfg", "0"),
    # simulation
    "g_fuel_simulation": ("config.cfg", "1"),
    "g_hardcore_simulation": ("config.cfg", "1"),
    "g_police": ("config.cfg", "1"),
    "g_road_events": ("config.cfg", "1.0"),
    "g_detours": ("config.cfg", "1.0"),
    "g_parking_difficulty": ("config.cfg", "3"),
    "g_trailer_stability": ("config.cfg", "0.15"),
    "g_truck_stability": ("config.cfg", "0.15"),
    "g_trailer_advanced_coupling": ("config.cfg", "1"),
    "g_cargo_load_require_engine_off": ("config.cfg", "1"),
    "g_cargo_load_require_park_brake": ("config.cfg", "0"),
    "g_toy_physics": ("config_local.cfg", "1"),
    # the truck's feel (our brakes mod is tuned with these)
    "g_brake_intensity": ("config_local.cfg", "0.333333"),
    "g_suspension_stiffness": ("config.cfg", "0.6"),
    "g_cabin_suspension_stiffness": ("config.cfg", "0.8"),
    "g_driveshaft_torque": ("config.cfg", "0.7"),
    "g_use_speed_limiter": ("config.cfg", "1"),
    # driver assists off (the driver does it), the hill-start help kept
    "g_hill_brake_assist": ("config.cfg", "1"),
    "g_emergency_brake": ("config.cfg", "0"),
    "g_acc": ("config.cfg", "0.0"),
    "g_lane_assistant": ("config.cfg", "0"),
    "g_adaptive_shift": ("config.cfg", "0.0"),
    "g_automatic_headlights": ("config.cfg", "0"),
    "g_automatic_high_beams": ("config.cfg", "0"),
    "g_motor_brake_auto": ("config.cfg", "0"),
    "g_retarder_auto": ("config.cfg", "0"),
    "g_engine_start_auto": ("config.cfg", "0"),
    "g_auto_diff_lock": ("config.cfg", "0"),
    "g_park_brake_init": ("config.cfg", "0"),
    # speeding is the tachograph's voice, not the game's beep
    "g_speed_warning": ("config.cfg", "0"),
    "g_hud_speed_warning": ("config.cfg", "0"),
}
# var: the BASELINE_VERSION that added it (1 when not listed). A later version is written only to the vars it adds.
SINCE: dict[str, int] = {}


def profiles(ats_dir: Path) -> list[Path]:
    return sorted(p.parent for d in ("profiles", "steam_profiles") for p in Path(ats_dir).glob(f"{d}/*/profile.sii"))


def apply_to(profile: Path, backup_dir: Path | None = None, had: int = 0) -> list[str]:
    """Trucker Life's values into one profile's config files - only the vars added after version `had` (the version
    this profile already got). Returns the variables that changed. The caller checks that ATS is NOT running."""
    changed = []
    todo = {var: fv for var, fv in BASELINE.items() if SINCE.get(var, 1) > had}
    for fname in sorted({f for f, _v in todo.values()}):
        cfg = Path(profile) / fname
        try:
            text = cfg.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue                                   # the game writes it at its next start - then next time
        have = read_values(text)
        new = text
        for var, (f, value) in todo.items():
            if f == fname and have.get(var) != value:
                new = set_value(new, var, value)
                changed.append(var)
        if new == text:
            continue
        if backup_dir is not None:
            Path(backup_dir).mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.copy2(cfg, Path(backup_dir) / f"{Path(profile).name}_{fname.replace('.cfg', '')}_{stamp}.cfg")
        tmp = cfg.with_suffix(".tltmp")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(cfg)
    return changed


def due(ats_dir: Path, done: dict) -> list[Path]:
    """The profiles that have not had this baseline yet (done = {profile folder name: version})."""
    return [p for p in profiles(ats_dir) if int((done or {}).get(p.name) or 0) < BASELINE_VERSION
            and (p / "config.cfg").is_file()]


class GameSettingsMixin:
    def _game_settings_tick(self, reschedule=True):
        """Every 5 minutes: a profile that has not had Trucker Life's game settings gets them (ATS closed)."""
        if reschedule and hasattr(self, "root"):
            self.root.after(300000, self._game_settings_tick)
        if self.settings.get("gs_auto") is False:
            return
        from . import updater
        ats = getattr(getattr(self, "api", None), "ats_dir", None)
        if ats is None or updater.ats_running():
            return
        todo = due(Path(ats), self.settings.get("gs_done") or {})
        if todo:
            self._game_settings_apply(todo)

    def _game_settings_apply(self, todo, status=False):
        backup = Path(self.data_dir) / "backups" / "game_config"
        done = dict(self.settings.get("gs_done") or {})
        lines = []
        for prof in todo:
            try:
                changed = apply_to(prof, backup, int(done.get(prof.name) or 0))
            except OSError as e:
                self._log(f"Game settings: {prof.name}: {e}")
                continue
            done[prof.name] = BASELINE_VERSION
            if changed:
                lines.append(f"{prof.name}: {len(changed)}")
                self._log(f"Game settings: Trucker Life's values in profile {prof.name} ({', '.join(changed)})")
        self.settings.set("gs_done", done)
        if status:
            self.feature_status("game_settings", self.t("gs_done", n=len(todo)))

    def _act_game_settings(self, fid, action, arg):
        if action != "gs_apply":
            return False
        from . import updater
        if updater.ats_running():
            self.feature_status("game_settings", self.t("web_ats_running"))
            return True
        ats = getattr(getattr(self, "api", None), "ats_dir", None)
        if ats is not None:
            self._game_settings_apply(profiles(Path(ats)), status=True)
        return True

    ACTION_HANDLERS = ((1600, "_act_game_settings"),)


def cards() -> list:
    from .settings_schema import B, Feature
    return [(5, Feature("game_settings", "general", "gs_card", "gs_hint", fields=(B("s.gs_auto", "gs_auto"),),
                        actions=(("gs_apply", "gs_apply"),), status=True))]
