"""Road rage on the CB: you cut somebody off, or you blind people with your high beams.

Cut off: SPF gives no positions for AI traffic, only speeds. The core counts the AI vehicles that were going at least
about your speed (behind you, closing in) and suddenly braked hard ("world.hard_brakes", counts up).
2026-11-10 (the maintainer: "am fost certat chiar daca nu am gresit cu nimic" - all 4 cut-offs of his session were false: he
drives on the keyboard, so every lane-keeping tap was "a lane change"): it counts only when
  - you really changed lanes: from your own track (truck.world.placement), one lane sideways (2.5-4 m) in 3-8 s and
    the heading back where it started - an S, not a curve (a curve turns one way and stays turned);
  - their braking came 0.5-4 s after your lane change ended;
  - you did not slow down yourself (brake pedal, cruise set lower, more than 1.5 m/s2 of deceleration) and you are
    not in a jam.
With the blinker on it is a bit less rude (half the chance).

High beams: on, at night, at road speed, with plenty of traffic around (not an empty road) for a while (1-3 min:
the core cannot tell oncoming cars yet, so it takes long and busy roads).

Random only where real life is random: the pause between two angry drivers and whether one says anything at all are
drawn per event from ranges.
"""
from __future__ import annotations

import math
import random

MIN_SPEED = 11.0        # m/s, about 40 km/h / 25 mph: no road rage in parking lots
LANE = (2.5, 4.0)       # m sideways: one lane
LANE_SECONDS = (3.0, 8.0)   # s a lane change takes
LOG_LANE = (1.5, 6.0)   # m: S-shapes logged (to check the lane band in game), counted only inside LANE
HEAD_BACK = 0.8         # deg: the heading is back where it started
HEAD_PEAK = 1.2         # deg: ... after it turned at least this much in between (an S)
BRAKE_AFTER = (0.5, 4.0)    # s after your lane change ended: their braking
SELF_BRAKE = 0.1        # brake pedal (0..1) that counts as "you braked"
SELF_DECEL = 1.5        # m/s2 of your own deceleration that counts as "you slowed down"
COOLDOWN = (360.0, 1200.0)  # s, 6-20 min between two angry drivers (both kinds together), drawn per event
DARK = {"night", "late_night"}
BEAM_TRAFFIC = 10       # vehicles around: a busy road, somebody is surely coming the other way
BEAM_ON = (60.0, 180.0)     # s with the high beams on before somebody complains, drawn per event
CHANCE_LOW = 1 / 3      # the reaction chance is drawn between a third of the setting and the setting
HISTORY = 12.0          # s of track kept

BRANDS = {"volvo": "volvo", "peterbilt": "peterbilt", "kenworth": "kenworth", "freightliner": "freightliner",
          "mack": "mack", "international": "international", "western star": "westernstar", "westernstar": "westernstar"}


def brand_tag(brand: str | None) -> str | None:
    b = (brand or "").strip().lower()
    for key, tag in BRANDS.items():
        if key in b:
            return "brand_" + tag
    return None


def reaction_chance(top: float, rng: random.Random, signaled: bool = False) -> float:
    """The chance (%) that the angry driver says anything, drawn per event between a third of ``top`` (the setting,
    scaled by the preset) and ``top``; half when you signaled the lane change."""
    top = max(0.0, min(100.0, float(top or 0)))
    p = rng.uniform(top * CHANCE_LOW, top)
    return p * 0.5 if signaled else p


