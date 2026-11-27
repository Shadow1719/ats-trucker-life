"""0.61: the one controller that writes the game's weather through the probe (SPF Climate API).

Sources (Settings > Weather for the game): ``local`` = the app's climate model (weather.py) plus the weather events the
CB announced (WeatherSchedule); ``live`` = a real-weather provider (LiveProvider interface); ``off`` = the app lets go
(WEATHER_RELEASE) and never rewrites the weather. LIVE and LOCAL go through the same controller, one at a time.

The controller keeps four things apart:
* desired  - what the source wants now (a GameWeather);
* sent     - the last WEATHER line sent (request id, when);
* ack      - the probe's weather_result for that request id (ok / refused + reason). SPF setters are void: an ok only
             says the calls were made on the game thread, not that the sky changed;
* observed - what the probe reads back afterwards (world.weather_bad / world.rain). Only a matching readback is
             "confirmed".

Rules: no command every frame (minimum interval, dedupe, change thresholds); the lease is renewed while the source
holds, so a crash / disconnect / old app lets the probe restore on its own when the lease runs out.

Intensities here are the game's own parameters (0-1, the range of rain_intensity in the game's def/climate/*/bad.sii
and of SPF's own climate window). The mm/h -> intensity table for LIVE is the app's choice, not a measured relation.

Protocol (proto 1), newline-delimited like TRAFFIC / SKIP:
    WEATHER {"v":1,"id":"...","src":"local","mode":"bad","rain":0.6,"thunder":0.0,"instant":false,"lease_s":120}
    WEATHER_RELEASE {"v":1,"id":"...","reason":"off"}
The probe answers with the event ``weather_result`` {id, ok, reason, ...} and reports ``weather_api`` (proto, caps,
owner, lease left...) in every state message. A probe without ``weather_api`` is an old probe: the app says
"needs the probe update" once and does not retry until the probe reconnects.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field

PROTO = 1
MAX_LINE = 512                          # bytes, the probe refuses longer lines
SOURCES = ("off", "local", "live")
CAPS_KNOWN = ("mode", "rain", "thunder")
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
FIELDS = {"v", "id", "src", "mode", "rain", "thunder", "instant", "lease_s", "transition_game_min"}
RELEASE_FIELDS = {"v", "id", "reason"}
LEASE_MIN, LEASE_MAX = 10, 600          # real seconds


@dataclass(frozen=True)
class GameWeather:
    """What the game should show. rain / thunder None = leave the game's own value."""
    source: str                         # local / live
    mode: str                           # nice / bad
    rain: float | None = None           # 0-1, the game's rain_intensity (bad-weather profiles)
    thunder: float | None = None        # 0-1, the game's thunderstorm probability
    why: str = ""                       # for the log / UI: "model: rain (heavy)", "cb: shower", "live: Rain 2.1 mm"


# -- the sources, normalized -------------------------------------------------------------------------------------------
# The app's choice of game intensities per kind of weather (not a measurement).
RAIN_LEVEL = {("rain", False): 0.45, ("rain", True): 0.8, ("storm", False): 0.75, ("storm", True): 0.95}
# 0.73.15 ( game_looks): rain by its class, drizzle as a few drops
RAIN_BY_LEVEL = {"light": 0.3, "moderate": 0.55, "heavy": 0.8}
DRIZZLE_RAIN = 0.12
# fog density written as is (probe 0.8.5 "fogd=", nice or bad weather):  starts, to be calibrated in game
FOG_DENSITY = {"mist": 0.006, "light": 0.012, "dense": 0.025}


def from_model(at: dict, source: str = "local") -> GameWeather:
    """WeatherModel.at(...) -> GameWeather. Snow: bad weather, the game's own precipitation (a winter mod decides how
    it looks); fog alone: nice (fog is not written in proto 1)."""
    falling = at.get("falling")
    if not falling and at.get("fog") and at.get("fog_level") == "dense":
        # 0.74.5 (the maintainer's test: "dense fog renders a clear sky"): the game's nice weather keeps its blue sky above the
        # fog density - dense fog gets the overcast sky, dry (bad weather, no rain), like the live overcast
        return GameWeather(source, "bad", 0.0, 0.0, "model: dense fog (overcast, dry)")
    if not falling:
        return GameWeather(source, "nice", None, 0.0, f"model: {at.get('sky') or 'dry'}")
    heavy = bool(at.get("heavy"))
    if falling == "snow":
        return GameWeather(source, "bad", None, 0.0, f"model: snow{' (heavy)' if heavy else ''}")
    lvl = at.get("level") or ""
    if falling == "drizzle":                                  # 0.73.15: a few drops, never lightning
        rain = DRIZZLE_RAIN
    elif falling == "rain" and lvl in RAIN_BY_LEVEL:
        rain = RAIN_BY_LEVEL[lvl]
    else:
        rain = RAIN_LEVEL.get((falling, heavy), 0.5)
    return GameWeather(source, "bad", rain, 1.0 if falling == "storm" else 0.0,
                       f"model: {falling}{f' ({lvl})' if lvl else ' (heavy)' if heavy else ''}")


