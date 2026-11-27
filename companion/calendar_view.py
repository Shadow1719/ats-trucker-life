"""0.73.98: the calendar in the app (the maintainer: "a visual calendar: what happened on day x, weather and market estimates
ahead"; 's design, approved). ONE calendar: the game's own (game_calendar.py - profile creation + days played).

* Past days and today = RECORDED: what the ledger holds for that day (money in / out by category, the notes - pay,
  fines, tolls...), the calendar facts. A day with nothing in the ledger says "nothing recorded" - never "zero".
* Future days = ESTIMATES, labelled as such:
  - market: the expected level from the market model's own odds and weekday pattern (economy_mod.market_day) - a
    projection, not offers; today shows the day actually rolled when there is one;
  - weather: the climate normal of the current region for that month (climate.json: high / low, chance of rain, snow,
    thunder). A real hourly forecast mapped onto game time is a later step - labelled "Climate normal" until then.
* Calendar facts for every day: weekend, US holidays, CVSA enforcement weeks (game_calendar.events_on).
"""
from __future__ import annotations

import calendar as _cal
import time
from datetime import date, timedelta

LEVELS = (("dead", 0.45), ("slow", 0.8), ("normal", 1.15))      # expected factor below -> level; above: good
AHEAD_DAYS = 60                                                     # estimates this far ahead, no further


def market_level(factor: float) -> str:
    for name, top in LEVELS:
        if factor < top:
            return name
    return "good"


def _economy():
    """0.74.26 (docs/MODULAR_BASE.md): the market model is Real Economy's - loaded by name; without it the calendar
    shows no market estimates (the maintainer: Base's calendar holds only what Base has)."""
    import importlib
    try:
        return importlib.import_module(".economy_mod", __package__ or "companion")
    except ImportError:
        return None


def expected_market(weekday: int, cfg: dict | None = None) -> tuple[str, float] | None:
    """(level, expected day factor) for a weekday (0 = Monday) from the market model's odds; None without it."""
    em = _economy()
    if em is None:
        return None
    c = em.market_cfg(cfg)
    normal = max(0.0, 100 - c["dead"] - c["slow"] - c["good"])
    odds = ((c["dead"], c["dead_x"] / 100), (c["slow"], c["slow_x"] / 100), (normal, 1.0), (c["good"], c["good_x"] / 100))
    total = sum(p for p, _ in odds) or 1
    mean = sum(p * f for p, f in odds) / total
    week = (1.0, 1.0, 1.0, 1.0, c["fri"] / 100, c["sat"] / 100, c["sun"] / 100)[weekday]
    f = round(mean * week, 2)
    return market_level(f), f


def climate_day(climate, zone: str | None, d: date) -> dict | None:
    """The month's climate normal for the zone: the numbers a forecast panel needs, labelled as a normal."""
    if climate is None or not zone or zone not in getattr(climate, "zones", {}):
        return None
    m = climate.month(zone, d.month)
    names = ("wet", "rain", "snow", "thunder", "fog", "heavy", "high_c", "low_c", "cloudy", "clear", "rho")
    v = dict(zip(names, m))
    z = climate.zones[zone]
    return {"kind": "climate", "station": z.get("station"), "high_c": round(v["high_c"]), "low_c": round(v["low_c"]),
            "wet_pct": round(v["wet"]), "snow_pct": round(v["snow"]), "thunder_pct": round(v["thunder"]),
            "fog_pct": round(v["fog"]), "clear_pct": round(v["clear"])}


def month_view(year: int, month: int, today: date | None, entries, climate=None, zone: str | None = None,
               market_cfg: dict | None = None, market_today: str | None = None, notes=None, wx_for=None) -> dict:
    """Six weeks (Monday first) around the month; every day with its state and its data."""
    from .game_calendar import events_on
    by_day: dict[str, list] = {}
    for e in entries or []:
        if e.day:
            by_day.setdefault(e.day, []).append(e)
    first = date(year, month, 1)
    start = first - timedelta(days=first.weekday())
    days = []
    for i in range(42):
        d = start + timedelta(days=i)
        iso = d.isoformat()
        cell = {"date": iso, "day": d.day, "dow": d.weekday(), "in_month": d.month == month,
                "weekend": d.weekday() >= 5, "events": events_on(d)}
        if today is None:
            cell["state"] = "unknown"
        elif d <= today:
            cell["state"] = "today" if d == today else "recorded"
            es = sorted(by_day.get(iso, []), key=lambda e: e.game_time or 0)
            earned = sum(e.cents for e in es if e.income)
            spent = sum(e.cents for e in es if not e.income)
            cats: dict[str, int] = {}
            for e in es:
                if not e.income:
                    cats[e.cat] = cats.get(e.cat, 0) + e.cents
            cell.update(earned=earned, spent=spent, net=earned - spent, n=len(es),
                        jobs=sum(1 for e in es if e.cat == "job_pay"), by_cat=cats,
                        entries=[{"cat": e.cat, "cents": e.cents, "income": e.income, "note": e.note,
                                  "time": (f"{int(e.game_time) % 1440 // 60:02d}:{int(e.game_time) % 60:02d}"
                                           if isinstance(e.game_time, (int, float)) else ""),
                                  "where": ", ".join(x for x in (e.city, (e.state or "").replace("_", " ").title()) if x)}
                                 for e in es])
            if notes is not None:                         # 0.73.99: the day log (calendar_log.py)
                log = notes.on(iso)
                cell["log"] = [{"time": (f"{int(x['gt']) % 1440 // 60:02d}:{int(x['gt']) % 60:02d}"
                                         if isinstance(x.get("gt"), (int, float)) else ""),
                                "kind": x["kind"], "text": x["text"], "style": x.get("style", "info")} for x in log]
            if d == today:
                exp = expected_market(d.weekday(), market_cfg)
                if exp:
                    lvl, f = exp
                    mood = (market_today or "").split(" ")[-1] if market_today else ""
                    cell["market"] = {"level": mood or lvl, "rolled": bool(mood), "factor": f}
                cell["wx"] = (wx_for(d) if wx_for else None) or climate_day(climate, zone, d)
        elif (d - today).days <= AHEAD_DAYS:
            cell["state"] = "estimate"
            exp = expected_market(d.weekday(), market_cfg)
            if exp:
                cell["market"] = {"level": exp[0], "rolled": False, "factor": exp[1]}
            cell["wx"] = (wx_for(d) if wx_for else None) or climate_day(climate, zone, d)   # 0.74.0: the real forecast first
        else:
            cell["state"] = "far"
        days.append(cell)
    return {"year": year, "month": month, "title": f"{_cal.month_name[month]} {year}",
            "today": today.isoformat() if today else None, "zone": zone,
            "station": (climate.zones[zone].get("station") if climate is not None and zone in getattr(climate, "zones", {})
                        else None),
            "days": days}


