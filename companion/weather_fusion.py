"""0.73.16: LIVE precipitation on the CLIMATE model's game clock ( - the fusion spec;  the clock).

Who decides what ( section 1):
* wet / dry and the rate: the real radar at the truck's real place (RainViewer), else MET Norway's modelled current
  precipitation, else the climate model's event at the GAME hour. Unknown is never "dry".
* the type (rain / drizzle / snow / mix): the radar says how much, the temperature on the GAME clock says what -
  never sleet / freezing rain from a surface temperature alone.
* lightning: a real convective / electrical signal, filtered by the game's season (no July storm in a game January);
  a weaker signal only inside the climate model's own thunder interval. Heavy rain is not a storm.
* fog / mist: the climate model at the GAME hour (dawn fog), made likelier or vetoed by the real air's moisture moved to
  the game's temperature (dew point -> game RH) - a real noon fog code never puts fog into a game afternoon.
* clouds: 70 % live, 30 % the model's hour. Temperature: separate (temp_profile, the real day on the game clock).

Time: the game day runs ~19x faster than the real one, the map is ~1:20. The state machine works in ACTIVE seconds
(real seconds while the game runs): a change needs a short confirmation, a state lasts a minimum, intensity glides,
and a wet patch left 5 real km behind may end early ( section 6). Every number is 's E default.

Pure logic: ``Fusion.tick(inputs) -> FusionState``; the adapters (radar, MET Norway) and the game write live elsewhere.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# --  E defaults (active seconds unless named) ---------------------------------------------------------------
WET_DEBOUNCE, CORE_DEBOUNCE, DRY_DEBOUNCE = 15.0, 5.0, 30.0
MIN_WET, MIN_DRY = 60.0, 20.0
TAU, CORE_TAU, STOP_FADE = 15.0, 5.0, 20.0
CLASS_DWELL, UNKNOWN_HOLD = 20.0, 120.0
ESCAPE_KM, ESCAPE_DRY_S, ESCAPE_FADE = 5.0, 10.0, 10.0
RADAR_OK_S, RADAR_DEGRADED_S = 20 * 60, 40 * 60
OM_OK_S, OM_DEGRADED_S = 30 * 60, 90 * 60
THUNDER_ON = {"electrical": 5.0, "modeled": 20.0, "candidate": 30.0}
THUNDER_MIN, THUNDER_OFF = 90.0, 60.0
PHASE_HOLD, PHASE_MARGIN = 60.0, 0.5
RATE_CLASSES = (("light", 0.1), ("moderate", 2.5), ("heavy", 7.5), ("exceptional", 50.0))
DRIZZLE_CODES, FREEZING_DRIZZLE = (51, 53, 55), (56, 57)
SNOW_CODES, THUNDER_CODES = (71, 73, 75, 77, 85, 86), (95, 96, 99)
RAIN_CODES = (61, 63, 65, 80, 81, 82, 66, 67)
# renderer rain fraction (not mm/h) per class -  game_looks / our storm look
RENDER = {"drizzle": 0.12, "light": 0.3, "moderate": 0.55, "heavy": 0.8, "exceptional": 0.95}


def rain_rate(dbz: float) -> float:
    """Marshall-Palmer Z = 200 R^1.6 (S8; a display approximation, not a gauge)."""
    return (10 ** (dbz / 10) / 200) ** (1 / 1.6)


def rate_class(rate: float, current: str = "") -> str:
    """The class of a rain rate, with +-15 % hysteresis around each boundary against the current class."""
    names = [n for n, _ in RATE_CLASSES]
    raw = "trace"
    for name, lo in RATE_CLASSES:
        if rate >= lo:
            raw = name
    if current in names and raw in names and raw != current:
        ci, ri = names.index(current), names.index(raw)
        lo = RATE_CLASSES[max(ci, ri)][1]
        if ri > ci and rate <= lo * 1.15:
            return current
        if ri < ci and rate >= lo * 0.85:
            return current
    return raw


def magnus_rh(t: float, td: float) -> float:
    a, b = 17.625, 243.04
    return max(0.0, min(100.0, 100 * math.exp(a * td / (b + td) - a * t / (b + t))))


@dataclass
class Inputs:
    """One tick. Radar / om may be None (unknown). Times in real seconds (UTC epoch)."""
    now: float
    dt_active: float                       # 0 while paused
    moved_km: float = 0.0                  # real-coordinate distance since the last tick (a plausible drive)
    teleport: bool = False
    # radar: {"covered": True/False/None, "frame_time": s, "dbz": float|None (median of wet pixels),
    #         "wet_fraction": 0..1, "core_dbz": float|None}
    radar: dict | None = None
    # the model's current (MET Norway since 0.74.25.26, in Open-Meteo's shape): {"time": s, "code": int, "rate": mm/h, "temp": C, "dew": C, "cloud": %, "cape": J/kg,
    #                      "visibility": m, "wind": m/s}
    om: dict | None = None
    t_game: float | None = None            # the temperature on the game clock (temp_profile / model)
    real_month: int | None = None
    game_month: int = 1
    climate: dict = field(default_factory=dict)   # WeatherModel.at(): falling / level / thunder / fog / fog_level / mist
    thunder_prior: float = 0.0             # the zone / game month's thunder-day share
    thunder_none: bool = False             #  practically_none_E
    cloud_model: float | None = None       # the model's cloud % at the game hour


@dataclass
class FusionState:
    wet: bool = False
    kind: str = ""                 # rain / drizzle / snow / mix / ""
    rate: float = 0.0              # smoothed mm/h (liquid equivalent)
    cls: str = ""                  # drizzle / light / moderate / heavy / exceptional
    render: float | None = None    # the game's rain fraction (None for snow: the game's own precipitation)
    thunder: bool = False
    fog: str = ""                  # "" / mist / light / dense
    cloud: float | None = None
    source: str = "CLIMATE_FALLBACK"
    reasons: list = field(default_factory=list)


class Fusion:
    def __init__(self):
        self.state = FusionState()
        self.wet = None                    # None = not decided yet (a load is not a fresh dry spell)
        self.since = 0.0                   # active seconds in the current wet / dry state
        self.cand_t = 0.0                  # active seconds the opposite candidate has lasted
        self.cand = None
        self.unknown_t = 0.0
        self.rate = 0.0
        self.cls = ""
        self.cls_t = 0.0
        self.fade = 0.0                    # active seconds left of a stop fade
        self.dry_km = 0.0                  # real km driven on dry evidence since the last wet sample
        self.dry_t = 0.0
        self.phase = ""
        self.phase_t = 0.0
        self.th_on = False
        self.th_t = 0.0                    # active seconds of the running thunder episode
        self.th_cand_t = 0.0
        self.th_off_t = 0.0
        self.fog_fade = 0.0
        self.veto_t = 0.0

    # -- sources ------------------------------------------------------------------------------------------------
    @staticmethod
    def _radar(i: Inputs) -> tuple[str, dict | None]:
        """'ok' / 'degraded' / 'unknown' and the radar reading."""
        r = i.radar
        if not r or r.get("covered") is not True or not isinstance(r.get("frame_time"), (int, float)):
            return "unknown", None
        age = i.now - r["frame_time"]
        if age < -120 or age > RADAR_DEGRADED_S:
            return "unknown", None
        return ("ok" if age <= RADAR_OK_S else "degraded"), r

    @staticmethod
    def _om(i: Inputs) -> tuple[str, dict | None]:
        o = i.om
        if not o or not isinstance(o.get("time"), (int, float)):
            return "unknown", None
        age = i.now - o["time"]
        if age < -120 or age > OM_DEGRADED_S:
            return "unknown", None
        return ("ok" if age <= OM_OK_S else "degraded"), o

    def _proposal(self, i: Inputs) -> tuple[str | None, float, str, str, bool]:
        """(wet / dry / None=unknown, rate mm/h, source, reason, coherent core) -  3.1."""
        rq, r = self._radar(i)
        oq, o = self._om(i)
        code = o.get("code") if o else None
        orate = o.get("rate") if o and isinstance(o.get("rate"), (int, float)) else None
        if rq == "ok":
            dbz, frac = r.get("dbz"), r.get("wet_fraction") or 0.0
            if dbz is not None and frac >= 0.5 and dbz >= 15:
                return "wet", rain_rate(dbz), "RADAR_LIVE", "RADAR_ECHO", dbz >= 35
            if dbz is not None and 5 <= dbz < 15 and oq == "ok" and (orate or 0) >= 0.1 and code in RAIN_CODES + SNOW_CODES + DRIZZLE_CODES:
                return "wet", max(rain_rate(dbz), orate), "RADAR_LIVE", "RADAR_WEAK_MODEL_CONFIRMED", False
            if oq == "ok" and code in DRIZZLE_CODES + FREEZING_DRIZZLE and (orate or 0) >= 0.05:
                return "wet", orate, "MODEL_CURRENT", "MODEL_DRIZZLE_RADAR_MISS", False
            if oq == "ok" and code in SNOW_CODES and (orate or 0) >= 0.1:
                return "wet", orate, "MODEL_CURRENT", "MODEL_SNOW_RADAR_MISS", False
            return "dry", 0.0, "RADAR_LIVE", "RADAR_DRY", False
        if oq == "ok":
            precip_code = code in RAIN_CODES + SNOW_CODES + DRIZZLE_CODES + FREEZING_DRIZZLE + THUNDER_CODES
            lim = 0.05 if code in DRIZZLE_CODES + FREEZING_DRIZZLE else 0.1
            if precip_code and (orate or 0) >= lim:
                return "wet", orate, "MODEL_CURRENT", "RADAR_UNKNOWN_MODEL_WET", False
            if not precip_code and (orate or 0) < 0.05:
                return "dry", 0.0, "MODEL_CURRENT", "RADAR_UNKNOWN_MODEL_DRY", False
        if rq == "degraded" and self.wet is not None:
            return ("wet" if self.wet else "dry"), self.rate, "RADAR_LIVE", "DEGRADED_HOLD", False
        return None, 0.0, "", "UNKNOWN", False

    # -- the tick -------------------------------------------------------------------------------------------------
    def tick(self, i: Inputs) -> FusionState:
        st = FusionState(reasons=[])
        dt = max(0.0, i.dt_active)
        if i.teleport:                                         # a new place: no memory of the old one's rain
            self.cand, self.cand_t, self.unknown_t, self.dry_km, self.th_on, self.th_t = None, 0.0, 0.0, 0.0, False, 0.0
            st.reasons.append("TELEPORT_RESET")
        prop, prate, source, why, core = self._proposal(i)
        climate = i.climate or {}
        if prop is None:                                       # unknown: hold the last, then the climate
            self.unknown_t += dt
            if self.wet is not None and self.unknown_t <= UNKNOWN_HOLD:
                prop, prate, source, why = ("wet" if self.wet else "dry"), self.rate, self.state.source, "UNKNOWN_HOLD"
            else:
                falling = climate.get("falling")
                prop = "wet" if falling else "dry"
                lvl = climate.get("level") or "moderate"
                prate = {"drizzle": 0.2}.get(falling, {"light": 1.0, "moderate": 4.0, "heavy": 12.0}.get(lvl, 4.0)) \
                    if falling else 0.0
                source, why = "CLIMATE_FALLBACK", "LIVE_EXPIRED_FALLBACK"
        else:
            self.unknown_t = 0.0
        st.source = source
        st.reasons.append(why)
        want = prop == "wet"
        # distance escape: dry evidence along a real drive releases a wet hold early
        if self.wet and not want:
            self.dry_km += max(0.0, i.moved_km)
            self.dry_t += dt
        elif want:
            self.dry_km, self.dry_t = 0.0, 0.0
        self.since += dt
        if self.wet is None:                                   # first decision: straight to the evidence
            self.wet, self.since = want, 0.0
            self.rate = prate if want else 0.0
        elif want != self.wet:
            if self.cand != want:
                self.cand, self.cand_t = want, 0.0
            self.cand_t += dt
            need = (CORE_DEBOUNCE if core else WET_DEBOUNCE) if want else DRY_DEBOUNCE
            dwell = MIN_DRY if not self.wet else MIN_WET
            escape = self.wet and not want and self.dry_km >= ESCAPE_KM and self.dry_t >= ESCAPE_DRY_S
            core_cut = want and core and self.cand_t >= CORE_DEBOUNCE
            timeout = source == "CLIMATE_FALLBACK" and why == "LIVE_EXPIRED_FALLBACK"
            if (self.cand_t >= need or escape or timeout) and (self.since >= dwell or escape or core_cut or timeout):
                self.wet, self.since, self.cand, self.cand_t = want, 0.0, None, 0.0
                if not want:
                    self.fade = ESCAPE_FADE if escape else STOP_FADE
                    st.reasons.append("DISTANCE_ESCAPE" if escape else "STOP")
        else:
            self.cand, self.cand_t = None, 0.0
        # intensity: glide toward the target, fade out after a stop
        target = prate if self.wet else 0.0
        if self.wet:
            tau = CORE_TAU if core else TAU
            self.rate += (target - self.rate) * (1 - math.exp(-dt / tau)) if dt else 0.0
            if self.rate <= 0 and target > 0:
                self.rate = target * 0.5
        elif self.fade > 0:
            self.fade = max(0.0, self.fade - dt)
            self.rate = self.rate * (self.fade / (self.fade + dt)) if dt else self.rate
            if self.fade == 0:
                self.rate = 0.0
        else:
            self.rate = 0.0
        st.wet = self.wet or self.fade > 0
        st.rate = round(self.rate, 3)
        # the type: the GAME's temperature decides (rain >= 3 C, snow <= -1 C, a mix between; never ice from it)
        oq, o = self._om(i)
        drizzle_code = bool(o and oq == "ok" and o.get("code") in DRIZZLE_CODES)
        if st.wet:
            t = i.t_game
            if t is None:
                ph = "rain"
            elif t >= 3.0:
                ph = "rain"
            elif t <= -1.0:
                ph = "snow"
            else:
                ph = "mix"
            if self.phase and ph != self.phase:
                self.phase_t += dt
                margin_ok = t is None or (ph == "rain" and t >= 3.0 + PHASE_MARGIN) or \
                    (ph == "snow" and t <= -1.0 - PHASE_MARGIN) or ph == "mix"
                if self.phase_t >= PHASE_HOLD and margin_ok:
                    self.phase, self.phase_t = ph, 0.0
            else:
                self.phase, self.phase_t = ph, 0.0
            if self.phase == "rain" and drizzle_code and self.rate <= 0.5:
                st.kind, st.cls = "drizzle", "drizzle"
            else:
                st.kind = self.phase
                c = rate_class(self.rate, self.cls)
                if c != self.cls:
                    self.cls_t += dt
                    if self.cls_t >= CLASS_DWELL or not self.cls:
                        self.cls, self.cls_t = c, 0.0
                else:
                    self.cls_t = 0.0
                st.cls = self.cls if self.cls not in ("", "trace") else "light"
            st.render = None if st.kind == "snow" else RENDER.get(st.cls, 0.3)
        else:
            self.phase, self.cls = "", ""
        # lightning: tiered evidence x the game's season ( section 4)
        st.thunder = self._thunder(i, dt, st)
        # fog: the model's game-hour fog, vetoed by dry real air / strengthened by saturated air
        st.fog = self._fog(i, dt, st)
        # clouds: 70 % live, 30 % the model's hour
        live_cloud = o.get("cloud") if o and oq != "unknown" else None
        if live_cloud is not None and i.cloud_model is not None:
            st.cloud = 0.7 * live_cloud + 0.3 * i.cloud_model
        else:
            st.cloud = live_cloud if live_cloud is not None else i.cloud_model
        if st.wet and st.cloud is not None:
            st.cloud = max(st.cloud, 90.0 if st.cls in ("heavy", "exceptional") else 70.0)
        self.state = st
        return st

    def _thunder(self, i: Inputs, dt: float, st: FusionState) -> bool:
        rq, r = self._radar(i)
        oq, o = self._om(i)
        tier = None
        if o and oq == "ok" and o.get("code") in THUNDER_CODES:
            tier = "modeled"
        elif r and rq == "ok" and (r.get("core_dbz") or r.get("dbz") or 0) >= 40 and o and oq == "ok" \
                and (o.get("cape") or 0) >= 500:
            tier = "candidate"
        climate_storm = bool((i.climate or {}).get("thunder"))
        allowed = False
        reason = ""
        if tier and st.wet:
            t_real = o.get("temp") if o else None
            t_ok8 = t_real is not None and i.t_game is not None and abs(t_real - i.t_game) <= 8
            t_ok5 = t_real is not None and i.t_game is not None and abs(t_real - i.t_game) <= 5
            common = i.thunder_prior >= 0.01 and not i.thunder_none
            if tier == "candidate":
                allowed = common and climate_storm and t_ok8
                reason = "THUNDER_CANDIDATE_IN_CLIMATE_INTERVAL" if allowed else "THUNDER_CANDIDATE_IGNORED"
            elif common:
                allowed = t_ok8
                reason = "THUNDER_MODELED" if allowed else "THUNDER_SEASON_SUPPRESSED"
            else:                                              # rare / none: only a compatible live exception
                allowed = t_ok5 and (i.real_month == i.game_month or i.thunder_prior > 0)
                reason = "THUNDER_RARE_STRONG_OVERRIDE" if allowed else "THUNDER_SEASON_SUPPRESSED"
        elif st.source == "CLIMATE_FALLBACK" and climate_storm and st.wet:
            allowed, reason, tier = True, "THUNDER_CLIMATE_FALLBACK", "modeled"
        if reason:
            st.reasons.append(reason)
        if allowed:
            self.th_cand_t += dt
            self.th_off_t = 0.0
            if not self.th_on and self.th_cand_t >= THUNDER_ON.get(tier, 20.0):
                self.th_on, self.th_t = True, 0.0
        else:
            self.th_cand_t = 0.0
            if self.th_on:
                self.th_off_t += dt
        if self.th_on:
            self.th_t += dt
            invalid = not st.wet and self.th_off_t >= 5
            if invalid or (self.th_t >= THUNDER_MIN and self.th_off_t >= THUNDER_OFF):
                self.th_on, self.th_t, self.th_off_t = False, 0.0, 0.0
        return self.th_on

    def _fog(self, i: Inputs, dt: float, st: FusionState) -> str:
        c = i.climate or {}
        model = "dense" if c.get("fog") and c.get("fog_level") == "dense" else "light" if c.get("fog") else \
            "mist" if c.get("mist") else ""
        oq, o = self._om(i)
        if not o or oq == "unknown" or o.get("dew") is None or i.t_game is None:
            return model                                       # no live moisture: the model as it is
        td = min(o["dew"], i.t_game)
        d = i.t_game - td
        rh = magnus_rh(i.t_game, td)
        if d >= 8 and rh < 55 and oq == "ok":
            self.veto_t += dt
            if model and self.veto_t >= 60:
                st.reasons.append("FOG_DRY_VETO")
                return ""
        else:
            self.veto_t = 0.0
        if model == "mist" and d <= 1 and rh >= 95:            # saturated air: the mist thickens to light fog
            st.reasons.append("FOG_SATURATED")
            return "light"
        return model
