"""The driver talks to himself about what is really around him (needs core 0.4.9+ for the world data).

* empty_night  : at night, driving, (almost) nobody around for a couple of minutes;
* heavy_traffic: crawling on a fast road with lots of slow vehicles around (a jam);
* cold / hot   : the outside temperature, once in a while;
* weather_<part>_<feel>: time of day x temperature ("What a lovely morning", "Chilly night"), at most
  once per part of the day, with a chance; <part> morning/day/evening/night, <feel> cold/cool/nice/warm/hot;
* rain         : when it starts raining.
* hard_brake   : 0.39, the truck lost > HARD_DECEL m/s of speed in about a second, from a real speed;
* idiot        : 0.39, the same hard stop with traffic close around, often (somebody cut in; SPF has no AI
                 positions, so this is a guess and comes with a chance);
* sunset       : 0.39, evening, clear, rolling: at most once a day, with a chance.
Each reaction has its own cooldown in game minutes, so it stays a surprise. Sounds: react_<kind>.
"""
from __future__ import annotations

import random

COOLDOWN = {"empty_night": 360, "heavy_traffic": 180, "cold": 720, "hot": 720, "rain": 240,
            "hard_brake": 20, "idiot": 30, "sunset": 1440}
HARD_DECEL = 4.5            # m/s lost within about one second (a panic stop, not normal braking)
HARD_FROM = 10.0            # only from 36 km/h up
IDIOT_CARS = 3              # this many vehicles around makes "somebody cut me off" likely
IDIOT_CHANCE = 0.6
SUNSET = (1080, 1230)       # 18:00 - 20:30 game time
SUNSET_CHANCE = 0.5
PARTS = [(5, 10, "morning"), (10, 17, "day"), (17, 21, "evening")]           # else night
FEELS = [(-99, 8, "cold"), (8, 15, "cool"), (15, 24, "nice"), (24, 30, "warm"), (30, 99, "hot")]   # degrees C
WEATHER_CHANCE = 0.6                                                          # per part of the day


