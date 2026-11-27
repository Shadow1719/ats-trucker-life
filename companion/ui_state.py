"""0.56: one snapshot of everything the web UIs (v6 "Shift", v7 "Logbook") show, built on the Tk thread once a second
from the same sources the v5 screens read (ui_model, the tachograph, the needs, the ledger, the probe state).

Nothing here decides anything new: the verdict is ui_model's, the hours are the tachograph's, the money is the bank /
ledger. What the app does not know (the 14-h window, a stop along the route, the 30-min break) is not invented.
0.69: the settings come from settings_schema (schema() once, settings_values() in every snapshot) - all of them.
"""
from __future__ import annotations

import time

from . import ui_model as um

PARTS = {"truck.wear.engine": "engine", "truck.wear.transmission": "transmission", "truck.wear.cabin": "cabin",
         "truck.wear.chassis": "chassis", "truck.wear.wheels": "wheels", "trailer.wear.body": "body",
         "trailer.wear.chassis": "chassis", "trailer.wear.wheels": "wheels", "trailer.cargo.damage": "cargo"}
SUPPLY_TAGS = ("water", "soda", "coffee", "snacks", "meal")

def schema(app, dev: bool = False) -> dict:
    """0.69: every setting for the web UIs (settings_schema, translated), sent once per language.
    0.74.25.29: dev=True = the Dev Tools window's schema - only the debug cards; Settings never shows them."""
    from . import settings_schema as ss
    t = app.t
    debug = dev

    def field(x):
        label = x.label[1:] if x.label.startswith("@") else t(x.label, lo=_g(x.lo), hi=_g(x.hi), n=getattr(app, "_profile_name", "") or "-", v="")
        return {"key": x.key, "kind": x.kind, "label": label,
                "lo": x.lo, "hi": x.hi, "step": x.step, "unit": x.unit, "wide": x.wide,
                "choices": [[v, lab[1:] if str(lab).startswith("@") else t(lab)] for v, lab in x.choices]}
    from . import feature_levels as fl
    from . import release_scope as rs                 # 0.74.24: only the confirmed features (unless the lab is shown)
    from . import tiers                               # 0.74.25.29: a Base build without the addon: not there at all
    # FW-08 (audit 2026-11-03): a field a Base card shows from another card (the radio's keys on Keys) only while that
    # card is here (its addon on); a card left with nothing to show is not drawn; the categories follow the same cards
    home = {}
    for g in ss.all_features():
        for x in g.fields:
            home.setdefault(x.key, g)

    from .settings_store import store_known

    lab = rs.lab_shown(app.settings)

    def fields_of(f):
        return [x for x in f.fields if not tiers.key_locked(x.key) and store_known(x.key)
                and (dev or lab or not rs.lab_field(x.key))                 # 2026-11-05: LAB-only settings
                and (dev or home.get(x.key, f).id == f.id or rs.visible(app.settings, home[x.key]))]

    from .edition import edition
    ed = edition()

    def shown(f):
        if f.debug != dev or tiers.locked(f.id) or not (dev or rs.visible(app.settings, f)):
            return False
        if f.on and not store_known(f.on):                  # 2026-11-05: its switch lives in an addon not here
            return False
        if f.id == "radial_x" and ed != "dev":                # the actions ring: only with an addon's items in it
            from .modules import radial_of
            if not radial_of(ed):
                return False
        return bool(fields_of(f)) or not f.fields or bool(f.on or f.actions or f.panel)
    feats = [{"id": f.id, "page": f.page, "title": t(f.title), "hint": t(f.hint, v=_version(), n="") if f.hint else "",
              "on": f.on, "on_label": t(f.on_label) if f.on_label else "", "mod": f.mod, "panel": _panel_here(f.panel),
              "fields": [field(x) for x in fields_of(f)],
              "actions": [[a, t(lab)] for a, lab in f.actions],
              "tags": list(f.tags), "status": bool(f.status or f.actions), "cat": ss.category(f),
              # 0.74.23.24: Easy / Medium / Real / Custom - the values shown on a level (keys, paths, sounds ...)
              "lv": fl.has_levels(f), "free": [x.key for x in f.fields if fl.free(x)] if fl.has_levels(f) else []}
             for f in ss.features() if shown(f)]
    from .presets import PRESET_NAMES

    def in_cat(c):
        return [f for f in ss.cat_features(c, debug) if shown(f)]
    cats = [c for c in ss.CATEGORIES if in_cat(c)]          # 0.73.66: the v5 categories
    return {"pages": [{"id": p, "name": t("pg_" + p), "desc": t("pgd_" + p), "preset": p in ss.PAGE_PRESET} for p in ss.PAGES],
            "cats": [{"id": c, "name": t("cat_" + c), "preset": c in ss.CAT_PRESET} for c in cats],
            "order": {f.id: i for i, f in enumerate(f for c in cats for f in in_cat(c))},
            "features": feats, "levels": [["real", t("lv_default")]],    # 2026-11-05: Default (= the old Real) + Custom
            "text": {k: t(k) for k in ("set_advanced", "set_hide", "set_restore", "set_mod", "set_search", "set_found",
                                       "set_nothing", "set_on", "set_off", "set_press", "set_classic", "pre_level", "maint_unknown",
                                       "pre_custom", "lv_custom", "lv_back", "lv_all", "lv_all_hint", "lv_mixed",
                                       "lv_default", "lv_reset_all", "lv_all_default",
                                       "lv_card_hint", "diag_send_t", "diag_send_b", "diag_send_go", "diag_send_no")}}