def _wrap(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def lane_change(track: list[tuple]) -> dict | None:
    """A lane change that ends at the last sample of ``track`` ([(t, x, z, heading_deg or None), ...], oldest first,
    all at road speed), else None.

    The start direction is your travel between the two samples before the change (no heading convention needed);
    the sideways offset is measured from that line. The heading comes from the game when it is known (degrees, any
    convention: only differences are used), else from the track. Returns start / end time, offset (m), the largest
    heading deviation and whether the offset is one lane (counted) - S-shapes 1.5-6 m are returned for the log."""
    if len(track) < 3:
        return None
    heads = []
    for i, s in enumerate(track):
        h = s[3]
        if h is None and i > 0:
            dx, dz = s[1] - track[i - 1][1], s[2] - track[i - 1][2]
            h = math.degrees(math.atan2(dx, dz)) if math.hypot(dx, dz) >= 1.0 else None
        heads.append(h)
    end = track[-1]
    for i in range(1, len(track) - 1):
        s, prev = track[i], track[i - 1]
        dt = end[0] - s[0]
        if dt > LANE_SECONDS[1]:
            continue
        if dt < LANE_SECONDS[0]:
            break
        dx, dz = s[1] - prev[1], s[2] - prev[2]
        n = math.hypot(dx, dz)
        if n < 1.0:
            continue
        ux, uz = dx / n, dz / n
        ex, ez = end[1] - s[1], end[2] - s[2]
        if ux * ex + uz * ez <= 0:                       # not forward
            continue
        offset = abs(ux * ez - uz * ex)
        if not LOG_LANE[0] <= offset <= LOG_LANE[1]:
            continue
        hs = heads[i:]
        if any(h is None for h in hs) or heads[i - 1] is None or abs(_wrap(heads[i] - heads[i - 1])) > HEAD_BACK:
            continue                                     # the start must be straight driving, not mid-manoeuvre
        devs = [abs(_wrap(h - hs[0])) for h in hs]
        final, peak = devs[-1], max(devs)
        if final <= HEAD_BACK and peak >= HEAD_PEAK and final <= peak / 2:
            return {"start": s[0], "end": end[0], "offset": offset, "peak_deg": peak,
                    "counted": LANE[0] <= offset <= LANE[1]}
    return None


class RoadRage:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.brakes = None
        self.track: list[tuple] = []
        self.lane: dict | None = None            # the last counted lane change
        self.blink_at = -1e9
        self.slow_at = -1e9                      # the last time you slowed down yourself
        self.speed_prev: tuple | None = None
        self.cruise_prev = None
        self.fired_at = -1e9
        self.cooldown = self.rng.uniform(*COOLDOWN)
        self.beam_since = None
        self.beam_after = self.rng.uniform(*BEAM_ON)
        self.signaled = False
        self.evidence: dict = {}                 # why the last 'cutoff' / 'highbeam' fired (the app logs it)
        self.notes: list[str] = []               # what was seen and not blamed (the app logs and clears it)

    def _track(self, now: float, d: dict, speed: float) -> None:
        pos = d.get("truck.world.placement")
        if speed < MIN_SPEED or not isinstance(pos, (list, tuple)) or len(pos) != 3 or None in pos:
            self.track = []
            return
        h = d.get("truck.heading")
        h = h * 360.0 if isinstance(h, (int, float)) and math.isfinite(h) else None
        self.track = [s for s in self.track if now - s[0] <= HISTORY] + [(now, float(pos[0]), float(pos[2]), h)]
        lc = lane_change(self.track)
        if lc is None:
            return
        self.track = self.track[-1:]             # this one is done: the next needs a new start
        self.notes.append(f"lane change {'counted' if lc['counted'] else 'not one lane'}: {lc['offset']:.1f} m "
                          f"in {lc['end'] - lc['start']:.1f} s, heading out {lc['peak_deg']:.1f} deg and back")
        if lc["counted"]:
            self.lane = lc

    def _self_slowing(self, now: float, d: dict, speed: float) -> None:
        brake = d.get("truck.input.brake")
        if isinstance(brake, (int, float)) and brake > SELF_BRAKE:
            self.slow_at = now
        cruise = d.get("truck.cruise")
        if isinstance(cruise, (int, float)):
            if isinstance(self.cruise_prev, (int, float)) and cruise < self.cruise_prev - 0.3:
                self.slow_at = now
            self.cruise_prev = cruise
        if self.speed_prev is not None:
            t0, v0 = self.speed_prev
            if now - t0 >= 0.2 and (v0 - speed) / (now - t0) > SELF_DECEL:
                self.slow_at = now
        self.speed_prev = (now, speed)

    def tick(self, now: float, d: dict, tags: set[str]) -> str | None:
        """'cutoff' / 'highbeam' once when it looks like you just made somebody angry, else None.
        After 'cutoff', .signaled tells whether your blinker was on; .evidence says why."""
        speed = abs(d.get("truck.speed")) if isinstance(d.get("truck.speed"), (int, float)) else 0.0
        if d.get("truck.lights.left") or d.get("truck.lights.right"):
            self.blink_at = now
        self._self_slowing(now, d, speed)
        self._track(now, d, speed)
        kind = None
        b = d.get("world.hard_brakes")
        if isinstance(b, (int, float)):
            prev, self.brakes = self.brakes, b
            if prev is not None and b > prev:
                kind = self._cutoff(now, d, tags, speed)
        cars = d.get("world.vehicles")
        beams = (d.get("truck.lights.high") is True and speed >= MIN_SPEED and bool(tags & DARK)
                 and "empty_road" not in tags and isinstance(cars, (int, float)) and cars >= BEAM_TRAFFIC)
        if not beams:
            self.beam_since = None
        elif self.beam_since is None:
            self.beam_since = now
        elif kind is None and now - self.beam_since >= self.beam_after:
            kind = "highbeam"
            self.evidence = {"kind": "highbeam", "on_s": round(now - self.beam_since), "vehicles": int(cars),
                             "speed": round(speed, 1), "dark": sorted(tags & DARK)}
            self.beam_since, self.beam_after = now, self.rng.uniform(*BEAM_ON)   # still on: again later
        if kind is None:
            return None
        if now - self.fired_at < self.cooldown:
            self.notes.append(f"{kind}: in the pause between two angry drivers "
                              f"({now - self.fired_at:.0f} of {self.cooldown:.0f} s)")
            return None
        self.fired_at, self.cooldown = now, self.rng.uniform(*COOLDOWN)
        return kind

    def _cutoff(self, now: float, d: dict, tags: set[str], speed: float) -> str | None:
        lc = self.lane
        hb = {k: d.get(f"world.hb_{k}") for k in ("from", "to", "acc", "me")}
        seen = "a hard brake in traffic" + "".join(f", {k} {v:.1f}" for k, v in hb.items() if isinstance(v, (int, float)))
        if speed < MIN_SPEED:
            return None
        if lc is None or not BRAKE_AFTER[0] <= now - lc["end"] <= BRAKE_AFTER[1]:
            self.notes.append(f"{seen}: no lane change of yours just before - not yours" if lc is None else
                              f"{seen}: {now - lc['end']:.1f} s after your lane change - not yours")
            return None
        if "jam" in tags:
            self.notes.append(f"{seen}: in a jam - not yours")
            return None
        if self.slow_at >= lc["start"] - 1.0:
            self.notes.append(f"{seen}: you slowed down yourself - not a cut-off")
            return None
        self.signaled = self.blink_at >= lc["start"] - 3.0
        self.evidence = {"kind": "cutoff", "offset_m": round(lc["offset"], 1),
                         "lane_s": round(lc["end"] - lc["start"], 1), "heading_deg": round(lc["peak_deg"], 1),
                         "brake_after_s": round(now - lc["end"], 1), "speed": round(speed, 1),
                         "blinker": self.signaled, **{f"their_{k}": v for k, v in hb.items()}}
        self.lane = None                         # one lane change, one angry driver at most
        return "cutoff"
