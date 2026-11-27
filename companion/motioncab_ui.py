"""2026-11-04 (the maintainer: "a clean Framework"): MotionCab (the cab camera, GPL - installed beside the game, not
copied) belongs to the Walking addon: its Stand up / Sit down key and its cabin walk kept on. Moved word for word
from radial_ui.py, where it had ended up."""
from __future__ import annotations

import time

from pathlib import Path


def _find_key(d, name: str) -> dict:
    """The first dict under key `name` anywhere in a nested settings dict (MotionCab groups its settings), else {}."""
    if isinstance(d, dict):
        if isinstance(d.get(name), dict):
            return d[name]
        for v in d.values():
            got = _find_key(v, name)
            if got:
                return got
    return {}



class MotionCabMixin:
    def _motioncab_seat_key(self):
        """MotionCab's "Stand Up / Sit Down" key from its SPF settings: None = MotionCab not installed, "" = no key
        found (bound to a wheel button, or never saved - set it once in SPF's keybinds), else the key ("pageup")."""
        now = time.monotonic()
        cache = getattr(self, "_mc_key_cache", None)
        if cache and now - cache[0] < 20:
            return cache[1]
        import json
        from .app_keys import spf_to_key
        from .autostart import find_probe_dir
        key = None
        try:
            probe = find_probe_dir(remembered=self.settings.get("probe_dir"))
            mc = Path(probe).parent / "MotionCab" if probe else None
        except Exception:  # noqa: BLE001
            mc = None
        if mc is not None and mc.is_dir():
            key = ""
            try:
                cfg = json.loads((mc / "config" / "settings.json").read_text(encoding="utf-8"))
                kb = cfg.get("keybinds") or {}
                binds = ((kb.get("MotionCab.CabinWalk") or {}).get("stand_sit") or {}).get("bindings") or []
                key = next((spf_to_key(b.get("key")) for b in binds if spf_to_key(b.get("key"))), "") or ""
                # 0.74.25.54 (the maintainer 2026-11-01: "I cannot get up from the seat - no walking in the cab, but the sleep /
                # laptop prompts come"): his MotionCab had its cabin walk OFF, so pressing its key did nothing. the maintainer:
                # "we keep MotionCab's cabin walk, but make sure this does not happen again" - it is switched on
                if key and _find_key(cfg.get("settings") or {}, "cabin_walk").get("enabled") is False:
                    self._motioncab_walk_on(mc / "config" / "settings.json")
            except (OSError, ValueError, AttributeError):
                pass
        self._mc_key_cache = (now, key)
        return key

    def _motioncab_walk_on(self, path: Path) -> bool:
        """0.74.25.54: MotionCab's cabin walk is off. With the game closed it is switched on (its settings + its active
        profile, spf_components.motioncab_cabin_walk); while the game runs MotionCab holds its settings in memory, so a
        toast (once per app run) says to switch it on in MotionCab's window - the app does it before the next game."""
        from .autostart import game_running
        from .spf_components import motioncab_cabin_walk
        if game_running():
            if not getattr(self, "_mc_walk_told", False):
                self._mc_walk_told = True
                self._log("MotionCab: its cabin walk is OFF - Get up cannot work until it is on")
                if hasattr(self, "_toast"):
                    self._toast(self.t("mc_walk_off"), "road", "warn", "MotionCab", "warn")
            return False
        try:
            done = motioncab_cabin_walk(path.parent.parent, True)
        except (OSError, ValueError) as e:
            self._log(f"MotionCab: its cabin walk could not be switched on ({e})")
            return False
        if done:
            self._log("MotionCab: its cabin walk was OFF - switched on, in its active profile too (Get up uses it)")
        return done

    # 2026-11-04: also each time the host's closed-game pass runs (it was hard-coded in host._quiet_sync)
    CLOSED_STEPS = ("_mc_walk_early",)

    def _mc_walk_early(self):
        """0.74.25.54: at app start, before the game is up (the Quiet game pass comes only after 29 s - by then the
        game had often started and MotionCab had read its settings with the cabin walk off)."""
        if self.settings.get("cam_motioncab") is False:
            return
        from .autostart import find_probe_dir
        try:
            probe = find_probe_dir(remembered=self.settings.get("probe_dir"))
        except Exception:  # noqa: BLE001 - no game folder found: nothing to switch
            return
        cfg = Path(probe).parent / "MotionCab" / "config" / "settings.json" if probe else None
        if cfg is not None and cfg.is_file():
            self._motioncab_seat_key_move(cfg)               # PgUp -> F13, whatever its cabin walk
            if self.settings.get("cab_walk_motioncab") is not False:
                self._motioncab_walk_on(cfg)

    def _motioncab_seat_key_move(self, cfg: Path) -> None:
        """2026-11-04 (the maintainer: "PgUp is still MotionCab's - take that key away; do NOT take MotionCab out"): its Stand
        up / Sit down from PgUp to F13 (no keyboard has it); our [F] Get up / Sit down presses it. Game closed only."""
        from .autostart import game_running
        from .spf_components import motioncab_seat_key
        if game_running():
            return
        try:
            if motioncab_seat_key(cfg.parent.parent):
                self._mc_key_cache = None
                self._log("MotionCab: its Stand up / Sit down moved from PgUp to F13 (our [F] Get up presses it)")
        except (OSError, ValueError) as e:
            self._log(f"MotionCab: its stand-up key could not be moved ({e})")
