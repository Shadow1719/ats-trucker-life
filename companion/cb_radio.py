"""CB Ambient: sporadic channel-19 chatter driven only by what the app really knows.

Mostly silence. Now and then a transmission: a road report from where another
driver came from, small talk, a joke, sometimes nobody answers, rarely an
argument. Context comes from the game and the app (time of day, moving/stopped,
speeding, tachograph almost out, the driver's needs, refuel / fine / toll /
ferry / delivery events, rain when the probe reports it). Nothing claims to
know real traffic or police positions.

``CBRadio`` is pure logic (pick when / what / who) over the CB library (cb_library.py: the Vocalis cast, the
driver's ElevenLabs lines); ``render`` puts the recordings through the radio filter. 0.74.18: the scripted
Windows-voice conversations and the old voice packs are gone - only recorded voices are heard.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

DENSITY_MINUTES = {"rare": 12.0, "normal": 5.0, "chatty": 1.5, "real": 5.0}   # mean real minutes between transmissions
# "real": how busy channel 19 is by game hour (1 = normal). Dead at 2-4 am, busy at rush hours and in the
# evening; on top of it a "mood" re-rolled every game hour, so some nights are chatty and some evenings dead.
ACTIVITY = [0.45, 0.35, 0.2, 0.2, 0.3, 0.6, 1.0, 1.4, 1.3, 1.0, 0.9, 0.9,
            1.0, 0.9, 0.9, 1.1, 1.4, 1.5, 1.4, 1.3, 1.2, 1.0, 0.8, 0.6]
EVENT_CHANCE = {"fine": 0.55, "refuel": 0.35, "toll": 0.25, "ferry": 0.4, "delivery": 0.3}
EVENT_TTL = 180.0                                              # real seconds an event stays "fresh"


@dataclass
class Turn:
    handle: str            # "" for static only
    text: str
    delay: float           # real seconds of silence before this transmission
    signal: str
    file: str | None = None  # the recording (dry voice)
    radio: bool = True         # False: the player's own driver, heard in the cab (no radio filter)
    parts: list | None = None  # several recorded clips said in one breath (opener + line + closer)


@dataclass
class Pick:
    topic: str
    turns: list[Turn] = field(default_factory=list)


def direction(prev_xz, xz) -> str | None:
    """Compass direction of travel from two world positions (SCS: +x east, +z south)."""
    if not prev_xz or not xz:
        return None
    dx, dz = xz[0] - prev_xz[0], xz[1] - prev_xz[1]
    if math.hypot(dx, dz) < 30:
        return None
    if abs(dx) >= abs(dz):
        return "eastbound" if dx > 0 else "westbound"
    return "southbound" if dz > 0 else "northbound"


OPPOSITE = {"eastbound": "westbound", "westbound": "eastbound", "northbound": "southbound", "southbound": "northbound"}


def context_tags(d: dict, tacho: dict | None, needs: dict | None, speed_tol_kmh: float = 10.0) -> set[str]:
    tags = set()
    t = d.get("game.time")
    if isinstance(t, (int, float)) and t > 0:
        h = (int(t) % 1440) // 60
        tags.add("late_night" if h < 5 else "morning" if h < 9 else "day" if h < 17 else "evening" if h < 21 else "night")
        if h < 5 or h >= 21:
            tags.add("night")
    sp, lim = d.get("truck.speed"), d.get("truck.navigation.speed.limit")
    if isinstance(sp, (int, float)):
        tags.add("moving" if abs(sp) > 1 else "stopped")
        if isinstance(lim, (int, float)) and lim > 0 and abs(sp) * 3.6 > lim * 3.6 + speed_tol_kmh:
            tags.add("speeding")
    rain = d.get("world.rain")
    if d.get("weather.rain") or d.get("truck.wipers") or (isinstance(rain, (int, float)) and rain >= 0.2):
        tags.add("rain")
    if tacho and tacho.get("known") and tacho.get("drive_left_signed", 999) < 60:
        tags.add("hos_low")
    if tacho and tacho.get("known") and tacho.get("drive_left_signed", 0) < 0:
        tags.add("hos_over")
    cars, slow, temp = d.get("world.vehicles"), d.get("world.vehicles_slow"), d.get("world.temperature")
    if isinstance(cars, (int, float)) and isinstance(sp, (int, float)):        # probe 0.4.9+: the world around
        if cars >= 15 and isinstance(slow, (int, float)) and slow >= 8 and abs(sp) < 8:
            tags.add("jam")
        elif cars <= 2 and abs(sp) > 15:
            tags.add("empty_road")
    if isinstance(temp, (int, float)):
        if temp <= 2:
            tags.add("cold")
        elif temp >= 32:
            tags.add("hot")
    for need, tag in (("hunger", "hungry"), ("fatigue", "sleepy")):
        if needs and needs.get(need, 0) >= 60:
            tags.add(tag)
    return tags


class CBRadio:
    def __init__(self, rng: random.Random | None = None):
        self.library = None                          # cb_library.Library (atomic lines, composed live)
        self.rng = rng or random.Random()
        self.next_at: float | None = None
        self.events: dict[str, float] = {}          # event -> real time it happened
        self.reacted: set[str] = set()
        self.dir: str | None = None
        self.today = None                           # 0.73.66: the in-game date (the app's calendar); None = real date
        self.hour: int | None = None                # game hour, for the "real" density
        self.mood = 1.0

    # -- inputs ----------------------------------------------------------------
    def notify(self, event: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.events[event] = now
        self.reacted.discard(event)

    def _fresh(self, now: float) -> set[str]:
        return {e for e, t in self.events.items() if now - t <= EVENT_TTL}

    # -- scheduling --------------------------------------------------------------
    def activity(self) -> float:
        if self.hour is None:
            return 1.0
        return max(0.05, ACTIVITY[self.hour % 24] * self.mood)

    def _gap(self, density: str) -> float:
        if density == "test":                        # Settings test button: talk all the time
            return self.rng.uniform(8, 15)
        mean = DENSITY_MINUTES.get(density, DENSITY_MINUTES["normal"]) * 60
        if density == "real":
            mean /= self.activity()
        return max(45.0, self.rng.expovariate(1.0 / mean))

    def set_hour(self, hour: int | None, density: str, now: float) -> None:
        """New game hour: new mood; in "real" mode a quiet channel may wake up (or the other way round)."""
        if hour is None or hour == self.hour:
            return
        first = self.hour is None
        self.hour = hour
        self.mood = min(1.8, max(0.5, self.rng.lognormvariate(0, 0.35)))
        if density == "real" and not first and self.next_at is not None:
            self.next_at = min(self.next_at, now + self._gap(density) * self.rng.uniform(0.3, 1.0))

    def tick(self, now: float, tags: set[str], density: str = "normal", active: bool = True,
             hour: int | None = None) -> Pick | None:
        """Called about once a second; returns a conversation to play, or None."""
        self.set_hour(hour, density, now)
        if not active:
            if self.next_at is not None:
                self.next_at += 1.0                  # paused / offline: the channel waits too
            return None
        if self.next_at is None:
            self.next_at = now + self._gap(density) * self.rng.uniform(0.3, 1.0)
        fresh = self._fresh(now)
        for ev in sorted(fresh - self.reacted):      # a game event may get a reaction soon after
            self.reacted.add(ev)
            if self.rng.random() < EVENT_CHANCE.get(ev, 0.2):
                self.next_at = min(self.next_at, now + self.rng.uniform(15, 60))
        if now < self.next_at:
            return None
        pick = self.pick(tags | fresh, now)
        if density == "test":
            self.next_at = now + self._gap(density)
            return pick
        if pick is None:                             # nothing fits (e.g. packs only): try again later
            self.next_at = now + self._gap(density)
            return None
        busy = self.rng.random() < 0.2              # sometimes the channel gets busy for a bit
        self.next_at = now + (self.rng.uniform(30, 90) if busy else self._gap(density))
        return pick

    # -- choosing --------------------------------------------------------------
    def report(self, kind: str, tags: set[str], fixed: bool = False) -> Pick | None:
        """The player keyed the mic to report something (core 0.5.0 keybinds)."""
        if self.library is None:
            return None
        from .cb_library import season
        lines = self.library.compose_report(kind, tags | {season(self.today)} | ({self.dir} if self.dir else set()), self.rng, fixed)
        return self._lines_pick(lines, "report") if lines else None

    def rage(self, kind: str, tags: set[str]) -> Pick | None:
        """You cut somebody off / blinded him with your high beams: he lets you know on the CB."""
        if self.library is None:
            return None
        ln = self.library.rage(kind, tags, self.rng)
        return self._lines_pick([ln], kind) if ln else None

    def remark(self, text: str, file: str | None, token: str, tags: set[str]) -> Pick | None:
        """The driver says something on the CB (his own recording) and maybe somebody answers."""
        if self.library is None:
            return None
        pick = Pick("remark")
        pick.turns.append(Turn("You", text, 0.0, "strong", file, radio=False))
        for ln in self.library.replies_to(token, tags | ({self.dir} if self.dir else set()), self.rng):
            ch = self.library.characters[ln.cid]
            pick.turns.append(Turn(ch.name, ln.text, self.rng.uniform(0.8, 2.5),
                                   self.rng.choices(["strong", "medium", "weak"], [3, 4, 2])[0],
                                   ln.file))
        return pick

    def _from_library(self, tags: set[str]) -> Pick | None:
        from .cb_library import season
        t = tags | {season(self.today)} | ({self.dir} if self.dir else set())
        # 0.47.4: the Vocalis cast holds longer talks - several drivers chime in on one topic
        lines = self.library.compose(t, self.rng, max_turns=7, max_answers=4, p_more=0.6, chime_in=True)
        if not lines:
            return None
        return self._lines_pick(lines, lines[0].event.split(".")[0] or "smalltalk")

    def _lines_pick(self, lines, topic: str) -> Pick:
        pick = Pick(topic)
        signal: dict[str, str] = {}
        from .cb_library import DRIVER
        for i, ln in enumerate(lines):
            ch = self.library.characters[ln.cid]
            delay = 0.0 if i == 0 else self.rng.uniform(0.8, 2.8)
            if ln.cid == DRIVER:
                pick.turns.append(Turn("You", ln.text, delay, "strong", ln.file, radio=False))
                continue
            signal.setdefault(ch.name, self.rng.choices(["strong", "medium", "weak"], [3, 4, 2])[0])
            o, c = self.library.fragments(ln, set(), self.rng) if ln.file else (None, None)
            parts = [x.file for x in (o, ln, c) if x is not None and x.file]
            text = " ".join(x.text for x in (o, ln, c) if x is not None and (x is ln or x.file))
            pick.turns.append(Turn(ch.name, text, delay, signal[ch.name], ln.file,
                                   parts=parts if len(parts) > 1 else None))
        return pick

    def pick(self, tags: set[str], now: float) -> Pick | None:
        if self.library is None or not len(self.library):
            return None
        return self._from_library(tags)


def render(pick: Pick, rng: random.Random, volume: float = 1.0) -> list[bytes]:
    """Audio for each transmission (silence before it included), ready for SND_MEMORY."""
    from . import radio_fx as fx
    out = []
    for turn in pick.turns:
        if turn.parts:                            # opener + line + closer: one voice track, short gaps
            voice = []
            for i, f in enumerate(turn.parts):
                voice += (fx.silence(0.12) if i else []) + fx._read(Path(f))  # noqa: SLF001
            samples = fx.silence(turn.delay) + fx.transmission_samples(voice, rng, turn.signal)
            out.append(fx.to_wav(samples, volume))
            continue
        if not turn.file:
            if not turn.handle:                   # nobody answers: static only
                out.append(fx.to_wav(fx.silence(turn.delay) + fx.transmission(None, rng, turn.signal), volume))
            continue
        wav = Path(turn.file)
        if not turn.radio:                        # the driver himself, in the cab: his clean voice
            samples = fx.silence(turn.delay) + fx.clean(wav)
        else:
            samples = fx.silence(turn.delay) + fx.transmission(wav, rng, turn.signal)
        out.append(fx.to_wav(samples, volume))
    return out
