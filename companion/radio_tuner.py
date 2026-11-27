"""0.70.3: local radio - which station you hear where (the player: "in Oklahoma you listen to a local station; leaving
its coverage it gets noisy until it is gone, then the radio goes to another frequency").

The stations (data/radio_stations.json): 1,411 real transmitters in the 50 states and 10 provinces, the
transmitter site (FCC / ISED), a clear and a fringe radius from its power (FM: FCC F(50,50) 60 / 40 dBu; AM: a
gameplay groundwave estimate, smaller or none at night), the genre, and 994 verified public streams.

* The truck's real position comes from geo_calib (the game map is compressed, the calibrated point is the real place),
  so a station's coverage is in real km - you lose Oklahoma City's station about where you would in real life.
* Signal: 1 inside the clear radius, falling to 0 at the fringe; what the player hears is the stream plus static,
  thinner sound and dropouts as it falls (the player, later: through the game's sound).
* Lost (under `lost` for `dwell_s`): the radio seeks - a few seconds of static (random, real seeks differ), then the
  best station that has a stream: the same genre first (the player's taste), then any liked genre, then the strongest.
  A new station must be clearly better (hysteresis), so the radio does not hop between two at the edge.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "radio_stations.json"


@dataclass
class TunerConfig:
    enabled: bool = True
    genres: tuple = ()                 # liked genres, in order; empty = any
    lost: float = 0.08                 # under this the station is gone
    min_lock: float = 0.45             # a seek only stops on a station at least this strong
    dwell_s: float = 6.0               # real seconds under `lost` before seeking
    seek_min_s: float = 0.5            # a seek takes this long: 0.73.2 mostly quick, sometimes slow (clamped here)
    seek_max_s: float = 12.0
    am: bool = True                    # AM stations (talk, sports, farm news) may be picked
    # the game map is ~1:20, so a station's real coverage goes by ~20x faster than in real life: a 150 km station
    # would last one song. Coverage x scale (1 = true to the map, 20 = true to real minutes; 5 = ~20-25 min)
    scale: float = 5.0
    seek_key: str = "r"                # the player: R = the next station in reach, no menu (check the game's own R)


def load(path: Path = DATA) -> list[dict]:
    try:
        return list(json.loads(Path(path).read_text(encoding="utf-8")).get("stations") or [])
    except (OSError, ValueError):
        return []


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def signal(st: dict, lat: float, lon: float, night: bool = False, scale: float = 1.0) -> float:
    """0..1 at this real position: 1 inside clear, a smooth fall to 0 at fringe (AM: the night radii and site);
    both radii x scale (the compressed game map)."""
    if night and st.get("band") == "AM":
        clear, fringe = float(st.get("nclear") or 0), float(st.get("nfringe") or 0)
        slat, slon = st.get("nlat", st["lat"]), st.get("nlon", st["lon"])
    else:
        clear, fringe = float(st.get("clear") or 0), float(st.get("fringe") or 0)
        slat, slon = st["lat"], st["lon"]
    if fringe <= 0:
        return 0.0
    clear, fringe = clear * scale, fringe * scale
    d = km(lat, lon, slat, slon)
    if d <= clear:
        return 1.0
    if d >= fringe:
        return 0.0
    x = (d - clear) / max(1e-6, fringe - clear)
    return round((1 - x) ** 1.6, 4)                     # holds up a while, then fades faster near the edge


def frequency_label(st: dict) -> str:
    return f"{st['freq']:g} AM" if st.get("band") == "AM" else f"{float(st['freq']):.1f} FM"


@dataclass
class Tuner:
    stations: list = field(default_factory=list)
    cfg: TunerConfig = field(default_factory=TunerConfig)
    current: dict | None = None
    level: float = 0.0
    state: str = "off"                 # off / playing / fading / seeking
    _low_for: float = 0.0
    _seek_left: float = 0.0
    _skip: str | None = None          # a manual seek moves on from this one
    _dir: int = 0                     # 0.73.88: a manual seek by frequency: +1 up, -1 down (0 = the best station)
    _from: tuple | None = None        # (band, freq) the frequency seek started from

    def _playable(self, st: dict) -> bool:
        return bool(st.get("url")) and (self.cfg.am or st.get("band") != "AM")

    def _rank(self, st: dict, sig: float) -> tuple:
        g = str(st.get("genre") or "unknown").lower()
        liked = [x.lower() for x in self.cfg.genres]
        same = self.current is not None and g == str(self.current.get("genre") or "").lower() and g != "unknown"
        pref = liked.index(g) if g in liked else len(liked)
        return (pref, 0 if same else 1, -sig)               # 0.73.2: liked genres first, then the one playing

    def best(self, lat: float, lon: float, night: bool = False, exclude: str | None = None) -> tuple[dict | None, float]:
        """The station a seek stops on here (or None: only static)."""
        cands = []
        for st in self.stations:
            if not self._playable(st) or st.get("id") == exclude:
                continue
            s = signal(st, lat, lon, night, self.cfg.scale)
            if s >= self.cfg.min_lock:
                cands.append((self._rank(st, s), st, s))
        if not cands:
            return None, 0.0
        if self._dir:
            return self._by_frequency([(st, s) for _r, st, s in cands])
        cands.sort(key=lambda c: c[0])
        return cands[0][1], cands[0][2]

    def _by_frequency(self, cands: list) -> tuple[dict | None, float]:
        """0.73.88 (the maintainer: next / previous station by frequency): the next receivable station above (or below) the
        one the seek started from, on the same band, wrapping round at the end of the dial. With liked genres set,
        only those stations (when any of them is receivable here)."""
        liked = [x.lower() for x in self.cfg.genres]
        if liked:
            mine = [c for c in cands if str(c[0].get("genre") or "").lower() in liked]
            cands = mine or cands
        band, f0 = self._from if self._from else ("FM", None)
        same = [c for c in cands if (c[0].get("band") or "FM") == band] or cands
        same.sort(key=lambda c: float(c[0].get("freq") or 0))
        if f0 is None:
            pick = same[0] if self._dir > 0 else same[-1]
        elif self._dir > 0:
            pick = next((c for c in same if float(c[0].get("freq") or 0) > f0), same[0])
        else:
            pick = next((c for c in reversed(same) if float(c[0].get("freq") or 0) < f0), same[-1])
        return pick[0], pick[1]

    def tick(self, lat: float | None, lon: float | None, dt: float, night: bool = False,
             rng: random.Random | None = None) -> dict:
        """Advance dt real seconds at this real position -> what the radio does now."""
        rng = rng or random
        if not self.cfg.enabled or lat is None or lon is None:
            self.state, self.level = "off", 0.0
            return self.status()
        if self.state == "seeking":
            self._seek_left -= dt
            if self._seek_left > 0:
                return self.status()
            st, s = self.best(lat, lon, night, exclude=self._skip)
            if st is None:                                   # nothing here: keep seeking (static), try again later
                self._seek_left = rng.uniform(self.cfg.seek_min_s, self.cfg.seek_max_s)
                self.current, self.level = None, 0.0
                return self.status()
            self.current, self.level, self.state, self._low_for, self._skip = st, s, "playing", 0.0, None
            self._dir, self._from = 0, None
            return self.status()
        if self.current is None:                            # first start: straight to the best station
            st, s = self.best(lat, lon, night)
            if st is None:
                self._start_seek(rng)
                return self.status()
            self.current, self.level, self.state = st, s, "playing"
            return self.status()
        self.level = signal(self.current, lat, lon, night, self.cfg.scale)
        if self.level < self.cfg.lost:
            self._low_for += dt
            self.state = "fading"
            if self._low_for >= self.cfg.dwell_s:
                self._start_seek(rng)
        else:
            self._low_for = 0.0
            self.state = "playing" if self.level >= 0.5 else "fading"
        return self.status()

    def _start_seek(self, rng) -> None:
        """0.73.2 (the player: "not x seconds every time"): a real scan is mostly quick, sometimes it hunts a while;
        the radio is either full of static, muted while it scans (many modern radios) or sweeps past other stations."""
        self.state, self.level, self._low_for = "seeking", 0.0, 0.0
        r = rng.random()
        t = rng.uniform(0.6, 2.5) if r < 0.5 else rng.uniform(2.5, 6.0) if r < 0.85 else rng.uniform(6.0, 12.0)
        self._seek_left = max(self.cfg.seek_min_s, min(self.cfg.seek_max_s, t))
        r = rng.random()
        self.seek_sound = "static" if r < 0.6 else "silent" if r < 0.85 else "sweep"

    def disliked_now(self) -> bool:
        """0.73.2: liked genres are set and the station playing is none of them (the list was just changed)."""
        liked = [x.lower() for x in self.cfg.genres]
        return bool(liked and self.current and str(self.current.get("genre") or "").lower() not in liked)

    def seek_now(self, rng: random.Random | None = None, direction: int = 0) -> None:
        """The player pressed seek: move on from this station. direction +1 / -1 = by frequency (0.73.88)."""
        self._skip = self.current.get("id") if self.current else None
        self._dir = 1 if direction > 0 else -1 if direction < 0 else 0
        self._from = ((self.current.get("band") or "FM"), float(self.current.get("freq") or 0)) \
            if self._dir and self.current else None
        self._start_seek(rng or random)

    def status(self) -> dict:
        st = self.current if self.state != "seeking" else None
        return {"state": self.state, "level": round(self.level, 3), "seek_sound": getattr(self, "seek_sound", "static"),
                "call": st.get("call") if st else None, "freq": frequency_label(st) if st else None,
                "city": st.get("city") if st else None, "region": st.get("st") if st else None,
                "genre": st.get("genre") if st else None, "url": st.get("url") if st else None,
                "codec": st.get("codec") if st else None}
