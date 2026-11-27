"""2026-11-05 (the maintainer: "put Daylight in Live weather"): the daylight mod's side in the app, out of actions_visuals.py into
the Live weather & map addon. The game always has the light of 21 June; with the switch on, the in-game date of the
app's calendar and its summer time go into a small mod (daylight_mod.py), rewritten while ATS is closed, so sunrise
and sunset move with the seasons. The map's day / night (live_ui.map_state) reads the same date.

The seasonal graphics hint (which winter / autumn mod fits the date) stays in the lab (actions_visuals.py): this mixin
calls it when that mixin is there."""
from __future__ import annotations

import tkinter as tk


class DaylightMixin:
    APPLY = {"daylight": "_apply_daylight"}

    def _apply_daylight(self, f, key, v):
        s = self.settings
        s.set("daylight_last", None)
        if not s.get("daylight_mod"):
            from . import daylight_mod as dm
            if dm.remove():
                self._log("Daylight mod removed: the game's fixed day (21 June) again")
        else:
            self._daylight_check(again=True)
        self._day_status()

    def _day_status(self):
        from . import daylight_mod as dm
        s = self.settings
        day = self._game_date() if hasattr(self, "_game_date") else None
        if day is None:
            return self.feature_status("daylight", self.t("day_unknown"))
        v = dm.values_for(day)
        txt = self.t("day_now", d=day.isoformat(), n=v["day_in_year"], st=self.t("day_st_on" if v["summer_time"] else "day_st_off"))
        place = s.get("last_place") or {}
        storm, why = dm.storm_for(day, s.get("storm_mode") or "real", s.get("storm_custom"), place.get("state"), place.get("city"))
        txt += "  " + self.t("storm_now", v="0.37" if storm is None else f"{storm:g}", why=why)
        if hasattr(self, "_season_status"):              # the lab's seasonal hint (actions_visuals.py)
            txt += self._season_status(day)
        self.feature_status("daylight", txt)

    def _daylight_check(self, again=False):
        """0.56: with ATS closed, rewrite the daylight mod for the in-game date (switch daylight_mod). Looks again every
        5 minutes."""
        from . import daylight_mod as dm
        from . import updater
        if getattr(self, "_day_job", None):
            try:
                self.root.after_cancel(self._day_job)
            except tk.TclError:
                pass
        self._day_job = self.root.after(300000, lambda: self._daylight_check(again=True))
        if hasattr(self, "cb"):                         # 0.73.66: the CB talks about the game's season, not today's
            try:
                self.cb.today = self._game_date()
            except Exception:  # noqa: BLE001 - no calendar yet: the real date
                self.cb.today = None
        s = self.settings
        lab_season = hasattr(self, "_season_check") and s.get("season_hint")
        if not (s.get("daylight_mod") or lab_season):
            return
        day = self._game_date() if hasattr(self, "_game_date") else None
        if day is None:
            if not again:
                self._log("Daylight: the in-game date is not known yet (play once with the app open)")
            return
        if lab_season:
            self._season_check(day)
        place = s.get("last_place") or {}
        storm, why = dm.storm_for(day, s.get("storm_mode") or "real", s.get("storm_custom"), place.get("state"),
                                  place.get("city"))
        want = f"{day.isoformat()}|{storm}"
        if not s.get("daylight_mod") or s.get("daylight_last") == want or updater.ats_running():
            return

        def done(res, exc):
            if exc:
                self._log(f"Daylight mod not written ({exc}) - next try in 5 minutes")
                return
            s.set("daylight_last", want)
            self._log(f"Daylight mod for the in-game date {day} (storms: {why}): {res[1]['changed']}")
        self._run(lambda: dm.apply(day, storm=storm), done)


def cards() -> list:
    from .settings_schema import C, Feature, N
    return [
        (78, Feature("daylight", "weather", "day_card", "day_hint", on="s.daylight_mod",
                fields=(C("s.storm_mode", "storm_label", ("real", "game", "custom"), "storm_"),
                        N("s.storm_custom", "storm_custom", 0, 1, 0.01)),
                apply="daylight", mod=True, status=True, tags=("sunrise", "sunset", "season"))),
    ]
