"""0.74.16: the sleep hours dial (probe 0.8.63 sleep_menu.hpp). The game's own time-skip window opens only from a
sleep spot (no console command / SPF call), so the app shows its own in the same spirit: per hour, when you wake,
rested or not, the 10-hour reset, the delivery on time or late; 0.74.17: where you are (sleep_place.py) - legal or
not, a bunk, a seat or a paid motel room. Pure logic here; duty_ui opens it and sleeps."""
from __future__ import annotations

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
HOURS = range(1, 15)
# 0.74.23.34 (the maintainer: "a slider - drag it where you need it"): the dial in minutes, 30 min .. 14 h, every 15 minutes
MINUTES = range(30, 14 * 60 + 1, 15)
# 0.74.23.37 (the maintainer: "put a clock - you set the wake-up time, it works out how long you sleep"): any wake-up time in the
# next 24 hours, every 15 minutes
CLOCK = range(15, 24 * 60 + 1, 15)


def hm(minutes: int) -> str:
    """570 -> '9 h 30', 600 -> '10 h'."""
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m:02d}" if m else f"{h} h"


def clock(gt: float) -> str:
    """Game minutes -> 'TUE 10:35 PM' (game day 0 = Monday, like the market day)."""
    m = int(gt)
    day, hm = DAYS[(m // 1440) % 7], m % 1440
    h, mi = divmod(hm, 60)
    return f"{day} {(h % 12) or 12}:{mi:02d} {'AM' if h < 12 else 'PM'}"


def options(gt: float, fatigue: float, job_left: float | None, reset_h: int = 10, place: dict | None = None,
            steps=None) -> list[dict]:
    """[{h, wake, l1, l2, level}] for 1..14 h. fatigue 0-100 (the needs model: 7 h+ = rested, else -12 per hour);
    job_left = minutes until the delivery deadline (None without a job); place (0.74.17) = sleep_place.summary:
    a day cab's seat rests poorly, a rest area's stay limit warns the hours past it."""
    place = place or {}
    seat, limit = place.get("bed") == "seat", place.get("limit_h")
    out = []
    for step in (steps if steps is not None else HOURS):
        h = step / 60 if steps is not None else step          # MINUTES: the option's "h" is minutes
        after = 0.0 if h >= 7 else max(0.0, (fatigue or 0) - 12 * h)
        if after <= 0:
            l1, level = "Fully rested", 0
        elif after < 40:
            l1, level = f"Rested enough (tiredness {after:.0f} %)", 0
        else:
            l1, level = f"Still tired ({after:.0f} %)", 1
        if seat and h >= 7:
            l1, level = "Rested, but stiff: a night in the seat", max(level, 1)
        if steps is not None:                                # 0.74.23.36: what the law asks, said plainly
            short = int(round(reset_h * 60 - h * 60))
            parts = [f"Legal: {reset_h} h off duty resets the driving day" if short <= 0 else
                     f"Legal reset needs {reset_h} h - {hm(short)} more"]
        else:
            parts = [f"{reset_h}-hour break: driving day reset" if h >= reset_h else "Short break: the driving day is not reset"]
        if limit and h > limit:
            parts.append(f"past the {limit} h limit here")
            level = max(level, 1)
        if isinstance(job_left, (int, float)):
            spare = job_left - h * 60
            if spare < 0:
                parts.append("delivery LATE")
                level = 2
            else:
                parts.append(f"{int(spare // 60)} h {int(spare % 60):02d} left to deliver")
        out.append({"h": step, "wake": f"Wake up {clock(gt + h * 60)}", "l1": l1, "l2": " - ".join(parts), "level": level})
    return out


def default_hours(fatigue: float, cfg_hours: int, job_left: float | None) -> int:
    """The dial's start: your usual sleep, shorter when that would make the delivery late (never under 1)."""
    h = max(1, min(14, int(cfg_hours or 10)))
    if isinstance(job_left, (int, float)) and job_left < h * 60:
        h = max(1, int(job_left // 60))
    return h
