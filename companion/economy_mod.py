"""The ATS Trucker Life economy mod, generated from the game's own definitions (docs/economy/mapping_proposal.md).

Only existing vanilla keys get new values; every other line of a file stays as the game ships it. The mod is rebuilt
from the installed game (+ DLC + map mods) so it follows game updates and whatever map mods are loaded.

Modules (each can be switched off): revenue (cargo unit_reward_per_km by trailer body), jobs (job economy keys),
fuel (country fuel_price + garage/refuel/tow), drivers (hired drivers), bank (loan interest), fines, ferries.

    python -m companion.economy_mod --preset real|relaxed [--out FILE.scs] [--dry-run]
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import argparse
import hashlib
import json
import re
import sys
import os
import threading
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "scs-defs"))
from hashfs import HashFS  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion.autostart import find_ats_dir  # noqa: E402

from companion.game_files import ATS, MODS  # noqa: E402,F401 - 0.74.26: moved, still importable from here
OUT_NAME = "zz_trucker_life_economy.scs"
from companion.game_files import MAP_MODS  # noqa: E402,F401 - moved

# ---- presets (mapping_proposal.md) -------------------------------------------------------------------------
RATES = {  # $ per loaded mile, (Real Life, Relaxed)
    # van / reefer / flatbed: DAT national spot, January 2026; the rest unverified, kept
    "dryvan": (2.32, 2.55), "reefer": (2.81, 3.09), "flatbed": (2.85, 3.14), "bulk": (2.16, 2.38),
    "tanker": (2.85, 3.14), "heavy": (4.25, 4.68), "car": (3.10, 3.41),
}
# vanilla FREIGHT-market pay per mile per unit of the scale. 2026-10-06 (128 / heavy 161) was measured with GDC still
# active above our mod; recalibrated 2026-10-12 without GDC from real offers: corn (bulk) $0.82/mi -> 48.6,
# frac tank (heavy) $1.37/mi -> 51.9 (target / measured x old base)
VANILLA_PER_MI = {"heavy": 52.0}
VANILLA_PER_MI_DEFAULT = 49.0
ADR_EXTRA = (0.05, 0.07)
JOBS = {  # key: (real, relaxed)
    "fixed_revenue": (75, 85), "cargo_market_revenue_coef_per_km": (1.12, 1.12), "driver_revenue_coef_per_km": (0.45, 0.45),
    "abandoned_job_fine": (750, 450), "cargo_damage_cost": (5.0, 3.0), "cargo_damage_cost_factor": (0.04, 0.024),
}
FUEL_KEYS = {"fuel_discount_in_garage": (0.07, 0.10), "refuel_price_base": (175, 140), "refuel_price_factor": (1.5, 1.5),
             "tow_price_base": (500, 400), "tow_price_factor": (0.124, 0.10)}
# 0.40 "slow days": an owner-operator does not find a load everywhere, every time (vanilla 0.1 / 180 / 1800 min)
# 2026-10-12: 0.45 filled ~24 pages (~145 offers of ~260 slots). The player: "max 2 pages on a GOOD day, some days 1-2
# loads or none" -> about 4 % of the slots filled (~10 offers, 2 pages) in Real Life, ~10 % (~4 pages) in Relaxed
# offer lifetime:  suggests 2-6 h ordinary, 6-12 h weak loads -> 2-8 h (Real), 3-12 h (Relaxed)
MARKET = {"no_cargo_prob": (0.96, 0.90), "cargo_validity_min": (120, 180), "cargo_validity_max": (480, 720)}
# 0.52 market day: the game reads the mod once per start, so the app picks the day's market before each session, from
# the in-game weekday (Friday 0.85, weekend 0.45) and a roll: (name, chance %, factor on the filled slots)
MOODS = (("dead", 10, 0.15), ("slow", 20, 0.5), ("normal", 50, 1.0), ("good", 20, 1.5))
WEEKDAY = (1.0, 1.0, 1.0, 1.0, 0.85, 0.45, 0.45)      # game day 0 = Monday
# 0.55.9: every number of the load market can be set in the app (Settings > Economy mod > Loads); these are the defaults
MARKET_CFG = {"fill_real": 4.0, "fill_relaxed": 10.0, "life_min_h": 2.0, "life_max_h": 8.0,
              "dead": 10, "slow": 20, "good": 20, "dead_x": 15, "slow_x": 50, "good_x": 150,
              "fri": 85, "sat": 45, "sun": 45, "weigh": 10, "wear": 100}
# 0.64.5 realistic wear (def/damage_data.sii, per km driven; 1.0 = 100 % worn). The game's rates are global (no
# per-brand key exists): vanilla tires are worn out after 50,000 km, the cab and chassis never age. Our
# rates come from service lives, written as "km to 100 %" so they read like the real thing (ESTIMATES, to be
# calibrated): tires ~320,000 km (200k mi), engine / gearbox overhaul ~1.6 M km (B10-B50 1-1.2 M mi), service
# wear (the repairable part) ~400-500,000 km, cab / chassis / trailer body slowly (corrosion, seals). "wear" in
# MARKET_CFG scales them all (100 % = these lives, 200 % = twice as fast).
WEAR_LIFE_KM = {
    "engine_wear": 400_000, "transmission_wear": 500_000, "wheel_wear": 500_000,
    "engine_wear_unfixable": 1_600_000, "transmission_wear_unfixable": 1_600_000, "wheel_wear_unfixable": 320_000,
    "cabin_wear": 1_000_000, "chassis_wear": 1_000_000, "cabin_wear_unfixable": 3_200_000,
    "chassis_wear_unfixable": 3_200_000, "trailer_body_wear": 1_000_000, "trailer_chassis_wear": 1_000_000,
    "trailer_wheel_wear": 500_000, "trailer_body_wear_unfixable": 3_200_000,
    "trailer_chassis_wear_unfixable": 3_200_000, "trailer_wheel_wear_unfixable": 320_000,
}


def wear_rates(pct: float = 100) -> dict:
    k = max(0.25, min(3.0, float(pct) / 100))
    return {key: float(f"{k / km:.3g}") for key, km in WEAR_LIFE_KM.items()}


# 0.55.13 weigh station call-in %, after  (vanilla 60): Real is the default
WEIGH_PRESETS = (("real", 10), ("easy", 5), ("relaxed", 2))


# 0.69 (the player: "the bank must give you the first loan much later and much smaller - it has to trust you"):
#  credit tiers (estimates): Starter $25k, Established $75k, Proven $175k, Strong $350k. The game grants
# credit by player level (def/special_event_data.sii: credit_limit[] at level_for_credit_raise[]) after
# jobs_before_first_loan deliveries; the loan offers themselves are def/bank_data.sii (amount, weeks). Levels: the game
# gives 1 XP per km delivered (+ parking / skill bonuses, ~500-1,100 a job; economy_data_xp level_xp[]): level 15 ~ 25-35
# loads, 30 ~ 95-150, 45 ~ 190-300 (0.69.2 had 8 / 16 / 25 - reached far too soon, the player).
BANK_CFG = {"first_loan_jobs": 20, "lvl1": 0, "limit1": 25000, "lvl2": 15, "limit2": 75000, "lvl3": 30, "limit3": 175000,
            "lvl4": 45, "limit4": 350000, "loan1": 5000, "loan2": 20000, "loan3": 60000, "loan4": 150000,
            # 0.74.13: ATS's interest_rate is ANNUAL (observed installments reject a "23 % in total"
            # reading), so our APRs were fine - the TERMS were the problem: $150k over 26 weeks = ~$840 / game day.
            # Real-length terms by default: 6 months / 1 / 3 / 5 years; "compressed" 1 = the old short ones.
            "weeks1": 26, "weeks2": 52, "weeks3": 156, "weeks4": 260, "compressed": 0,
            # 0.69: the bank's trust from your Ledger (credit.py), filled in by the app at build time: trust_on 1 =
            # every level limit is capped at trust_limit; trust_limit 0 = no loan yet
            "trust_on": 0, "trust_limit": 0}


def bank_cfg(cfg: dict | None) -> dict:
    out = dict(BANK_CFG)
    for k, v in (cfg or {}).items():
        if k in out:
            try:
                out[k] = int(float(v))
            except (TypeError, ValueError):
                pass
    return out


def credit_tiers(text: str, c: dict) -> tuple[str, int]:
    """special_event_data: the first-loan delay and the credit limit per player level (all array lines rewritten)."""
    blocked = c.get("trust_on") and c.get("trust_limit", 0) <= 0
    t, n = set_key(text, "jobs_before_first_loan", 9999 if blocked else c["first_loan_jobs"])
    lines = [ln for ln in t.split("\n") if not re.match(r"\s*(level_for_credit_raise|credit_limit)\[\]", ln)]
    cap = c["trust_limit"] if c.get("trust_on") and c.get("trust_limit", 0) > 0 else None
    tiers = sorted({(c[f"lvl{k}"], min(c[f"limit{k}"], cap) if cap else c[f"limit{k}"]) for k in range(1, 5)})
    add = []
    for lvl, lim in tiers:
        add += [f"\tlevel_for_credit_raise[]:\t{lvl}", f"\tcredit_limit[]:\t\t\t{lim}"]
    for i, ln in enumerate(lines):
        if re.match(r"\s*jobs_before_first_loan", ln):
            lines[i + 1:i + 1] = add
            return "\n".join(lines), n + len(tiers)
    return text, 0


def market_cfg(cfg: dict | None) -> dict:
    out = dict(MARKET_CFG)
    for k, v in (cfg or {}).items():
        if k in out:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                pass
    return out


def market_day(game_time, roll: float, cfg: dict | None = None) -> tuple[str, float, str]:
    """(mood, factor, weekday name) for a session starting at game_time; roll in [0, 1)."""
    c = market_cfg(cfg)
    day = int(game_time // 1440) % 7 if isinstance(game_time, (int, float)) else 0
    normal = max(0.0, 100 - c["dead"] - c["slow"] - c["good"])
    moods = (("dead", c["dead"], c["dead_x"] / 100), ("slow", c["slow"], c["slow_x"] / 100), ("normal", normal, 1.0),
             ("good", c["good"], c["good_x"] / 100))
    total = sum(m[1] for m in moods) or 1
    acc, name, f = 0.0, "normal", 1.0
    for name, pct, f in moods:
        acc += pct / total
        if roll < acc:
            break
    week = (1.0, 1.0, 1.0, 1.0, c["fri"] / 100, c["sat"] / 100, c["sun"] / 100)
    return name, f * week[day], ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day]


# 0.73.84: a bad day (weekend x slow/dead) used to stack the fill down to ~1 % - whole cities empty of a given trailer
# (the maintainer: many cities with no dryvan loads, waiting did not help). Floor the day factor so a bad day at most halves the
# base fill instead of cutting it ~5x. The mood NAME shown to the player stays honest; only the collapse is capped.
FILL_FACTOR_FLOOR = 0.5


def no_cargo_for(preset: str, factor: float, cfg: dict | None = None) -> float:
    c = market_cfg(cfg)
    base_fill = c["fill_real" if preset == "real" else "fill_relaxed"] / 100
    fill = base_fill * max(FILL_FACTOR_FLOOR, factor)
    return round(1 - min(0.9, max(0.01, fill)), 4)


def set_market(out: Path, preset: str, factor: float, cfg: dict | None = None) -> bool:
    """Rewrite only no_cargo_prob inside an existing economy mod (ATS must be closed). False: nothing to do."""
    if not out.is_file():
        return False
    with zipfile.ZipFile(out) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    done = False
    for k, (info, data) in enumerate(items):
        if info.filename == "def/economy_data.sii":
            text, n = set_key(data.decode("utf-8", "replace"), "no_cargo_prob", no_cargo_for(preset, factor, cfg))
            if not n:
                return False
            items[k] = (info, text.encode("utf-8"))
            done = True
    if not done:
        return False
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            z.writestr(info, data)
    tmp.replace(out)
    from .mod_bundle import written
    written(out)
    return True
DRIVERS = {"fuel_cost_per_km": ((0.27, 0.33), (0.24, 0.30)), "driver_maintenance_cost": ((0.21, 0.25), (0.17, 0.20))}
# annual rates by use ( planning bands): emergency cash, operating reserve, used tractor, new tractor
LOANS = {"loan1": (0.18, 0.16), "loan2": (0.14, 0.12), "loan3": (0.12, 0.10), "loan4": (0.09, 0.07)}
COMPRESSED_WEEKS = (8, 12, 16, 26)
OLD_WEEKS = (8, 12, 16, 26)                       # the 0.69 defaults: migrated once to the real terms
RELAXED_LIMITS = (35000, 100000, 225000, 450000)  #  4.2 (Real = BANK_CFG limit1-4)
# 0.74.13 "insurance" (opt-in,  2-4): the game's coinsurance as a plain deductible - Real $2,500, Relaxed
# $1,000, no % share, no per-claim steps (the reported rule: max(min(bill, fixed), bill x ratio)). Experimental: the
# game accepting a 0 ratio is test T8.
INSURANCE = {"coinsurance_fixed_base": (2500, 1000), "coinsurance_fixed_min": (2500, 1000),
             "coinsurance_fixed_max": (2500, 1000), "coinsurance_fixed_inc": (0, 0), "coinsurance_fixed_dec": (0, 0),
             "coinsurance_ratio_base": (0.0, 0.0), "coinsurance_ratio_min": (0.0, 0.0), "coinsurance_ratio_max": (0.0, 0.0),
             "coinsurance_ratio_inc": (0.0, 0.0), "coinsurance_ratio_dec": (0.0, 0.0)}
FINES = {0: (1000, 600), 1: (1000, 600), 2: (400, 240), 3: (150, 90), 4: (150, 90), 5: (250, 150), 6: (250, 150),
         7: (1000, 600), 8: (1500, 900), 9: (2500, 1500), 12: (500, 300), 13: (2000, 1200)}
FREE_FERRIES = ("bolivar", "galveston", "cameron", "holly", "cote_blanche", "fourchon", "port_aransas")
# EIA retail diesel by PADD, $/gal, late Sep 2026 (handoff §5) - used until the live fuel updater exists
PADD_DIESEL = {"1": 6.137, "2": 6.526, "3": 5.955, "4": 6.407, "5": 7.357, "CA": 8.181}
STATE_PADD = {**{s: "1" for s in "CT DE DC FL GA ME MD MA NH NJ NY NC PA RI SC VT VA WV".split()},
              **{s: "2" for s in "IL IN IA KS KY MI MN MO NE ND SD OH OK TN WI".split()},
              **{s: "3" for s in "AL AR LA MS NM TX".split()}, **{s: "4" for s in "CO ID MT UT WY".split()},
              **{s: "5" for s in "AK AZ HI NV OR WA".split()}, "CA": "CA"}
GALLON_L = Decimal("3.785411784")
MODULES = ("revenue", "jobs", "market", "fuel", "drivers", "bank", "fines", "ferries", "unlock", "weigh", "wear", "fleet_pay",
           "insurance", "own_sleep")
DEFAULT_OFF = frozenset({"fleet_pay", "insurance"})     # opt-in: never switched on by an empty / older module list


def selected_modules(saved, sleep_menu=True) -> list[str]:
    """0.74.23.41 (an audit): the one answer to "which modules does the economy mod hold", for the UI ticks, the
    Generate button and the automatic rebuild alike. An empty / missing list = every module except the opt-in ones;
    "own_sleep" follows the Sleep menu switch, never the list."""
    base = [m for m in MODULES if m in saved] if saved else [m for m in MODULES if m not in DEFAULT_OFF]
    mods = [m for m in base if m != "own_sleep"]
    if sleep_menu is not False:
        mods.append("own_sleep")
    return mods
# 0.74.12 "fleet_pay": hired drivers paid like real US company drivers. The game's driver_* coefficients
# are SALARY coefficients (the wage = minimal_driver_salary + 15 x coef $/km, x a level uplift: vanilla 350 + 0.67 ->
# the maintainer's "$367 / delivery + $16.98 / mi"). 0.025 -> ~$0.60/mi (OTR 50-80 CPM). They also pay the PLAYER's Quick Jobs
# (you drive a company truck = company-driver pay). Fuel / maintenance+insurance stay the "drivers" module's (already
# US-sized). The garage plan (weekly profit target behind the productivity %) follows the smaller profits.
FLEET_PAY = {"minimal_driver_salary": (25, 40), "driver_revenue_coef_per_km": (0.025, 0.030),
             "driver_cargo_market_revenue_coef_per_km": (0.025, 0.030), "driver_max_cargo_damage": (0.5, 0.5),
             "garage_prod_plan_tiny": (500, 700), "garage_prod_plan_small": (1500, 2100), "garage_prod_plan_large": (2500, 3500)}
# 0.55.13 "weigh": how often an open weigh station calls you in (def/world/trigger_action.sii, trig_action.weigh
# weigh_req, vanilla 0.6); the % is market_cfg["weigh"]
# 0.51 "unlock": trucks, parts and owned trailers have no level lock (unlock: N -> 0) - money is the only limit
UNLOCK_FOLDER = "def/vehicle"
GENERATOR = 10          # bump when a new build would differ: the app rebuilds an existing mod once


def body_class(body_types: list[str], oversize: bool) -> str:
    b = set(body_types)
    if oversize or "_oversize" in b or any(x.startswith(("_frack", "_lowboat")) for x in b):
        return "heavy"
    if any(x.startswith(("_car_", "_van_", "_tran")) for x in b):
        return "car"
    if b & {"fueltank", "chemtank", "gastank", "foodtank"}:
        return "tanker"
    if "refrigerated" in b:
        return "reefer"
    if b and b <= {"lowboy"}:
        return "heavy"
    if b & {"flatbed", "dropdeck", "log", "lowboy"}:
        return "flatbed"
    if b & {"hopper", "silo", "bulkfeed", "dumper", "chipvan", "livestock"}:
        return "bulk"
    return "dryvan"


# ---- reading the game: moved to game_files.py (0.74.26, docs/MODULAR_BASE.md - the mods integration in Base reads
# the game's archives too); still importable from here
from companion.game_files import (_INDEX, _INDEX_LOCK, _INDEX_PREFIXES, _INDEX_STATE, Source,  # noqa: E402,F401
                                  _index_file, _index_load, active_mods, index_save)


# 2026-11-04: moved to game_files.py (the paid addons' mods read the game without the economy generator); still
# importable from here
from companion.game_files import archive_paths, collect, first, game_signature, sources  # noqa: E402,F401


# ---- editing ---------------------------------------------------------------------------------------------------
from .sii_text import fmt, get_key, set_key  # noqa: E402,F401 - 0.74.26: moved (Base's generators use them)


def rescale_reward(old: float, bodies, oversize: bool, adr: bool, preset: str = "real",
                   vanilla_per_mi: float | None = None) -> float:
    """The revenue module's rule for one cargo (0.69: also used by cargo_mod, so new cargo pays like the rest)."""
    i = 0 if preset == "real" else 1
    cls = body_class(list(bodies), oversize)
    rate = RATES[cls][i] + (ADR_EXTRA[i] if adr else 0)
    vpm = vanilla_per_mi or VANILLA_PER_MI.get(cls, VANILLA_PER_MI_DEFAULT)
    return round(float(old) * rate / vpm, 4)