def _panel_here(name):
    """ S14: the price / tag / truck panels are Real Economy's (ui_panels) - no button for a panel that
    cannot open in this build."""
    if not name:
        return None
    from .ui_web import _panels
    mod = _panels()
    if name in ("prices", "tags", "truck") and (mod is None or name not in mod.PANELS):
        return None
    return name


def _g(v):
    return "" if v is None else f"{v:g}" if isinstance(v, float) else str(v)


SV_MAX_AGE = 4.0                                   # what changes on its own (a status, a game event) shows within this


def settings_values(app) -> dict:
    """Every schema value now. 0.74.25.35: built again only after a settings write / a card action, or after
    SV_MAX_AGE (it was ~60 ms, every second); the statuses and the open cards are always fresh."""
    from . import app_settings
    st = app.settings_store()
    now = time.monotonic()
    rev = (app_settings.REV[0], getattr(st, "rev", 0), getattr(app, "_act_rev", 0), getattr(app, "lang", ""))
    cached = getattr(app, "_sv_cache", None)
    if cached is None or cached[1] != rev or now - cached[0] > SV_MAX_AGE:
        cached = app._sv_cache = (now, rev, _settings_values(app, st, now))
    return {**cached[2], "status": dict(getattr(app, "_fstatus", {}) or {}),
            "open": list(app.settings.get("set_open") or [])}


def _settings_values(app, st, now) -> dict:
    """Every schema value now (Windows switches only every 10 s: they ask the disk)."""
    from . import settings_schema as ss
    from . import presets as pr
    cache = getattr(app, "_sys_vals", None)
    if cache is None or now - cache[0] > 10:
        cache = app._sys_vals = (now, {k: _safe(st.get, k) for k in ss.all_keys() if k.startswith("sys.")})
    out = dict(cache[1])
    for k in ss.all_keys():
        if not k.startswith("sys."):
            out[k] = _safe(st.get, k)
    tgt = app._preset_target()
    levels = {p: pr.current(key, tgt) for p, key in ss.PAGE_PRESET.items()}
    levels.update({c: pr.current(key, tgt) for c, key in ss.CAT_PRESET.items()})
    from . import feature_levels as fl                   # 0.74.23.24: each card's level, the last one, all of them
    flv = {f.id: _safe(fl.level_of, app.settings, st, f) for f in fl.cards()}
    flast = {f.id: fl.last_of(app.settings, f) for f in fl.cards()}
    seen = set(flv.values())
    glv = seen.pop() if len(seen) == 1 else None
    extra = {}
    if hasattr(app, "maint_rows"):
        extra["maint"] = _safe(app.maint_rows)
    if hasattr(app, "loyalty_rows"):
        extra["loyalty"] = _safe(app.loyalty_rows)
    if hasattr(app, "version_rows"):
        extra["versions"] = _safe(app.version_rows)
    if hasattr(app, "modcfg_rows"):                       # 0.74.23.18: every mod's settings in one place
        extra["modcfg"] = _safe(app.modcfg_rows)
    return {"v": out, "levels": levels, "panels": extra, "flv": flv, "flast": flast, "glv": glv}


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001 - one value must never break the page
        return None