def from_live(reading: dict | None) -> GameWeather | None:
    """A live reading (live_weather.reading) -> GameWeather. mm in the last hour -> the app's chosen intensity."""
    if not reading:
        return None
    if reading.get("source") == "radar":
        intensity = reading.get("radar_intensity")
        if not _finite01(intensity):
            return None
        cloud = reading.get("cloud") or {}
        if intensity == 0 and cloud.get("overcast"):
            return GameWeather("live", "bad", 0.0, 0.0,
                               f"live overcast: cloud cover={cloud.get('cover')}% (MET Norway), radar dry")
        return GameWeather("live", reading["game"], intensity, 0.0,
                           f"radar: frame={reading.get('frame_time')} dBZ={reading.get('dbz')}")
    if reading.get("kind") == "fog":                          # 0.74.5: real fog - the overcast sky, dry
        return GameWeather("live", "bad", 0.0, 0.0, f"live: {reading.get('en')} (overcast, dry)")
    if reading.get("game") != "bad":
        return GameWeather("live", "nice", None, 0.0, f"live: {reading.get('en')}")
    if reading.get("kind") == "snow":
        return GameWeather("live", "bad", None, 0.0, f"live: {reading.get('en')}")
    mm = reading.get("mm") if isinstance(reading.get("mm"), (int, float)) else 0.0
    rain = 0.3 if mm < 0.5 else 0.5 if mm < 2.5 else 0.75 if mm < 7.5 else 0.95
    return GameWeather("live", "bad", rain, 1.0 if reading.get("kind") == "storm" else 0.0,
                       f"live: {reading.get('en')} {mm} mm")


class LiveProvider:
    """Interface of a real-weather source for LIVE: ``current(place, latlon) -> dict | None`` in the shape of
    live_weather.reading(), and ``forecast(...)`` for the CB (may return []). No paid / keyed service is wired here."""
    name = "none"

    def current(self, place: str, latlon) -> dict | None:  # pragma: no cover - interface
        return None

    def forecast(self, place: str, latlon, hours: float = 6.0) -> list[dict]:  # pragma: no cover - interface
        return []


class OpenMeteoProvider(LiveProvider):
    """The free source already used for the map panel (live_weather.LiveWeather keeps the last reading). The name stays
    for the old settings / logs; 0.74.25.26: the data is MET Norway's (met_norway.py)."""
    name = "met-norway"

    def __init__(self, live):
        self.live = live

    def current(self, place, latlon=None):
        r = self.live.last
        return r if r and (place is None or r.get("place") == place) else None


