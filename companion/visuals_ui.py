"""0.74.26 (the maintainer 2026-11-03: "graphics close to Snowymoon - shadows, SSAO - without the ghosting, without the
weight"; docs/research/snowymoon_study_2026-11-03.md Phase A): the Light & visuals free addon, first part.

Switched on (Settings > Light & visuals), with ATS closed, the app:
* puts ReShade in (reshade_setup.fetch_dll: the official, pinned ReShade - as dxgi.dll, or d3d11.dll when another
  picture mod holds dxgi.dll) unless one is already there;
* downloads the shader packs from their authors (shader_packs.py: Barbatos MIT, NiceGuy CC0, ReShade's headers CC0),
  each file checked against its pinned SHA-256;
* switches on the level's effects in ReShade's preset: Low (AO, sharpen), Medium (better AO, light reflections,
  deband), High (+ global illumination, full reflections, volumetric fog). No TAA, no motion blur.
Switched off: our effects and packs come out; ReShade too when we put it in and nothing else of ours uses it."""
from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

LEVELS = ("low", "medium", "high")


class VisualsMixin:
    def _vis_bin(self) -> Path | None:
        from .autostart import find_ats_dir
        ats = find_ats_dir()
        b = Path(ats) / "bin" / "win_x64" if ats else None
        return b if b is not None and b.is_dir() else None

    def _visuals_tick(self, reschedule=True):
        """Every minute (and at once after a change): the wanted state into the game, ATS closed."""
        if reschedule and hasattr(self, "root"):
            self.root.after(60000, self._visuals_tick)
        if getattr(self, "_vis_busy", False):
            return
        from . import shader_packs as sp
        from . import updater
        b = self._vis_bin()
        if b is None:
            return
        on = bool(self.settings.get("vis_on"))
        level = str(self.settings.get("vis_level") or "medium")
        level = level if level in LEVELS else "medium"
        m = sp.marker(b)
        if on and m.get("level") == level and sp.installed(b):
            return
        if not on and not m:
            return
        if updater.ats_running():
            self._vis_status("waiting for ATS to close")
            return
        self._vis_busy = True
        self._vis_status("working...")

        def work():
            try:
                return self._visuals_apply(b, on, level)
            finally:
                self._vis_busy = False

        def done(msg):
            self._vis_status(msg)
            self._log(f"Light & visuals: {msg}")
        def run():
            msg = _safe(work)
            self.root.after(0, lambda: done(msg))
        threading.Thread(target=run, daemon=True).start()

    def _visuals_apply(self, b: Path, on: bool, level: str) -> str:
        from . import reshade_setup as rs
        from . import shader_packs as sp
        mark = sp.marker(b)
        if not on:
            sp.apply_preset(rs._preset_path(b), None)
            sp.remove(b)
            if mark.get("reshade_ours") and not rs.marker(b).get("techs"):     # nothing else of ours draws in it
                rs.remove(b)
            return "off - removed from the game"
        found = rs.rl.find(b)
        reshade_ours = bool(mark.get("reshade_ours"))
        if not found["found"]:
            names = rs.renderer_dlls(getattr(getattr(self, "api", None), "ats_dir", "") or "")
            if not names:
                return "Vulkan: install ReShade yourself (reshade.me), then switch this on again"
            name = next((n for n in names if not (b / n).is_file()), None)
            if name is None:
                return f"another mod holds {' / '.join(names)} - ReShade cannot go in"
            dll = rs.fetch_dll(Path(self.data_dir) / "reshade", log=self._log)
            if dll is None:
                return "ReShade could not be downloaded - tried again later"
            shutil.copy2(dll, b / name)
            if not (b / "ReShade.ini").is_file():
                (b / "ReShade.ini").write_text(rs.INI, encoding="utf-8")
            reshade_ours = True
            rmark = rs.marker(b) or {"by": "trucker_life", "version": rs.VERSION, "dll": name}
            (b / rs.MARKER).write_text(json.dumps(rmark, indent=1), encoding="utf-8")
        sp.install(b, log=self._log)
        sp.depth_reversed(b / "ReShade.ini")
        sp.apply_preset(rs._preset_path(b), level)
        sp._write_marker(b, {"level": level, "reshade_ours": reshade_ours,
                             "packs": {n: p["commit"] for n, p in sp.PACKS.items()}})
        return f"{level.title()} on - start ATS (ReShade's menu: Ctrl+End)"

    def _vis_status(self, text: str):
        if hasattr(self, "feature_status"):
            self.feature_status("visuals", text)

    def _act_visuals(self, fid, action, arg):
        if fid != "visuals" or action not in ("vis_apply",):
            return False
        self._visuals_tick(reschedule=False)
        return True

    ACTION_HANDLERS = ((1610, "_act_visuals"),)


def _safe(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - shown on the card; the game folder is never left half done by design
        return f"not done: {type(e).__name__}: {e}"


def cards() -> list:
    from .settings_schema import C, Feature
    return [(80, Feature("visuals", "general", "vis_card", "vis_hint", on="s.vis_on", on_label="vis_on",
                         fields=(C("s.vis_level", "vis_level", (("low", "vis_low"), ("medium", "vis_medium"),
                                                                 ("high", "vis_high"))),),
                         actions=(("vis_apply", "vis_apply"),), mod=True, status=True))]