def _num(v):
    return v if isinstance(v, (int, float)) else None


def _dist(km, us: bool) -> str:
    return (f"{km * 0.621371:,.0f} mi" if us else f"{km:,.0f} km") if isinstance(km, (int, float)) and km else "–"


def hours(tacho: dict | None, intervals, now) -> dict:
    if not tacho or not tacho.get("known"):
        return {"known": False}
    out = {k: tacho.get(k) for k in ("drive_left", "drive_left_signed", "day", "day_max", "week", "week_max",
                                     "two_weeks", "two_weeks_max", "resting", "rest", "day_rest_needed",
                                     "since_day_start")}
    out["known"] = True
    out["text"] = {k: um.hm(tacho.get(k)) for k in ("drive_left_signed", "day", "day_max", "week", "week_max",
                                                    "two_weeks", "two_weeks_max", "rest", "day_rest_needed")}
    lo = (now or 0) - 1440
    out["intervals"] = [[max(s, lo) - lo, min(e, now) - lo] for s, e in (intervals or []) if e > lo and s < now] \
        if isinstance(now, (int, float)) else []
    if isinstance(now, (int, float)):                   # the in-game calendar day so far (for the paper log)
        mid = now - now % 1440
        out["today"] = [[max(s, mid) - mid, min(e, now) - mid] for s, e in (intervals or []) if e > mid and s < now]
        out["now_of_day"] = now - mid
    return out


def job_block(d: dict, us: bool, fuel_text: str, t) -> dict:
    worst = max(((d.get(k), v) for k, v in PARTS.items() if isinstance(d.get(k), (int, float))), default=None)
    w = {"part": t(worst[1]), "pct": round(worst[0] * 100)} if worst else None
    truck = f"{d.get('truck.brand') or ''} {d.get('truck.name') or ''}".strip()
    wear = [{"key": k, "group": k.split(".")[0], "part": t(v), "pct": round(d[k] * 100)}
            for k, v in PARTS.items() if isinstance(d.get(k), (int, float))]
    if not (d.get("job.on") and (d.get("job.from") or d.get("job.to"))):
        return {"on": False, "truck": truck, "worst": w, "fuel": fuel_text, "wear": wear}
    mass = _num(d.get("job.mass"))
    left = _num(d.get("job.left"))
    return {"on": True, "from": d.get("job.from") or "?", "to": d.get("job.to") or "?", "cargo": d.get("job.cargo") or "",
            "mass": (f"{mass * 2.20462:,.0f} lb" if us else f"{mass / 1000:,.1f} t") if mass else "",
            "pay": d.get("job.income") if _num(d.get("job.income")) else None,
            "left_min": left if left and left > 0 else None, "left": um.hm(left) if left and left > 0 else "–",
            "dist": _dist(d.get("job.km"), us), "fuel": fuel_text, "truck": truck, "worst": w, "wear": wear}


# 0.74.26 (docs/MODULAR_BASE.md): the snapshot's addon sections ("needs", "money", "duty", ...) - each addon's
# actions_<group>.py registers its own; an app without the addon sends None for it
STATE_BLOCKS: dict = {}


def state_block(key: str, fn) -> None:
    """fn(app, d, game_time) -> the section's dict."""
    STATE_BLOCKS[key] = fn


def _blocks(app, d, gt) -> dict:
    out = {k: None for k in ("needs", "money", "duty")}
    for k, fn in STATE_BLOCKS.items():
        out[k] = _safe(fn, app, d, gt)
    return out


def _edition() -> str:
    from .edition import edition
    return edition()


def _version() -> str:
    try:
        from .ade import VERSION
        return VERSION
    except Exception:  # noqa: BLE001
        return ""