def for_app(app, ym: str | None) -> dict:
    """The /api/calendar answer for the app's current profile: ym = 'YYYY-MM' (default: the game's month)."""
    today = app._game_date() if hasattr(app, "_game_date") else None
    try:
        y, m = (int(x) for x in (ym or "").split("-"))
        date(y, m, 1)
    except (ValueError, TypeError):
        base = today or date.today()
        y, m = base.year, base.month
    lg = getattr(app, "ledger", None)
    entries = list(getattr(lg, "entries", []) or [])
    zone, climate = None, None
    from . import probe_dashboard as _pd
    with _pd.lock:
        d = dict(_pd.state.get("data") or {})
    state = getattr(getattr(app, "where", None), "state", None)
    try:
        if not hasattr(app, "_wx_model"):
            from .weather import WeatherModel
            app._wx_model = WeatherModel()
        climate = app._wx_model.climate
        zone = climate.zone_for(state, d.get("world.city")) if state else None
    except Exception:  # noqa: BLE001 - no climate data: the estimates go without weather
        pass
    s = app.settings
    wx_for = None
    wx_now, wx_series = None, []
    gt = d.get("game.time") if isinstance(d, dict) else None
    if today is not None and isinstance(gt, (int, float)) and s.get("cal_forecast") is not False:
        try:                                                      # 0.74.0: the real forecast where the truck is
            from . import wx_forecast as wf
            city = d.get("world.city")
            ll = app.places.lookup(city, state) if hasattr(app, "places") and city and state else None
            if ll:
                if not hasattr(app, "_wx_forecast"):
                    app._wx_forecast = wf.Forecast()
                hours = app._wx_forecast.hours(ll)
                rate = getattr(getattr(app, "_rate_meter", None), "rate", wf.DEFAULT_RATE)
                base = (int(gt) // 1440) * 1440
                now = time.time()

                def wx_for(day):
                    start = base + (day - today).days * 1440
                    return wf.game_day(hours, gt, max(start, gt), now, rate)
                wx_now = wf.now(hours, now)                       # 0.74.10: the weather card (current + chart)
                wx_series = wf.series(hours, gt, now, rate)
        except Exception:  # noqa: BLE001 - no forecast: the climate normal
            wx_for = None
    notes = None
    if s.get("cal_log_on") is not False and hasattr(app, "_cal_log"):
        try:
            notes = app._cal_log()
        except Exception:  # noqa: BLE001 - no log yet: the page without it
            notes = None
    out = month_view(y, m, today, entries, climate, zone, s.get("market_cfg"),
                     s.get("market_day_now") if s.get("market_day") else None, notes, wx_for)
    out["outlook"] = outlook(today, wx_for, climate, zone)
    out["wx_now"], out["wx_series"] = wx_now, wx_series
    out["where"] = ", ".join(x for x in (d.get("world.city"), (state or "").replace("_", " ").title()) if x)
    return out


OUTLOOK_DAYS = 8


def outlook(today: date | None, wx_for=None, climate=None, zone: str | None = None, n: int = OUTLOOK_DAYS) -> list:
    """0.74.10 (the maintainer: "a weather forecast for a few days, with a weather icon"): today and the next game days, the
    real forecast where it reaches, else the climate normal (marked)."""
    if today is None:
        return []
    out = []
    for k in range(n):
        d = today + timedelta(days=k)
        wx = None
        try:
            wx = wx_for(d) if wx_for else None
        except Exception:  # noqa: BLE001 - one bad day: its climate normal
            wx = None
        wx = wx or climate_day(climate, zone, d)
        out.append({"date": d.isoformat(), "dow": d.weekday(), "today": k == 0, "wx": wx})
    return out
