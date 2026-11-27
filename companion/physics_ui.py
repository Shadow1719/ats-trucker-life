"""0.74.26 (the maintainer: "our brakes + the handling of the physics mod I use - kept apart they do not get along"): the brakes
layer in Base. physics_mod.py builds it on top of the physics in use (a physics mod or the game's) - copied as it is, only
the brake keys changed, made on the player's PC and never shipped. This keeps it right without the player thinking of it:

* the physics in use changed (another physics mod on / off, a new version, a game update) -> built again (ATS closed);
* the Mod Manager order: ATS Trucker Life must sit ABOVE that physics mod, or the game takes theirs whole and our
  brakes are gone - said in the card, with "Put Trucker Life on top" (profile.sii, ATS closed, a backup kept);
* the card says what the brakes are built on.
Built only once the player generated it (the part file is there); "Remove it" stops it all."""
from __future__ import annotations

import hashlib

OURS = "zz_trucker_life"                  # the one mod the Mod Manager shows (mod_bundle.BUNDLE)
TICK_MS = 60000


class PhysicsMixin:
    ACTION_HANDLERS = ((1056, "_act_physics"),)

    def _act_physics(self, fid, action, arg):
        if action not in ("phys_build", "phys_remove", "phys_top"):
            return False
        from . import updater
        if updater.ats_running():
            self.feature_status("physics", self.t("web_ats_running"))
            return True
        self.feature_status("physics", self.t("econ_working"))
        if action == "phys_top":
            self._run(self._physics_top, lambda res, exc: self._physics_done(
                str(exc) if exc else self.t("phys_top_done" if res else "phys_top_nothing")))
        elif action == "phys_remove":
            self.settings.set("phys_want", False)             # 0.76.1: removed by hand = stays out
            from . import physics_mod as pm
            self._run(pm.remove, lambda res, exc: self._physics_done(
                str(exc) if exc else self.t("phys_removed" if res else "phys_none")))
        else:
            self.settings.set("phys_want", True)
            self._run(lambda: self._physics_build(force=True), lambda res, exc: self._physics_done(
                self.t("phys_fail", e=exc) if exc else res))
        return True

    def _physics_done(self, text):
        self._phys_state = None
        self.feature_status("physics", text)
        self._physics_tick(reschedule=False)

    # -- the work (background threads) ------------------------------------------------------------------------------
    @staticmethod
    def _physics_part():
        from . import mod_bundle as mb
        from . import physics_mod as pm
        return mb.part(pm.MODS, pm.OUT_NAME)

    def _physics_build(self, force=False):
        """Build on the physics in use - when asked (force) or when it changed since the last build."""
        from . import physics_mod as pm
        name, text = pm.choose_base()
        sig = hashlib.sha1((name + "\n" + (text or "") + f"\nv{pm.PRESETS_VERSION}").encode("utf-8")).hexdigest()
        if not force and sig == self.settings.get("phys_base_sig"):
            return None
        out_text, rep = pm.build(self.settings.get("phys_preset") or "real", base=(name, text))
        out = pm.write(out_text, rep, self._physics_part())
        self.settings.set("phys_base_sig", sig)
        self._log(f"Brakes mod built on {name}: " + ", ".join(f"{k}: {v}" for k, v in rep["changed"].items()))
        return self.t("phys_done", p=out, b=name, c=", ".join(f"{k}: {v}" for k, v in rep["changed"].items()))

    def _physics_order(self) -> dict:
        """Where our mod and the physics base sit in the profile's Mod Manager order."""
        from . import physics_mod as pm
        from .mod_sources import active_order, mod_packages, package_name
        name, _text = pm.choose_base()
        order = active_order(pm.MODS.parent)
        if order is None:
            return {"base": name, "order": "unknown"}
        if OURS not in order:
            return {"base": name, "order": "off"}
        base_pkg = next((package_name(label, path) for label, path in mod_packages(pm.MODS, pm.ATS) if label == name), None)
        if base_pkg is None or base_pkg not in order:                # the game's own physics: nothing to be above
            return {"base": name, "order": "ok"}
        return {"base": name, "order": "ok" if order.index(OURS) < order.index(base_pkg) else "below"}

    def _physics_top(self) -> bool:
        from . import physics_mod as pm
        from .game_calendar import active_profile
        from .profile_config import mod_to_top
        prof = active_profile(pm.MODS.parent)
        if prof is None:
            raise RuntimeError(self.t("phys_no_profile"))
        from pathlib import Path
        done = mod_to_top(Path(prof["path"]), OURS)
        if done:
            self._log(f"Mod order: ATS Trucker Life moved to the top of {prof['name']}'s mods")
        return done

    # -- every minute: keep it right ------------------------------------------------------------------------------
    def _physics_tick(self, reschedule=True):
        if reschedule and hasattr(self, "root"):
            self.root.after(TICK_MS, self._physics_tick)
        if (not getattr(self, "_phys_busy", False) and not self._physics_part().is_file()
                and self.settings.get("phys_want") is not False):
            # 0.76.1: Brakes & weight is one addon - switched on (this mixin runs only then), its mod goes in
            from . import updater
            if not updater.ats_running():
                self._phys_busy = True

                def built(res, exc):
                    self._phys_busy = False
                    self._log(f"Brakes mod: {type(exc).__name__}: {exc}" if exc else "Brakes mod: put in the game")
                self._run(lambda: self._physics_build(force=True), built)
            return
        if getattr(self, "_phys_busy", False) or not self._physics_part().is_file():
            if not self._physics_part().is_file():
                self._phys_state = None
            return
        from . import updater
        running = updater.ats_running()
        self._phys_busy = True

        first = not self.settings.get("phys_base_sig")      # the first build after an install is no "change"

        def work():
            rebuilt = None if running else self._physics_build()
            return (None if first else rebuilt), self._physics_order()

        def done(res, exc):
            self._phys_busy = False
            if exc:
                self._log(f"Brakes mod: {type(exc).__name__}: {exc}")
                return
            rebuilt, st = res
            self._phys_state = st
            if rebuilt:
                self._toast(self.t("phys_rebuilt", b=st["base"]), "road", "bolt", self.t("phys_card"), "info")
            if st["order"] in ("below", "off") and not getattr(self, "_phys_told", False):
                self._phys_told = True
                key = "phys_order_below" if st["order"] == "below" else "phys_order_off"
                self._toast(self.t(key, b=st["base"]), "road", "warn", self.t("phys_card"), "warn")
            self.feature_status("physics", self._physics_line())
        self._run(work, done)

    def _physics_line(self) -> str:
        st = getattr(self, "_phys_state", None)
        if not st:
            return ""
        return self.t("phys_on_base", b=st["base"]) + "\n" + self.t("phys_order_" + st["order"], b=st["base"])


def cards() -> list:
    from .settings_schema import C, Feature
    return [(107, Feature("physics", "mods", "phys_card", "phys_hint",
                          fields=(C("s.phys_preset", "phys_card", ("real", "heavy"), "phys_"),),
                          actions=(("phys_build", "phys_generate"), ("phys_top", "phys_top"), ("phys_remove", "phys_remove")),
                          mod=True, status=True))]