def build(preset: str = "real", modules=MODULES, srcs: list[Source] | None = None, fuel_override: dict | None = None,
          vanilla_per_mi: float | None = None, only: str | None = None, market: dict | None = None,
          bank: dict | None = None) -> tuple[dict[str, str], dict]:
    """Returns {path in the mod: new text} and a report. only=<archive name>: a map-mod add-on with just that
    archive's states (fuel) and ferries; otherwise the main mod with the game + DLC only."""
    i = 0 if preset == "real" else 1
    srcs = srcs if srcs is not None else sources()
    out, rep = {}, {"preset": preset, "modules": list(modules), "changed": {}, "archives": [s.name for s in srcs]}

    def note(group, n=1):
        rep["changed"][group] = rep["changed"].get(group, 0) + n

    if only:
        modules = [m for m in modules if m in ("fuel", "ferries")]
    if "revenue" in modules:
        for path, (text, arch) in collect(srcs, "def/cargo").items():
            old = get_key(text, "unit_reward_per_km")
            if old is None:
                continue
            bodies = re.findall(r"^\s*body_types\[\]\s*:\s*(\S+)", text, re.M)
            over = (get_key(text, "oversize") or "").startswith("true") or (get_key(text, "overweight") or "").startswith("true")
            cls = body_class(bodies, over)
            new = rescale_reward(float(old), bodies, over, bool(get_key(text, "adr_class")), preset, vanilla_per_mi)
            t2, n = set_key(text, "unit_reward_per_km", max(0.0001, new))
            if n:
                out[path] = t2
                note("cargo_" + cls)
    econ = first(srcs, "def/economy_data.sii") if not only else None
    if econ and ({"jobs", "market", "fuel", "drivers", "fleet_pay"} & set(modules)):
        t = econ[0]
        c = market_cfg(market)
        mk = {"no_cargo_prob": (no_cargo_for("real", 1.0, c), no_cargo_for("relaxed", 1.0, c)),
              "cargo_validity_min": (int(c["life_min_h"] * 60),) * 2,
              "cargo_validity_max": (int(max(c["life_max_h"], c["life_min_h"]) * 60),) * 2}
        for group, table in (("jobs", JOBS), ("market", mk), ("fuel", FUEL_KEYS), ("drivers", DRIVERS),
                             ("fleet_pay", FLEET_PAY)):          # fleet_pay last: it overrides jobs' driver coefficient
            if group in modules:
                for k, v in table.items():
                    t, n = set_key(t, k, v[i])
                    note(group, n)
        out["def/economy_data.sii"] = t
    if not only and ({"bank", "insurance"} & set(modules)) and (bdata := first(srcs, "def/bank_data.sii")):
        t = bdata[0]
        bc = bank_cfg(bank)
        if i == 1 and all(bc[f"limit{k}"] == BANK_CFG[f"limit{k}"] for k in range(1, 5)):
            bc.update({f"limit{k}": RELAXED_LIMITS[k - 1] for k in range(1, 5)})   # Relaxed: a looser bank
            if bc.get("trust_on") and bc.get("trust_limit"):
                bc["trust_limit"] = int(bc["trust_limit"] * RELAXED_LIMITS[0] / BANK_CFG["limit1"])
        for k, (unit, v) in enumerate(LOANS.items(), start=1) if "bank" in modules else ():
            weeks = COMPRESSED_WEEKS[k - 1] if bc.get("compressed") else bc[f"weeks{k}"]
            t, n = set_key(t, "interest_rate", v[i], unit=f"bank.data.{unit}")
            t, n2 = set_key(t, "amount", bc[f"loan{k}"], unit=f"bank.data.{unit}")
            t, n3 = set_key(t, "duration", weeks, unit=f"bank.data.{unit}")
            note("bank", n + n2 + n3)
        if i == 1 and "bank" in modules:
            t, n = set_key(t, "overdraft_duration", 10)   # : Relaxed gets 10 days to recover, Real keeps 5
            note("bank", n)
        if "insurance" in modules:
            for k, v in INSURANCE.items():
                t, n = set_key(t, k, v[i])
                note("insurance", n)
        out["def/bank_data.sii"] = t
        if "bank" in modules and (se := first(srcs, "def/special_event_data.sii")):
            t2, n = credit_tiers(se[0], bc)
            if n:
                out["def/special_event_data.sii"] = t2
                note("bank_trust", n)
    if not only and "fines" in modules and (pol := first(srcs, "def/police_data.sii")):
        t = pol[0]
        for idx, v in FINES.items():
            t, n = set_key(t, f"fine_amounts[{idx}]", v[i])
            note("fines", n)
        out["def/police_data.sii"] = t
    if "fuel" in modules and fuel_override is None:
        from . import fuel_prices                     # weekly EIA prices (cached), else the built-in table
        fuel_override = fuel_prices.per_state(fuel_prices.get(), STATE_PADD) or None
        rep["fuel_week"] = (fuel_prices.cached() or {}).get("week")
    if "fuel" in modules:
        for path, (text, arch) in collect(srcs, "def/country").items():
            if only and arch != only:
                continue
            code = (get_key(text, "country_code") or "").strip('"')
            old = get_key(text, "fuel_price")
            if not old:
                continue
            if fuel_override and code in fuel_override:
                per_gal = Decimal(str(fuel_override[code]))
            elif code in STATE_PADD:
                per_gal = Decimal(str(PADD_DIESEL[STATE_PADD[code]]))
            else:
                per_gal = None                      # Canada / Mexico: no source yet -> vanilla (map mod) value
            per_l = (per_gal / GALLON_L) if per_gal is not None else Decimal(old)
            if i == 1:
                per_l *= Decimal("0.90")
            places = Decimal(1).scaleb(-max(3, len(old.split(".")[1]) if "." in old else 3))
            t2, n = set_key(text, "fuel_price", float(per_l.quantize(places, ROUND_HALF_UP)))
            if n:
                out[path] = t2
                note("fuel_states")
    if "ferries" in modules:
        for path, (text, arch) in collect(srcs, "def/ferry/connection").items():
            if (only and arch != only) or (not only and not arch.startswith(("def", "dlc"))):
                continue
            if get_key(text, "price") is None:
                continue
            old = float(get_key(text, "price"))
            free = any(f in path.lower() for f in FREE_FERRIES)
            t2, n = set_key(text, "price", 0 if free else (round(old) if i == 0 else round(old * 0.8)))
            if n and t2 != text:
                out[path] = t2
                note("ferries")
    if not only and ({"weigh", "own_sleep"} & set(modules)) and (trig := first(srcs, "def/world/trigger_action.sii")):
        t2, hit = trig[0], False
        if "weigh" in modules:
            pct = max(0.0, min(100.0, market_cfg(market)["weigh"])) / 100
            t2, n = re.subn(r"(trigger_action\s*:\s*trig_action\.weigh\s*\{[^}]*?num_params\[\]\s*:\s*)[\d.]+",
                            lambda m: m.group(1) + f"{pct:g}", t2, count=1)
            if n:
                note("weigh")
                hit = True
        if "own_sleep" in modules:
            # 0.74.16 (the maintainer: "block the map's trigger, use only ours"): the game's sleep spots for large vehicles
            # (trig_action.hud_parking - every truck stop / rest area / motel sleep) no longer take a truck; the app's
            # own sleep menu is the only one (Enter at a sleep spot, the sleep key, the X ring)
            t2, n = re.subn(r'(trigger_action\s*:\s*trig_action\.hud_parking\s*\{[^}]*?)\s*str_params\[\]\s*:\s*"truck"',
                            lambda m: m.group(1), t2, count=1)
            if n:
                note("own_sleep")
                hit = True
        if hit:
            out["def/world/trigger_action.sii"] = t2
    if not only and "wear" in modules and (dmg := first(srcs, "def/damage_data.sii")):
        t2, changed = dmg[0], 0
        for key, value in wear_rates(market_cfg(market)["wear"]).items():
            t2, n = set_key(t2, key, f"{value:g}")
            changed += n
        if changed:
            out["def/damage_data.sii"] = t2
            note("wear")
    if not only and "unlock" in modules:
        # only the game + DLC files: a truck mod's own files stay its business (and a copy could fight its updates).
        # 2026-11-05 (the maintainer: an 18-speed Volvo hunting 1-3-1 at take-off with Zeemods): the winner of each path is
        # what the game loads - a path a MOD overrides (its engines / transmissions) was copied from vanilla anyway
        # and, our mod sitting on top, put the vanilla file back over the mod's. Now: only where the game / a DLC wins.
        latest: dict[str, Source] = {}
        for src in srcs:                                   # the game's order: later sources win
            for p in src.walk(UNLOCK_FOLDER):
                if p.endswith((".sii", ".sui")):
                    latest[p] = src
        latest = {p: s for p, s in latest.items() if s.name.startswith(("def", "dlc"))}
        lock = re.compile(r"^(\s*unlock\s*:\s*)([1-9]\d*)", re.M)
        for p, src in latest.items():
            text = src.read(p)
            if text and lock.search(text):
                out[p] = lock.sub(lambda m: m.group(1) + "0", text)
                note("unlock")
    return out, rep


