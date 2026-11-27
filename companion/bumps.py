"""0.56: feeling the road - a jolt detector (rough patch / pothole hit) and the road-event table for the CB.

Detector ( part B 8, thresholds marked E there - tune on a test PC): the vertical acceleration minus
its ~0.5 s rolling baseline; a hit = |residual| > 3 m/s2, at more than 5 m/s, and - when the wheels' suspension
deflection is known - a deflection rate over 0.5 m/s within 150 ms of it. One hit per 5 s. Samples further apart
than 0.25 s (pause, loading, teleport) reset it. It needs 30-60 samples a second: it runs in the probe (draft:
tools/spf-probe/bump_detector.hpp, not compiled yet); this Python copy is the reference the probe must match.
The driver says "rough patch", never "pothole", unless the map says so (no visual confirmation).

Road events ( game table): what the CB may report and how the driver reacts. CB reports need an observed
instance (the maintainer's rule: the CB only reports what is really there) - weights alone are not evidence.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Bump:
    t: float
    strength: float          # |vertical residual|, m/s2
    kind: str                # "rough" (3-6 m/s2) or "hard" (over 6)


class BumpDetector:
    def __init__(self, threshold: float = 3.0, min_speed: float = 5.0, defl_rate: float = 0.5,
                 window: float = 0.150, debounce: float = 5.0, baseline_s: float = 0.5, max_gap: float = 0.25,
                 hard: float = 6.0):
        self.threshold, self.min_speed, self.defl_rate = threshold, min_speed, defl_rate
        self.window, self.debounce, self.baseline_s, self.max_gap, self.hard = window, debounce, baseline_s, max_gap, hard
        self.reset()

    def reset(self):
        self.t = None
        self.base = None
        self.last_hit = -1e9
        self.defl = None
        self.defl_t = -1e9          # last time a wheel moved fast enough
        self.accel_t = -1e9         # last time the cab jolted
        self.accel_s = 0.0

    def feed(self, t: float, speed_ms, accel_y, deflections=None) -> Bump | None:
        """One sample (t in seconds). ``deflections``: per-wheel suspension deflection (m) or None if unknown."""
        if not isinstance(accel_y, (int, float)) or not isinstance(t, (int, float)):
            return None
        if self.t is None or t - self.t > self.max_gap or t <= self.t:
            self.reset()
            self.t, self.base = t, float(accel_y)
            self.defl = list(deflections) if deflections else None
            return None
        dt = t - self.t
        self.t = t
        residual = accel_y - self.base
        self.base += (accel_y - self.base) * (dt / (self.baseline_s + dt))
        if deflections and self.defl and len(deflections) == len(self.defl):
            rate = max(abs(a - b) / dt for a, b in zip(deflections, self.defl))
            if rate > self.defl_rate:
                self.defl_t = t
        self.defl = list(deflections) if deflections else None
        fast = isinstance(speed_ms, (int, float)) and abs(speed_ms) > self.min_speed
        if abs(residual) > self.threshold and fast:
            self.accel_t, self.accel_s = t, max(abs(residual), self.accel_s if t - self.accel_t <= self.window else 0)
        wheels_ok = deflections is None or abs(self.accel_t - self.defl_t) <= self.window
        if t - self.accel_t <= self.window and wheels_ok and t - self.last_hit >= self.debounce and fast:
            self.last_hit = t
            s = round(self.accel_s, 2)
            self.accel_t = -1e9
            return Bump(t, s, "hard" if s > self.hard else "rough")
        return None


#  game table: stem -> (weight, where, hours, blocks traffic, driver reaction, CB lines)
# where: I interstate, U US highway, R rural two-lane, C city. Weight 0 = observation only (no generated scene).
EVENTS = {
    "minor": (8, "IURC", "all", "match", "ease_off", ("Fender bender {dir}, marker {mm}.", "{dir_cap}, wreck on your side.",
                                                     "Two cars tangled up; right lane's blocked.")),
    "injury": (3, "IURC", "all", "match", "concern", ("{dir_cap}, ambulance at a wreck.", "Rescue crew working near {mm}.",
                                                     "{dir_cap}, wreck ahead; traffic's stacking up.")),
    "rollover": (1, "IUR", "all", "lane", "slow_down", ("Big truck on its side, {dir}.", "Rollover at {mm}; one lane open.",
                                                       "{dir_cap}'s stopped for a heavy wrecker.")),
    "disabled": (20, "IUC", "all", "no", "give_room", ("Four-wheeler broke down at {mm}.",
                                                      "{dir_cap}, somebody's changing a tire.",
                                                      "Truck on the shoulder; give him room.")),
    "work": (18, "IURC", "all", "match", "merge", ("Right lane closed {dir} at {mm}.", "{dir_cap}, cones ahead; it narrows down.",
                                                   "Bridge crew's got the left lane.")),
    "debris": (10, "IURC", "all", "no", "watch_wheels", ("Gator in the right lane at {mm}.",
                                                        "{dir_cap}, boards scattered across the road.",
                                                        "{dir_cap}, somebody lost part of a load.")),
    "police": (12, "IURC", "all", "no", "give_room", ("Bear's got one stopped at {mm}.", "{dir_cap}, lights on the shoulder.",
                                                     "{dir_cap}, trooper working on your side.")),
    "rough": (30, "IURC", "all", "no", "jolt", ("Rough patch {dir} at {mm}.", "{dir_cap}, deep hole in the right wheel track.",
                                               "Bridge approach'll give you a good jolt.")),
    "mobile": (0, "IURC", "06-18", "moving", "patient", ("Striping crew rolling {dir}.", "Mower working your shoulder.",
                                                        "Slow maintenance truck just past {mm}.")),
    "deer": (0, "UR", "dawn_dusk", "no", "scan", ("Deer on the shoulder, {dir}.", "{dir_cap}, two deer crossing at {mm}.",
                                                 "Watch that treeline; there's another one.")),
    "oversize": (0, "IUR", "daylight", "slow", "hang_back", ("Wide load {dir} with escorts.",
                                                            "Pilot car says they're taking the bridge.",
                                                            "{dir_cap}, tall load just past {mm}.")),
}
# what evidence lets the CB report a stem (an observed instance, never the weight table)
EVIDENCE = {"minor": {"standing_ai", "slow_ai"}, "injury": {"standing_ai"}, "rollover": {"standing_ai"},
            "work": {"slow_ai", "standing_ai"}, "rough": {"jolt"}, "police": {"seen"}, "disabled": {"seen"},
            "debris": {"seen"}, "mobile": {"seen"}, "deer": {"seen"}, "oversize": {"seen"}}


def cb_lines(stem: str, direction: str | None = None, mm: int | None = None) -> list[str]:
    """The stem's CB lines that can be said with what we know (a line needing a mile marker / direction we do not
    have is left out, never invented)."""
    out = []
    for text in EVENTS[stem][5]:
        if "{mm}" in text and mm is None:
            continue
        if ("{dir}" in text or "{dir_cap}" in text) and not direction:
            continue
        out.append(text.format(mm=mm, dir=direction or "", dir_cap=(direction or "").capitalize()))
    return out


def may_report(stem: str, evidence: set[str]) -> bool:
    return bool(EVIDENCE.get(stem, set()) & set(evidence or ()))
