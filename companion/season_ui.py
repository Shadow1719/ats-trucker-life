"""0.80.0 (split audit, the maintainer 2026-11-07: "what worked before the split must work again, as it was"): the seasonal
graphics hint - which winter / autumn graphics mod fits the in-game date - moved word for word out of actions_visuals.py
(the lab's light / climate / ReShade, a module no build ships) into the Weather addon, next to the daylight it belongs
to (daylight_ui._day_status / _daylight_check call it). Its card, its settings store, its apply."""
from __future__ import annotations

from . import settings_store


class SeasonMixin:
    APPLY = {"season": "_apply_season"}

    def _apply_season(self, f, key, v):
        self.settings.set("season_last", None)
        if hasattr(self, "_day_status"):                # Live weather's daylight card shows the season too
            self._day_status()

    def _season_status(self, day) -> str:
        """The seasonal hint on the daylight card's status line (daylight_ui._day_status)."""
        from . import daylight_mod as dm
        h = dm.season_hint(day, None, self.settings.get("season_cfg"))
        return "  " + self.t("season_now", want=self.t("season_" + h["season"]), mod=h["want"])

    def _season_check(self, day):
        """0.56: say once per change which seasonal graphics mod fits the in-game date (switch season_hint) - called
        by daylight_ui._daylight_check."""
        from . import daylight_mod as dm
        s = self.settings
        try:
            from .game_files import active_mods
            h = dm.season_hint(day, active_mods(), s.get("season_cfg"))
        except Exception as e:  # noqa: BLE001
            h = None
            self._log(f"Season hint failed: {e}")
        key = h and f"{h['season']}|{','.join(h['active'])}"      # a string: survives the JSON settings file
        if h and key != s.get("season_last") and h["known"] and not h["ok"]:
            self._log(self.t("season_log", d=day.isoformat(), want=self.t("season_" + h["season"]),
                             mod=h["want"], act=", ".join(self.t("season_" + a) for a in h["active"]) or "-"))
        if h:
            s.set("season_last", key)


def _season_get(a, name):
    from . import daylight_mod as dm
    season, f = name.split(".")
    for n, (m, d), kw in dm.table(a.settings.get("season_cfg")):
        if n == season:
            return f"{m:02d}-{d:02d}" if f == "start" else ", ".join(kw)
    return ""


def _season_default(name):
    from . import daylight_mod as dm
    season, f = name.split(".")
    for n, start, kw in dm.SEASONS:
        if n == season:
            return start if f == "start" else kw
    return None


def _season_set(a, name, value):
    from . import daylight_mod as dm
    s = a.settings
    season, f = name.split(".")
    cfg = {n: {"start": f"{m:02d}-{d:02d}", "keys": ", ".join(kw)} for n, (m, d), kw in dm.table(s.get("season_cfg"))}
    cfg.setdefault(season, {})[f] = value
    s.set("season_cfg", cfg)
    s.set("season_last", None)
    return None


settings_store.special_store("season", _season_get, _season_default, _season_set)


def cards() -> list:
    from .settings_schema import Feature, T
    SEASONS = ("spring", "summer", "early_autumn", "late_autumn", "winter")
    return [
        (79, Feature("season", "weather", "season_title", on="s.season_hint",
                fields=tuple(f for n in SEASONS for f in (T(f"season.{n}.start", "season_" + n),
                                                          T(f"season.{n}.keys", "season_keys", wide=True))),
                apply="season")),
    ]