def build(app, d: dict, st: dict, mp) -> dict:
    t = app.t
    connected = bool(st.get("connected"))
    tacho = app.tacho.status() if connected else None
    moving = isinstance(d.get("truck.speed"), (int, float)) and abs(d["truck.speed"]) > 0.5
    try:
        cond = app.condition.status() if app.condition.config.enabled else None
    except AttributeError:                              # no condition (the needs addon) - or not ready yet
        cond = None
    v = um.verdict(connected=connected, multiplayer=mp, tacho=tacho, needs=getattr(app, "needs", None), condition=cond,
                   speeding=bool(getattr(app, "_speeding", False)), moving=moving)
    p = dict(v.params)
    if "need" in p:
        p["need_name"] = t("v5_need_" + p["need"])
        p["item_name"] = t("v5_tag_" + p["item"]).lower() if p.get("item") else ""
    detail = t(v.key + "_d", **p)
    us = app.settings.get("fuel_unit") == "gal"
    from .app_settings import format_fuel
    gt = _num(d.get("game.time"))
    day = app._game_date() if hasattr(app, "_game_date") else None
    snap = {
        "at": time.time(), "lang": app.lang, "skin": app.settings.get("ui_skin") or "v6",
        "version": _version(), "units": "us" if us else "metric",
        "game": {"connected": connected, "mp": mp, "paused": bool(d.get("game.paused")),
                 "time": gt, "clock": f"{int(gt) % 1440 // 60:02d}:{int(gt) % 60:02d}" if gt is not None else "--:--",
                 "weekday": int(gt) // 1440 % 7 if gt is not None else None,
                 "date": day.isoformat() if day else None,
                 "city": d.get("world.city"), "state": getattr(getattr(app, "where", None), "state", None)},
        "verdict": {"level": v.level, "text": t(v.key, **p), "detail": "" if detail == v.key + "_d" else detail,
                    "more": v.more},
        "hours": hours(tacho, getattr(app.tacho, "intervals", []), app.tacho.last_time),
        "cond": ({"text": (cond.get("title") or "").replace("BAD SLEEP", t("cond_bad_sleep")) or t("cond_rested"),
                  "level": cond.get("level", "bad") if cond.get("title") else "ok"} if cond else None),
        "job": job_block(d, us, format_fuel(d.get("truck.fuel.amount"), app.settings.get("fuel_unit")), t),
        "cb": [{"who": a, "text": b} if b else {"who": "", "text": a}
               for a, _, b in (line.partition(": ") for line in list(getattr(app, "cb_lines", []))[-5:])],
        "feed": [{"when": w, "text": x, "style": s} for w, x, s in reversed(getattr(app, "_feed_lines", [])[-6:])],
        "level": app.settings.get("econ_preset") or "real",
        "set": settings_values(app),
        "schema_rev": f"{app.lang}|{bool(app.settings.get('scope_lab'))}",
        "messages": list(getattr(app, "_web_messages", []))[-4:],
        "map": app.map_state() if hasattr(app, "map_state") else None,
        "alert": getattr(app, "_alert_now", None),
        "ready": app.ready_state() if hasattr(app, "ready_state") else None,   # 2026-11-08: the check + the live log
        "overlay": getattr(app, "_host_overlay", None),   # 0.73.80: a panel / map shown in-window (hosted WebView2)
        "update": getattr(app, "_web_update", None),       # 0.73.82: a new release is ready (startup banner)
        "mods_old": getattr(app, "_web_mods", None),
        "promo": getattr(app, "_web_promo", None),
        "promo_bar": app.promo_bar() if hasattr(app, "promo_bar") else None,
        "nav": getattr(app, "_web_nav", None),             # 2026-11-05: a one-shot "open the Addons tab" (promo_ui)
        "about": app.about_info() if hasattr(app, "about_info") and getattr(app, "_web_about", False) else None,
        "edition": _edition(),                             # 0.74.26: Base pages (Dashboard, Fleet locked)
        # FW-09: None without the radio addon (its switch keeps its value while the addon is off)
        "radio": ({"on": bool(app.settings.get("radio_on")), "now": getattr(app, "_radio_line", None)}
                  if hasattr(app, "_radio_key_event") else None),         # 0.74.26: a Patreon / Discord / YouTube pop-up (promo.py)       # 0.74.9: the generated mods were made on another game version
    }
    snap.update(_blocks(app, d, gt))
    return snap