MOD_ICON = res.find("assets", "mod_icon.jpg")   # 0.55.5: the Trucker Life logo

MANIFEST = """SiiNunit
{{
mod_package : .package_name
{{
	package_version: "{version}"
	display_name: "ATS Trucker Life - Economy{extra} ({preset})"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "other"
	compatible_versions[]: "1.60.*"
	description_file: "description.txt"
}}
}}
"""


def write(files: dict[str, str], rep: dict, out: Path, version: str = "1.0") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST.format(version=version, extra=rep.get("extra", ""), preset="Real Life" if rep["preset"] == "real" else "Relaxed"))
        z.writestr("description.txt", "Generated by ATS Trucker Life from the game's own definitions.\n"
                   + json.dumps(rep["changed"], indent=1)
                   + (f"\nBuilt with {len(rep['dlc'])} DLC installed." if "dlc" in rep else ""))
        for p, t in sorted(files.items()):
            z.writestr(p, t)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    from .mod_bundle import written
    return written(out)


def addon_slug(archive: str) -> str:
    stem = re.sub(r"[_ (]*v?\d[\d.]*\w*\)?$", "", Path(archive).stem.lower())
    return re.sub(r"[^a-z0-9]+", "_", stem).strip("_")


def build_all(preset: str = "real", modules=MODULES, mods: Path = MODS, market: dict | None = None,
              bank: dict | None = None) -> list[tuple[Path, dict, int]]:
    """The main mod (game + DLC) + one add-on per map mod found in the mod folder; enable an add-on with its map mod."""
    srcs = sources(mods=mods)
    files, rep = build(preset, modules, srcs=srcs, market=market, bank=bank)
    rep["signature"] = game_signature(mods=mods)
    rep["dlc"] = sorted(s.name for s in srcs if s.name.startswith("dlc_"))
    from .mod_bundle import part
    done = [(write(files, rep, part(mods, OUT_NAME)), rep, len(files))]
    for old in mods.glob("zz_trucker_life_economy_*.scs"):      # earlier per-map-mod add-ons: one file now
        try:
            old.unlink()
        except OSError:
            pass
    return done                                       # map-mod states are inside the main mod (unused without the map mod)
    for src in srcs:
        if src.name.startswith(("def", "dlc")):
            continue
        f, r = build(preset, modules, srcs=srcs, only=src.name)
        if not f:
            continue
        slug = addon_slug(src.name)
        r["extra"] = " + " + slug.replace("_", " ").title()
        done.append((write(f, r, mods / f"zz_trucker_life_economy_{slug}.scs"), r, len(f)))
    return done


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", choices=("real", "relaxed"), default="real")
    ap.add_argument("--out", default=str(MODS / OUT_NAME))
    ap.add_argument("--modules", default=",".join(MODULES))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    mods = [m for m in a.modules.split(",") if m]
    if a.dry_run:
        files, rep = build(a.preset, mods)
        print(json.dumps({k: rep[k] for k in ("preset", "changed")}, indent=1), len(files), "files")
        return 0
    for out, rep, n in build_all(a.preset, mods):
        print("written", out.name, n, "files", rep["changed"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
