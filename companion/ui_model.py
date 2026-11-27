"""v5 UI: what the driver should do now - one verdict, picked by priority, from what the app already knows.

Pure logic (no Tk), so the order can be tested:
  1. no game / multiplayer          5. a need at the warning level (the highest one; what is in reach decides the advice)
  2. over the hours                 6. driving time running out (plan the stop)
  3. falling asleep / hours gone    7. speeding
  4. the body (stretch missed)      8. resting / food waiting / keep rolling
A verdict is (level, i18n key, params): level "bad" (red, stop), "warn" (amber), "ok" (green), "idle" (grey).
``more`` counts the other things that also need attention, so the screen can say "+2 more".
"""
from __future__ import annotations

from dataclasses import dataclass, field

# need -> stock tags that relieve it, best first (needs.STOCK_RELIEF)
NEED_ITEMS = {"thirst": ("water", "soda"), "hunger": ("meal", "snacks"), "fatigue": ("coffee",), "stretch": ()}
ORDER = ("fatigue", "thirst", "hunger", "stretch")


@dataclass
class Verdict:
    level: str
    key: str
    params: dict = field(default_factory=dict)
    more: int = 0


def hm(minutes) -> str:
    if not isinstance(minutes, (int, float)):
        return "–"
    m = int(round(abs(minutes)))
    return f"{'-' if minutes < 0 else ''}{m // 60}:{m % 60:02d}"


def supplies(needs, need: str) -> tuple[str, str | None, int]:
    """Where the driver can get relief for ``need``: ("reach" | "stored" | "none", stock tag, units).
    In reach = the visible cab stock or the bag (usable while driving); stored = only when stopped."""
    if needs is None:
        return "none", None, 0
    stock_on = bool(getattr(needs.config, "stock_enabled", True))
    carry_on = bool(getattr(needs.config, "carry_enabled", True))
    for tag in NEED_ITEMS.get(need, ()):
        if tag == "meal":
            continue                                   # a meal is never "in reach" at the wheel
        n = (needs.stock.get(tag, 0) if stock_on and tag in needs.have else 0) + \
            (1 if carry_on and needs.carry.get(tag) else 0)
        if n > 0:
            return "reach", tag, n
    for tag in NEED_ITEMS.get(need, ()):
        n = needs.hidden.get(tag, 0) if stock_on else 0
        if n > 0:
            return "stored", tag, n
    return "none", None, 0


def verdict(*, connected: bool, multiplayer: str | None = None, tacho: dict | None = None, needs=None,
            condition: dict | None = None, speeding: bool = False, moving: bool = False) -> Verdict:
    out: list[Verdict] = []
    if not connected:
        return Verdict("idle", "v5_wait")
    if multiplayer:
        out.append(Verdict("warn", "v5_mp", {"mp": multiplayer}))
    st = tacho if tacho and tacho.get("known") else None
    levels = dict(needs.level) if needs is not None and needs.config.enabled else {}
    warn_at = needs.config.warn_at if needs is not None else 75
    if st and st["drive_left_signed"] < 0:
        out.append(Verdict("bad", "v5_over", {"over": hm(-st["drive_left_signed"])}))
    if levels.get("fatigue", 0) >= 99.95:
        out.append(Verdict("bad", "v5_sleep_now"))
    elif st and not st["resting"] and 0 <= st["drive_left_signed"] <= 30:
        out.append(Verdict("bad", "v5_hours_out", {"left": hm(st["drive_left"])}))
    for issue in (condition or {}).get("issues", []):
        if issue.get("cause") in ("stretch_missed", "stretch_due"):
            out.append(Verdict(issue.get("level", "warn"), "v5_" + issue["cause"], {"t": issue.get("value", "")}))
    high = sorted((n for n in ORDER if levels.get(n, 0) >= warn_at), key=lambda n: -levels[n])
    for n in high:
        lvl = "bad" if levels[n] >= 95 else "warn"
        pct = round(levels[n])
        if n == "fatigue":
            where, tag, cnt = supplies(needs, n)
            key = "v5_tired_coffee" if where == "reach" and pct < 95 else "v5_tired"
            out.append(Verdict(lvl, key, {"v": pct}))
        elif n == "stretch":
            out.append(Verdict(lvl, "v5_stretch", {"v": pct}))
        else:
            where, tag, cnt = supplies(needs, n)
            if where == "stored" and moving:
                key = "v5_need_stored"
            elif where == "stored" or where == "reach":
                key = "v5_need_reach"
            else:
                key = "v5_need_buy"
            out.append(Verdict(lvl, key, {"need": n, "v": pct, "item": tag or "", "n": cnt}))
    if st and not st["resting"] and 30 < st["drive_left"] <= 90:
        out.append(Verdict("warn", "v5_plan_stop", {"left": hm(st["drive_left"])}))
    if speeding:
        out.append(Verdict("warn", "v5_speeding"))
    if not out:
        if st and st["resting"]:
            need = st["day_rest_needed"]
            done = st["rest"] >= need
            return Verdict("ok", "v5_rested" if done else "v5_resting",
                           {"rest": hm(st["rest"]), "need": hm(need), "left": hm(max(0, need - st["rest"]))})
        if needs is not None and needs.food_pending:
            return Verdict("ok", "v5_food_waiting")
        return Verdict("ok", "v5_roll" if st else "v5_roll_nohours", {"left": hm(st["drive_left"]) if st else ""})
    rank = {"bad": 0, "warn": 1, "ok": 2, "idle": 3}
    out.sort(key=lambda v: rank[v.level])             # stable: within a level the order above stays
    first = out[0]
    first.more = len(out) - 1
    return first


def need_state(level: float, warn_at: float) -> str:
    """Colour of a need meter: ok below the warning, warn up to 95 %, bad above."""
    return "bad" if level >= 95 else "warn" if level >= warn_at else "ok"


def timeline(intervals, now, span: float = 1440.0) -> list[tuple[float, float]]:
    """Driving intervals of the last ``span`` game minutes as (start, end) fractions of the window, 0 = now - span."""
    if not isinstance(now, (int, float)) or span <= 0:
        return []
    lo = now - span
    out = []
    for s, e in intervals or ():
        s, e = max(s, lo), min(e, now)
        if e > s:
            out.append(((s - lo) / span, (e - lo) / span))
    return out