# -- protocol ----------------------------------------------------------------------------------------------------------
def _finite01(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0.0 <= v <= 1.0


def validate(p: dict) -> str | None:
    """The same strict check the probe makes: None = valid, else the reason. Unknown fields, wrong types, numbers out of
    range or not finite are refused as a whole (no partial apply)."""
    if not isinstance(p, dict):
        return "not_object"
    if set(p) - FIELDS:
        return "unknown_field"
    if p.get("v") != PROTO:
        return "proto"
    if not isinstance(p.get("id"), str) or not ID_RE.match(p["id"]):
        return "id"
    if p.get("src") not in ("local", "live"):
        return "src"
    if p.get("mode") not in ("nice", "bad"):
        return "mode"
    for k in ("rain", "thunder"):
        if k in p and p[k] is not None and not _finite01(p[k]):
            return k
    if "instant" in p and not isinstance(p["instant"], bool):
        return "instant"
    lease = p.get("lease_s")
    if not isinstance(lease, int) or isinstance(lease, bool) or not LEASE_MIN <= lease <= LEASE_MAX:
        return "lease_s"
    t = p.get("transition_game_min")                  # 0.74.21 / probe 0.8.69: the blend length, 1-70 game minutes
    if t is not None and (not isinstance(t, int) or isinstance(t, bool) or not 1 <= t <= 70):
        return "transition_game_min"
    return None


def weather_line(w: GameWeather, request_id: str, lease_s: int, instant: bool = False, caps=CAPS_KNOWN,
                 transition_min: int = 0) -> str:
    p = {"v": PROTO, "id": request_id, "src": w.source, "mode": w.mode, "instant": bool(instant), "lease_s": int(lease_s)}
    if transition_min and not instant and "transition" in caps:     # an older probe would refuse the field
        p["transition_game_min"] = max(1, min(70, int(transition_min)))
    if w.rain is not None and "rain" in caps:
        p["rain"] = w.rain
    if w.thunder is not None and "thunder" in caps:
        p["thunder"] = w.thunder
    why = validate(p)
    if why:
        raise ValueError(f"invalid weather command: {why}")
    line = "WEATHER " + json.dumps(p, separators=(",", ":"))
    if len(line.encode()) > MAX_LINE:
        raise ValueError("weather command too long")
    return line


def release_line(request_id: str, reason: str) -> str:
    return "WEATHER_RELEASE " + json.dumps({"v": PROTO, "id": request_id, "reason": reason[:24]}, separators=(",", ":"))


def parse_line(line: str) -> tuple[str, dict | None, str | None]:
    """For tests and the fake probe: 'WEATHER {...}' -> (verb, payload, refusal reason)."""
    if len(line.encode()) > MAX_LINE:
        return "", None, "too_long"
    verb, _, rest = line.strip().partition(" ")
    if verb not in ("WEATHER", "WEATHER_RELEASE"):
        return verb, None, "verb"
    try:
        p = json.loads(rest)
    except ValueError:
        return verb, None, "json"
    if verb == "WEATHER_RELEASE":
        ok = isinstance(p, dict) and not set(p) - RELEASE_FIELDS and p.get("v") == PROTO and \
            isinstance(p.get("id"), str) and ID_RE.match(p["id"]) and isinstance(p.get("reason", ""), str)
        return verb, p if ok else None, None if ok else "release"
    why = validate(p)
    return verb, (p if why is None else None), why


# -- the controller ----------------------------------------------------------------------------------------------------
@dataclass
class ControlConfig:
    apply: bool = False                 # write the game's weather at all (the master switch)
    apply_live: bool = True             # LIVE writes too (0.79.2, the maintainer: default ON - it was log-only)
    rain: bool = True                   # write the rain intensity
    thunder: bool = True                # write the thunderstorm probability
    instant: bool = False               # switch at once instead of the game's own transition
    transition_min: int = 45            # 0.74.21: the game's own nice <-> bad blend, this many game minutes (0 = its own)
    lease_s: int = 120                  # real seconds the probe keeps the weather without hearing from the app
    min_interval_s: float = 20.0        # real seconds between two different commands
    rain_step: float = 0.1              # a smaller rain change is not sent
    ramp: float = 0.05                  # 0.64.6: the rain moves about this much per command (0 = jump at once)
    ramp_jitter: float = 0.5            # 0.65.2: each step is ramp x (1 +/- this), drawn at random - real rain is uneven
    confirm_s: float = 180.0            # real seconds to see the readback before "not confirmed"
    # 0.69: a dry sky change (nice <-> overcast) must be wanted this long before it is sent - every switch makes the
    # game pick a new random sky, and a reading at the edge flipped it every ~40 s (X - Y - Z). Rain starting is not
    # held back.
    mode_hold_s: float = 180.0
    # 0.73.42 (the maintainer: 2-3 sudden light jumps at night): the edge of a radar shower flipped the sky nice -> rain ->
    # nice -> rain within 11 min, and every flip swaps the game's whole light profile. A sky now stays at least this
    # long before it changes again - rain starting too (it waits under the sky it has).
    sky_min_s: float = 600.0
    # 0.73.43 (the maintainer: one more light jump, 36 s after a load): after the game (re)connects, the first reading is for a
    # place the radar has not caught up with yet - nice, then the real rain. The first sky after a load waits until
    # what is wanted has stayed the same this long (the game's own sky shows meanwhile, under the loading screen).
    settle_s: float = 40.0
    old_probe_after: int = 5            # state messages without weather_api -> "needs the probe update"

    def clean(self) -> "ControlConfig":
        self.lease_s = int(max(LEASE_MIN, min(LEASE_MAX, int(self.lease_s))))
        self.transition_min = int(max(0, min(70, int(self.transition_min or 0))))
        self.min_interval_s = max(5.0, min(600.0, float(self.min_interval_s)))
        self.rain_step = max(0.02, min(0.5, float(self.rain_step)))
        self.ramp = max(0.0, min(1.0, float(self.ramp)))
        self.ramp_jitter = max(0.0, min(0.9, float(self.ramp_jitter)))
        self.sky_min_s = max(0.0, min(3600.0, float(self.sky_min_s)))
        self.settle_s = max(0.0, min(300.0, float(self.settle_s)))
        self.confirm_s = max(30.0, min(1800.0, float(self.confirm_s)))
        return self


@dataclass
class Probe:
    """What the app knows about the probe's weather side (from its state messages)."""
    connected: bool = False
    mp: str | None = "unknown"          # None = single player
    seen: int = 0                       # state messages since the connection
    api: dict | None = None             # the probe's weather_api block (None = not reported)

    @property
    def caps(self) -> tuple:
        return tuple(c for c in (self.api or {}).get("caps") or () if c in CAPS_KNOWN)


class WeatherController:
    def __init__(self, config: ControlConfig | None = None, clock=time.monotonic):
        self.config = (config or ControlConfig()).clean()
        self.clock = clock
        self.source = "off"
        self.desired: GameWeather | None = None
        self.sent: dict | None = None        # {"id", "w", "at", "kind": "set" / "release"}
        self.ack: dict | None = None         # the probe's answer to sent["id"]
        self.observed: dict | None = None    # {"mode", "rain"} read back
        self.status = "off"                  # off / idle / old_probe / no_probe / multiplayer / sent / refused /
        self.reason = ""                     #   applied / confirmed / not_confirmed / released
        self.holding = False                 # we hold the lease (a WEATHER was acknowledged and not released)
        self.log: list[str] = []
        self._n = 0
        self._last_send = -1e9
        self._last_gt: float | None = None
        self._jump = False

    # ids: short, unique per app run
    def _id(self) -> str:
        self._n += 1
        return f"w{int(time.time()) % 100000}-{self._n}"

    def _say(self, text: str):
        self.log.append(text)
        self.log = self.log[-50:]

    def set_source(self, src: str) -> list[str]:
        """Change who drives the weather. The old source's lease is released first: LIVE and LOCAL never overlap."""
        src = src if src in SOURCES else "off"
        if src == self.source:
            return []
        out = self._release(f"source_{src}") if self.holding or (self.sent and self.sent.get("kind") == "set") else []
        self.source, self.desired = src, None
        self.status = "off" if src == "off" else "idle"
        return out

    def _release(self, reason: str) -> list[str]:
        rid = self._id()
        self.sent = {"id": rid, "w": None, "at": self.clock(), "kind": "release"}
        self.ack, self.holding = None, False
        self._say(f"release ({reason})")
        return [release_line(rid, reason)]

    def note_game_time(self, gt: float | None):
        """A big jump of the game clock (sleep, SKIP) re-evaluates at once, past the rate limit."""
        if isinstance(gt, (int, float)):
            if self._last_gt is not None and abs(gt - self._last_gt) >= 60:
                self._jump = True
            self._last_gt = gt

    def _changed(self, w: GameWeather) -> bool:
        last = (self.sent or {}).get("w") if (self.sent or {}).get("kind") == "set" else None
        if last is None:
            return True
        if w.mode != last.mode or (w.thunder or 0) != (last.thunder or 0) or (w.rain is None) != (last.rain is None):
            return True
        if getattr(self, "_ramping", False):     # 0.64.6: a step of the ramp is always worth sending
            return w.rain is not None and abs(w.rain - last.rain) > 1e-6
        return w.rain is not None and abs(w.rain - last.rain) >= self.config.rain_step - 1e-9

    def _ramp(self, w: GameWeather) -> GameWeather:
        """0.64.6 (the player: weather changes far too suddenly): the rain grows and fades by cfg.ramp per command
        (every min_interval_s); a clearing sky first lets the rain fade under the bad sky, then turns nice. A clock
        jump (sleep) or "switch at once" goes straight to the target."""
        self._ramping = False
        last = (self.sent or {}).get("w") if (self.sent or {}).get("kind") == "set" else None
        k = self.config.ramp
        if k > 0 and self.config.ramp_jitter:
            import random
            k *= random.uniform(1 - self.config.ramp_jitter, 1 + self.config.ramp_jitter)
        if k <= 0 or self.config.instant or self._jump or last is None or last.rain is None:
            return w
        if w.mode == "nice" and last.mode == "bad" and last.rain > 0.02:
            new = max(0.0, last.rain - k)                       # fade out first, the sky turns after
            self._ramping = True
            return GameWeather(w.source, "bad", round(new, 3), last.thunder, w.why + " (fading)")
        if w.mode == last.mode == "bad" and w.rain is not None and abs(w.rain - last.rain) > k:
            new = last.rain + (k if w.rain > last.rain else -k)
            self._ramping = True
            return GameWeather(w.source, w.mode, round(new, 3), w.thunder, w.why + " (ramp)")
        return w

    def _hold_mode(self, desired: GameWeather, now: float) -> GameWeather:
        """Keep the sent sky until a different dry sky has been wanted for mode_hold_s (rain starting goes at once)."""
        last = (self.sent or {}).get("w") if (self.sent or {}).get("kind") == "set" else None
        seen = getattr(self, "_sky_seen", None)                 # 0.73.42: (sky, since when) of what was sent
        if last is not None and (seen is None or seen[0] != last.mode):
            self._sky_seen = seen = (last.mode, (self.sent or {}).get("at", now))   # since it was sent
        if last is None or desired.mode == last.mode or self._jump or self.config.instant:
            self._want = None
            return desired
        if seen is not None and now - seen[1] < self.config.sky_min_s and not (last.rain or 0) > 0.02:
            # 0.73.42: too soon after the last sky change - this sky stays (dry), the rain waits for its turn
            return GameWeather(last.source, last.mode, 0.0 if last.mode == "bad" else last.rain, last.thunder,
                               last.why.split(" (holding")[0] + f" (holding: the sky changed {int(now - seen[1])} s ago)")
        if desired.mode == "bad" and (desired.rain or 0) > 0 or (last.rain or 0) > 0.02:
            self._want = None
            return desired                                  # rain starts now / a shower fades out (the ramp)
        want = getattr(self, "_want", None)
        if want is None or want[0] != desired.mode:
            self._want = want = (desired.mode, now)
        if now - want[1] >= self.config.mode_hold_s:
            self._want = None
            return desired
        return GameWeather(last.source, last.mode, last.rain, last.thunder,
                           last.why.split(" (holding")[0] + f" (holding: {desired.mode} wanted for {int(now - want[1])} s)")

    def tick(self, desired: GameWeather | None, probe: Probe) -> list[str]:
        """Once a second. Returns the lines to send (the caller sends them with probe_dashboard.send_command)."""
        cfg, now = self.config, self.clock()
        if self.source == "off":
            return []
        if not cfg.apply or (self.source == "live" and not cfg.apply_live):
            self.status, self.reason = "idle", "apply_off"
            return self._release("apply_off") if self.holding else []
        if not probe.connected:
            self.status, self.holding, self.sent, self.ack = "no_probe", False, None, None
            self._last_send = -1e9           # back on the line: send at once
            # 0.73.43: the clock of the last session is not a sleep in this one (it bypassed the sky minimum)
            self._last_gt, self._jump, self._settle = None, False, ("", None)
            return []                        # the probe restores on disconnect / lease end on its own
        if probe.api is None:
            if probe.seen >= cfg.old_probe_after:
                if self.status != "old_probe":
                    self._say("the probe has no weather support: it needs the probe update")
                self.status, self.reason = "old_probe", "needs_probe_update"
            return []                        # no retry until the probe reconnects (seen resets)
        if probe.mp is not None:
            self.status, self.reason = "multiplayer", str(probe.mp)
            return []
        if not probe.api.get("ready", False):
            self.status, self.reason = "idle", "spf_not_ready"
            return []
        if self.status == "refused" and self.reason in ("owner_busy", "proto", "unknown_field") and not self._jump:
            if now - self._last_send < 60:
                return []                    # a hard refusal: wait a minute, do not hammer the probe
        if desired is None:
            # 0.65.3: a radar / model reading missing for a moment is not "no weather": keep the last one for up to
            # 10 min (the release let the game's own sky through for a few seconds, then ours came back - a flash
            # of another weather about once a minute)
            last = (self.sent or {}).get("w") if (self.sent or {}).get("kind") == "set" else None
            if self.holding and last is not None and now - getattr(self, "_data_at", -1e9) < 600:
                desired = last
            else:
                self.desired = None
                if self.holding:
                    return self._release("no_data")
                return []
        else:
            self._data_at = now
        if self.source == "local" and desired.source != "local" or self.source == "live" and desired.source != "live":
            return []                        # only the active source may drive
        caps = probe.caps
        # Dry overcast relies on BOTH zero setters. Never silently omit either one.
        if desired.mode == "bad" and desired.rain == 0 and (
                not cfg.rain or "rain" not in caps or not cfg.thunder or "thunder" not in caps):
            self.desired = None
            self.status, self.reason = "idle", "dry_sky_requires_rain_thunder"
            return self._release("dry_sky_unsupported") if self.holding else []
        settle = getattr(self, "_settle", None)
        if settle is not None and not cfg.instant and cfg.settle_s > 0:
            if settle[0] != desired.mode or settle[1] is None:
                self._settle = settle = (desired.mode, now)
            if now - settle[1] < cfg.settle_s:
                self.status, self.reason = "idle", "settling"
                return []
            self._settle = None              # settled: from here on the sky minimum keeps it steady
        desired = self._hold_mode(desired, now)
        w = GameWeather(desired.source, desired.mode,
                        desired.rain if cfg.rain and "rain" in caps else None,
                        desired.thunder if cfg.thunder and "thunder" in caps else None, desired.why)
        self.desired = w
        w = self._ramp(w)
        renew = self.holding and now - (self.sent or {}).get("at", -1e9) >= cfg.lease_s / 3
        changed = self._changed(w)
        if not (changed or renew or (self.status == "refused" and now - self._last_send >= 60)):
            self._check_readback(now)
            return []
        if not self._jump and not renew and now - self._last_send < cfg.min_interval_s:
            return []
        self._jump = False
        rid = self._id()
        line = weather_line(w, rid, cfg.lease_s, cfg.instant, caps, cfg.transition_min)
        self.sent, self.ack, self._last_send = {"id": rid, "w": w, "at": now, "kind": "set"}, None, now
        if changed or self.status not in ("applied", "confirmed"):
            self.status, self.reason = "sent", ""            # a renewal of the same weather keeps "confirmed"
        self._say(f"sent {rid}: {w.mode} rain={w.rain} thunder={w.thunder} ({w.why})")
        return [line]

    def on_result(self, data: dict):
        """The probe's weather_result. Only the answer to our last request counts."""
        if not isinstance(data, dict) or not self.sent or data.get("id") != self.sent["id"]:
            return
        self.ack = dict(data)
        if self.sent["kind"] == "release":
            self.status, self.holding = ("released" if self.source == "off" else "idle"), False
            self._say(f"released ({data.get('reason') or 'ok'})")
            return
        if data.get("ok"):
            self.holding = True
            if self.status != "confirmed":
                self.status, self.reason = "applied", "waiting_readback"
            self._say(f"probe applied {data.get('id')} (not confirmed until the readback)")
        else:
            self.holding = False
            self.status, self.reason = "refused", str(data.get("reason") or "refused")
            self._say(f"probe refused {data.get('id')}: {self.reason}")

    def on_observed(self, mode_bad, rain):
        """world.weather_bad / world.rain from the probe's telemetry (the readback)."""
        if isinstance(mode_bad, (int, float)):
            self.observed = {"mode": "bad" if mode_bad else "nice",
                             "rain": rain if isinstance(rain, (int, float)) else None}
        self._check_readback(self.clock())

    def _check_readback(self, now: float):
        if self.status not in ("applied", "confirmed", "not_confirmed") or not self.sent or self.sent["kind"] != "set":
            return
        w, o = self.sent["w"], self.observed or {}
        ok = o.get("mode") == w.mode and (w.rain is None or w.mode == "nice" or
                                          (isinstance(o.get("rain"), (int, float)) and abs(o["rain"] - w.rain) <= 0.1))
        if ok:
            if self.status != "confirmed":
                self._say(f"confirmed by the readback: {o.get('mode')} rain={o.get('rain')}")
            self.status, self.reason = "confirmed", ""
        elif self.status == "confirmed":
            self.status, self.reason = "applied", "readback_changed"
        elif now - self.sent["at"] > self.config.confirm_s and self.status != "not_confirmed":
            self.status, self.reason = "not_confirmed", f"readback {o.get('mode')} rain={o.get('rain')}"
            self._say(f"not confirmed after {self.config.confirm_s:.0f} s: {self.reason}")

    def state(self) -> dict:
        d = self.desired
        return {"source": self.source, "status": self.status, "reason": self.reason, "holding": self.holding,
                "desired": None if d is None else {"mode": d.mode, "rain": d.rain, "thunder": d.thunder, "why": d.why},
                "sent": None if not self.sent else {"id": self.sent["id"], "kind": self.sent["kind"]},
                "ack": self.ack, "observed": self.observed}


# -- weather the CB announced (LOCAL only) -----------------------------------------------------------------------------
@dataclass
class Planned:
    id: str
    kind: str              # rain / storm / snow
    zone: str
    start: float           # game minutes (absolute, like game.time)
    end: float
    rain: float | None     # the game intensity it will have
    heavy: bool = False
    basis: str = "cb"      # cb (a new event the CB made) / model (an event of the climate model the CB announced)
    status: str = "planned"  # planned / active / done / missed / cancelled

    def at(self, gt: float) -> bool:
        return self.start <= gt < self.end


@dataclass
class ScheduleConfig:
    min_lead_min: float = 20.0          # game minutes: an announcement is about weather at least this far ahead
    max_lead_min: float = 360.0
    min_dur_min: float = 30.0
    max_dur_min: float = 24 * 60.0
    max_planned: int = 3


@dataclass
class WeatherSchedule:
    """Events announced on the CB. An event is RESERVED before the line is said; a refused reservation = no line.

    * The event belongs to a climate zone: it shows in the game while the truck is in that zone during its window.
      A changed route that leaves the zone: the event happens there, not in the game ("missed", logged).
    * Sleep / a big clock jump: what ended while sleeping is "done", never replayed; what is still running applies for
      the rest of its window.
    * Source changed to LIVE or OFF: every planned event is cancelled (LIVE never takes CB events).
    """
    config: ScheduleConfig = field(default_factory=ScheduleConfig)
    events: list = field(default_factory=list)
    n: int = 0

    def reserve(self, source: str, kind: str, zone: str | None, start: float, minutes: float, now: float,
                rain: float | None = None, heavy: bool = False, basis: str = "cb") -> tuple[Planned | None, str]:
        c = self.config
        if source != "local":
            return None, "not_local"
        if not zone:
            return None, "no_zone"
        if kind not in ("rain", "storm", "snow"):
            return None, "kind"
        if not (isinstance(start, (int, float)) and isinstance(now, (int, float)) and math.isfinite(start)):
            return None, "time"
        lead = start - now
        if not c.min_lead_min <= lead <= c.max_lead_min:
            return None, "lead"
        if not c.min_dur_min <= minutes <= c.max_dur_min:
            return None, "duration"
        if rain is not None and not _finite01(rain):
            return None, "rain"
        live = [e for e in self.events if e.status in ("planned", "active")]
        if len(live) >= c.max_planned:
            return None, "full"
        end = start + minutes
        for e in live:
            if e.zone == zone and e.start < end and start < e.end:
                if basis == "model" and e.basis == "model" and e.kind == kind and abs(e.start - start) < 1:
                    return e, "already"
                return None, "overlap"
        self.n += 1
        ev = Planned(f"cb{self.n}", kind, zone, float(start), float(end), rain, heavy, basis)
        self.events.append(ev)
        return ev, "ok"

    def update(self, gt: float, zone: str | None, source: str) -> Planned | None:
        """Advance the events to the game time; returns the one that drives the weather now (or None)."""
        if source != "local":
            for e in self.events:
                if e.status in ("planned", "active"):
                    e.status = "cancelled"
        now_ev = None
        for e in self.events:
            if e.status in ("done", "missed", "cancelled"):
                continue
            if gt >= e.end:
                e.status = "done" if e.status == "active" else "missed"
            elif e.at(gt):
                if zone == e.zone:
                    e.status, now_ev = "active", e
                elif e.status == "active":
                    e.status = "missed"          # the truck left the zone
        self.events = [e for e in self.events if e.status in ("planned", "active") or gt - e.end < 24 * 60][-20:]
        return now_ev


def local_target(model_at: dict, planned: Planned | None) -> GameWeather:
    """LOCAL = the climate model, unless an announced event is running where the truck is."""
    if planned is None:
        return from_model(model_at)
    if planned.kind == "snow":
        return GameWeather("local", "bad", None, 0.0, f"cb: snow ({planned.id})")
    rain = planned.rain if planned.rain is not None else RAIN_LEVEL.get((planned.kind, planned.heavy), 0.5)
    return GameWeather("local", "bad", rain, 1.0 if planned.kind == "storm" else 0.0, f"cb: {planned.kind} ({planned.id})")


# -- what the CB may say -----------------------------------------------------------------------------------------------
CB_LOCAL = {
    "rain": ["Heads up, there's rain moving in, maybe {m} minutes out. Should hang around a while.",
             "Rain coming up the road, about {m} minutes ahead of you. Wipers on standby."],
    "storm": ["Thunderstorm building up ahead, figure {m} minutes. Keep it slow out there.",
              "Got lightning behind me, it's heading your way, {m} minutes maybe."],
    "snow": ["Snow coming down up ahead, give it {m} minutes. Watch your speed.",
             "It's starting to snow up the road, {m} minutes out."],
}
CB_LIVE = {
    "observed": "Raining where I am right now, {what}.",
    "forecast": "Forecast says {what} later on - that's a forecast, not a promise.",
}


def cb_local_line(ev: Planned, now: float, pick: int = 0) -> str:
    """The line is made only from a reserved event, so what is said is what is planned."""
    lines = CB_LOCAL[ev.kind]
    return lines[pick % len(lines)].format(m=max(5, int(round((ev.start - now) / 5) * 5)))


def cb_live_line(basis: str, what: str) -> str:
    """LIVE: an observation or a forecast, said as such. It never changes the weather."""
    return CB_LIVE["observed" if basis == "observed" else "forecast"].format(what=what)


# -- 0.67: the storm look ( storm_levels.csv, probe 0.7.1 WEATHERFX) ---------------------------------------
# by the rain intensity the app writes (radar dBZ <25 / 25-35 / 35-45 / 45-50 / >50 -> 0.2 / 0.45 / 0.7 / 0.9 / 1):
# rain_max_wetness (absolute), fog density x k (capped: 0.02 day, 0.012 night - no black fog), fog offset, sun opacity,
# sun shadows, colour saturation, rain ambient (multipliers of the game's own value), lightning (absolute, only with a
# real Severe Thunderstorm Warning). Experimental starting values, to be calibrated in game.
STORM_LEVELS = (("light", 0.3), ("moderate", 0.55), ("heavy", 0.8), ("storm", 0.95), ("extreme", 9.0))
STORM_FX = {   # level: (wet, fog k day, fog k night, fogoff, sun, shadow, sat day, sat night, amb, light day, light night)
    "light": (0.35, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.1, 0.05),
    "moderate": (0.6, 1.15, 1.1, 0.95, 0.9, 0.85, 0.97, 0.99, 0.98, 0.2, 0.1),
    "heavy": (0.85, 1.5, 1.35, 0.85, 0.7, 0.6, 0.93, 0.97, 0.95, 0.4, 0.2),
    "storm": (1.0, 2.0, 1.65, 0.7, 0.5, 0.35, 0.88, 0.95, 0.9, 0.65, 0.35),
    "extreme": (1.0, 3.5, 2.6, 0.5, 0.3, 0.15, 0.8, 0.92, 0.8, 0.85, 0.5),   # 0.73.2: denser (the player: "can be worse")
}


def storm_level(rain) -> str | None:
    if not isinstance(rain, (int, float)) or rain <= 0:
        return None
    return next(name for name, top in STORM_LEVELS if rain < top)


def look_fx(rain, night: bool, thunder: bool = False, fog: str = "", bad: bool = False, strength: float = 1.0,
            fog_on: bool = True) -> str:
    """0.73.15: the whole look of the game's weather now. Lightning only in a thunderstorm (the game's bad-weather
    variations flash by themselves:  found lightning in 325 of 340 vanilla slots) - so every other bad weather
    writes light=0. fog: '' / mist / light / dense -> an absolute fog density, in nice weather too (morning fog)."""
    line = storm_fx(rain, night, thunder, strength) if rain else "WEATHERFX off"
    parts = [] if line == "WEATHERFX off" else line[len("WEATHERFX "):].split()
    if not thunder and (rain or bad):
        parts = [p for p in parts if not p.startswith("light=")] + ["light=0"]
    if fog_on and fog in FOG_DENSITY:
        dens = FOG_DENSITY[fog] * (0.8 if night else 1.0)
        parts = [p for p in parts if not p.startswith("fog=")] + [f"fogd={dens:.4g}"]
    return "WEATHERFX " + " ".join(parts) if parts else "WEATHERFX off"


def storm_fx(rain, night: bool, thunder_warning: bool = False, strength: float = 1.0) -> str:
    """The WEATHERFX line for this rain; "WEATHERFX off" without rain. strength scales the multipliers' distance
    from the game's own look (0 = nothing, 1 = the table, 2 = twice as far)."""
    level = storm_level(rain)
    if level is None or strength <= 0:
        return "WEATHERFX off"
    wet, fk_d, fk_n, fogoff, sun, shadow, sat_d, sat_n, amb, li_d, li_n = STORM_FX[level]
    s = max(0.0, min(3.0, float(strength)))
    m = lambda x: max(0.0, 1 + (x - 1) * s)                                         # noqa: E731
    if night:     # the night keeps its light: sun / shadow / ambient untouched
        sun, shadow, amb = 1.0, 1.0, 1.0
    cap = (0.012 if night else 0.02) * max(1.0, s)        # 0.67.1: above 100 % the fog limit rises too (downpours)
    if level == "extreme":                                 # 0.73.2: the worst downpour may close in further
        cap = (0.02 if night else 0.035) * max(1.0, s)
    parts = [f"wet={wet:g}", f"fog={min(8.0, m(fk_n if night else fk_d)):.3g}:{min(0.08, cap):.3g}",
             f"fogoff={m(fogoff):.3g}", f"sun={m(sun):.3g}", f"shadow={m(shadow):.3g}",
             f"sat={m(sat_n if night else sat_d):.3g}", f"amb={m(amb):.3g}"]
    if thunder_warning:
        parts.append(f"light={(li_n if night else li_d):g}")
    return "WEATHERFX " + " ".join(parts)