class Reactions:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.last: dict[str, float] = {}
        self.since: dict[str, float] = {}       # condition -> real time it started holding
        self.was_raining: bool | None = None
        self.weather_done: set[str] = set()    # "<game day>:<part>" already decided
        self.prev_speed: tuple[float, float] | None = None    # (real time, speed m/s) of the last tick
        self.pending_brake: tuple | None = None  # 0.73.90: (real time, AI hard brakes then) of our hard stop
        self.sunset_done: set[int] = set()       # game days already decided
        self.brakes = True                       # Settings: hard-brake / cut-off reactions
        self.sunsets = True                      # Settings: sunset reactions

    def _hold(self, key: str, cond: bool, now: float, seconds: float) -> bool:
        if not cond:
            self.since.pop(key, None)
            return False
        start = self.since.setdefault(key, now)
        return now - start >= seconds

    def _ready(self, kind: str, game_time: float) -> bool:
        return game_time - self.last.get(kind, -1e9) >= COOLDOWN[kind]

    def tick(self, now: float, d: dict) -> str | None:
        """``now``: real seconds; ``d``: telemetry. Returns a reaction kind, or None."""
        gt = d.get("game.time")
        if not isinstance(gt, (int, float)) or gt <= 0 or d.get("game.paused"):
            return None
        hour = int(gt) % 1440 // 60
        speed = abs(d.get("truck.speed") or 0)
        limit = d.get("truck.navigation.speed.limit") or 0
        cars, slow = d.get("world.vehicles"), d.get("world.vehicles_slow")
        temp, rain = d.get("world.temperature"), d.get("world.rain")
        bad = d.get("world.weather_bad")
        found = None
        prev, self.prev_speed = self.prev_speed, (now, speed)
        braked = d.get("world.hard_brakes")         # the probe: AI vehicles at about our speed that braked hard (a count)
        pend = self.pending_brake
        if pend is not None:
            # 0.73.90 (the maintainer, twice: "I braked hard myself, alone - and he still reacted"): SPF has no AI positions;
            # "vehicles at our speed" counted the whole loaded area. The one real sign of somebody right there: a
            # traffic vehicle braking hard with us (the one behind). Within 3 s: react; else it was our own stop.
            if isinstance(braked, (int, float)) and braked > pend[1]:
                self.pending_brake = None
                idiot = braked - pend[1] >= 1 and self.rng.random() < IDIOT_CHANCE
                kind = "idiot" if idiot and self._ready("idiot", gt) else "hard_brake"
                if self._ready(kind, gt):
                    self.last[kind] = gt
                    return kind
            elif now - pend[0] > 3.0:
                self.pending_brake = None            # nobody braked with us: our own stop - nothing said
        if self.brakes and prev is not None and 0 < now - prev[0] <= 1.6 and prev[1] >= HARD_FROM \
                and prev[1] - speed >= HARD_DECEL * (now - prev[0]):
            if isinstance(braked, (int, float)):
                if self.pending_brake is None:
                    self.pending_brake = (now, braked)
            else:                                   # an older probe: the old guess
                idiot = isinstance(cars, (int, float)) and cars >= IDIOT_CARS and self.rng.random() < IDIOT_CHANCE
                kind = "idiot" if idiot and self._ready("idiot", gt) else "hard_brake"
                if self._ready(kind, gt):
                    self.last[kind] = gt
                    return kind
        if isinstance(cars, (int, float)):
            night = hour >= 22 or hour < 5
            if self._hold("empty_night", night and speed > 15 and cars <= 2, now, 120):
                found = found or "empty_night"
            jam = speed < 8 and limit >= 20 and cars >= 15 and isinstance(slow, (int, float)) and slow >= 8
            if self._hold("heavy_traffic", jam, now, 60):
                found = found or "heavy_traffic"
        if isinstance(temp, (int, float)) and speed > 1:
            if self._hold("cold", temp <= 0, now, 30):
                found = found or "cold"
            if self._hold("hot", temp >= 33, now, 30):
                found = found or "hot"
        raining = (isinstance(rain, (int, float)) and rain >= 0.2) or (bad == 1 and isinstance(rain, (int, float)) and rain > 0)
        if self.was_raining is False and raining:
            self.since["rain_start"] = now
        self.was_raining = raining
        if raining and "rain_start" in self.since and now - self.since["rain_start"] >= 10:
            self.since.pop("rain_start", None)
            found = found or "rain"
        minute = int(gt) % 1440
        if (not found and self.sunsets and speed > 5 and not raining and bad != 1
                and SUNSET[0] <= minute < SUNSET[1] and int(gt) // 1440 not in self.sunset_done
                and self._hold("sunset", True, now, 60)):
            self.sunset_done.add(int(gt) // 1440)
            if self.rng.random() < SUNSET_CHANCE and self._ready("sunset", gt):
                self.last["sunset"] = gt
                return "sunset"
        # 0.74.20 (the maintainer: "sun overhead, and I'm not complaining" in a dense fog): the time-of-day remark talks about
        # the sky - only under a fair one (not overcast / bad game weather, not our fog)
        fair = bad != 1 and not d.get("wx.fog")
        if not found and isinstance(temp, (int, float)) and speed > 5 and not raining and fair:
            part = next((name for lo, hi, name in PARTS if lo <= hour < hi), "night")
            day = int(gt) // 1440 - (1 if hour < 5 else 0)       # a night runs past midnight: still one night
            key = f"{day}:{part}"
            if key not in self.weather_done and self._hold("weather", True, now, 90):
                self.weather_done.add(key)
                if self.rng.random() < WEATHER_CHANCE:
                    feel = next(name for lo, hi, name in FEELS if lo <= temp < hi)
                    return f"weather_{part}_{feel}"
        if found and self._ready(found, gt):
            self.last[found] = gt
            return found
        return None
