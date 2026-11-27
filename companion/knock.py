"""0.56: a knock on the window - who comes, why, what they say, and whether it costs a ticket.

Cast and lines:  (16 speakers, 192 lines, data/knockers/), voiced on the NAS with Vocalis; a recording is
<folder>/<line id>.wav (e.g. <data>/knock_audio/KNOCK_001_L0003.wav). Without it the caller shows the text only.

When (ROADMAP 3, NOTES "time-skip-ideas"): sleeping or standing too long where you should not.
  where       legal spot (a known truck stop / rest area / parking / motel within LEGAL_M) -> nobody comes
              the job's shipper / receiver lot -> a guard (or a cop), small chance; closed dock / early arrival
              a road (a road cell, or AI traffic passing close) -> police / trooper / deputy / DOT, high chance
              anywhere else off the road -> lower chance
  how long    the limit is drawn from a range each time (when a patrol comes by is random in real life)
  ticket      only police / trooper / deputy write one; amount 100-300 $ ( E, not a legal schedule)
Everything here is a decision on data; the app shows / plays it and adds the ticket to Ledger and the MVR.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

DATA = res.find("data", "knockers")
LEGAL_M = 150.0
POLICE = ("trooper", "deputy", "police")
WHO = {   # place -> roles that come, with weights
    "road": {"trooper": 4, "deputy": 3, "police": 2, "dot": 1, "tow": 1},
    "off_road": {"deputy": 3, "police": 2, "trooper": 1, "trucker": 1, "tow": 1},
    "company_lot": {"guard": 5, "night_guard": 3, "police": 1},
    "closed_dock": {"guard": 3, "night_guard": 4},
    "truck_stop": {"attendant": 4, "trucker": 3, "tow": 1},
    "rest_area": {"dot": 3, "trooper": 2, "attendant": 1},
}
REASONS = {   # place -> reasons that fit it (in the speaker's lines)
    "road": ("no_parking_road", "move_on", "welfare_check", "lights_off", "blocking"),
    "off_road": ("move_on", "welfare_check", "lights_off", "no_parking_lot"),
    "company_lot": ("no_parking_lot", "move_on", "early_arrival", "blocking"),
    "closed_dock": ("closed_dock", "early_arrival", "move_on"),
    "truck_stop": ("friendly_wake", "blocking", "no_parking_lot", "welfare_check", "lights_off"),
    "rest_area": ("move_on", "welfare_check", "lights_off"),
}


@dataclass
class KnockConfig:
    enabled: bool = True
    chance_road: int = 60          # % that someone comes, per long stop on a road
    chance_off_road: int = 15
    chance_company: int = 10       # the job's lot (permission unknown)
    chance_closed_dock: int = 50
    chance_rest_over: int = 50     # 0.74.17: a rest area, sleeping past its posted stay limit (sleep_place.REST_LIMIT_H)
    ticket_chance: int = 60        # % a police knock ends in a ticket on a road (off the road: half)
    fine_min: int = 100            # $ ( E)
    fine_max: int = 300
    stand_min: int = 20            # minutes standing before a patrol may come: drawn each stop ...
    stand_max: int = 45            # ... from this range


@dataclass
class Scene:
    place: str
    role: str
    speaker: str
    name: str
    lines: list[dict] = field(default_factory=list)
    fine_dollars: int = 0


def load_cast(folder: Path = DATA) -> tuple[dict, list[dict]]:
    chars = {}
    for raw in (folder / "characters.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            c = json.loads(raw)
            chars[c["id"]] = c
    lines = []
    for f in sorted(folder.glob("lines*.jsonl")):
        for raw in f.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                ln = json.loads(raw)
                if ln.get("char") in chars:
                    lines.append(ln)
    # 0.73.8: 's speakers (stops, gates - scene_lines.jsonl, step by step) are not window knockers
    speaking = {ln["char"] for ln in lines}
    return {k: c for k, c in chars.items() if k in speaking}, lines


def load_scenes(folder: Path = DATA) -> tuple[dict, list[dict]]:
    """0.73.8: all speakers + the step-by-step lines for stops, inspections and gates."""
    chars = {}
    for raw in (folder / "characters.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            c = json.loads(raw)
            chars[c["id"]] = c
    lines = [json.loads(r) for r in (folder / "scene_lines.jsonl").read_text(encoding="utf-8").splitlines() if r.strip()]
    return chars, [ln for ln in lines if ln.get("char") in chars]


def place_of(legal_spot_m: float | None, at_job_company: bool = False, dock_closed: bool = False,
             on_road: bool = False, spot_kind: str | None = None) -> str:
    """Where the truck stands, for the knock: "legal" (nobody comes) or one of WHO's places."""
    if legal_spot_m is not None and legal_spot_m <= LEGAL_M:
        return {"truck_stop": "legal", "rest_area": "legal", "parking": "legal", "motel": "legal"}.get(spot_kind or "",
                                                                                                    "legal")
    if at_job_company:
        return "closed_dock" if dock_closed else "company_lot"
    return "road" if on_road else "off_road"


class Knocker:
    def __init__(self, config: KnockConfig | None = None, cast: tuple[dict, list[dict]] | None = None,
                 rng: random.Random | None = None):
        self.config = config or KnockConfig()
        self.chars, self.lines = cast or load_cast()
        self.rng = rng or random.Random()
        self.recent: list[str] = []            # line ids heard lately (variety: not again soon)

    def stand_limit(self) -> int:
        lo, hi = sorted((self.config.stand_min, self.config.stand_max))
        return self.rng.randint(lo, hi)

    def chance(self, place: str) -> int:
        c = self.config
        return {"road": c.chance_road, "off_road": c.chance_off_road, "company_lot": c.chance_company,
                "closed_dock": c.chance_closed_dock, "rest_area": c.chance_rest_over}.get(place, 0)

    def maybe(self, place: str, night: bool = False, lights_on: bool | None = None) -> Scene | None:
        """A long stop at ``place``: None (nobody came) or the scene. Truck stops / rest areas only via ``scene``."""
        if not self.config.enabled or place == "legal":
            return None
        if self.rng.random() * 100 >= self.chance(place):
            return None
        return self.scene(place, night=night, lights_on=lights_on)

    def role(self, place: str) -> str:
        """0.74.25.56: who comes (picked before he knocks - the knock comes first, the talk only if you answer)."""
        return self._weighted(WHO.get(place) or WHO["off_road"])

    def scene(self, place: str, night: bool = False, lights_on: bool | None = None, role: str | None = None,
              ticket_mult: float = 1.0) -> Scene:
        role = role or self.role(place)
        speakers = [cid for cid, c in self.chars.items() if c.get("role") == role] or list(self.chars)
        speaker = self.rng.choice(speakers)
        mine = [ln for ln in self.lines if ln["char"] == speaker]
        reasons = [r for r in REASONS.get(place, ()) if any(ln["reason"] == r for ln in mine)]
        if not (night and lights_on) and "lights_off" in reasons:
            reasons.remove("lights_off")              # "your lights are on" only when they are, at night
        out = []
        opener = self._pick([ln for ln in mine if ln["reason"] == "welfare_check" and len(ln["text"].split()) <= 5
                             and ln["id"] not in self.recent])          # a call heard lately is simply left out
        if opener and self.rng.random() < 0.6:
            out.append(opener)                         # "Driver! Hey, driver." first, sometimes
        body = [ln for ln in mine if ln["reason"] in reasons and ln not in out]
        fresh = [r for r in reasons if any(ln["reason"] == r and ln["id"] not in self.recent for ln in body)]
        pick_from = fresh or [r for r in reasons if any(ln["reason"] == r for ln in body)]
        if pick_from:                                  # a reason with lines not heard lately first (variety)
            reason = self.rng.choice(pick_from)
            out.append(self._pick([ln for ln in body if ln["reason"] == reason]))
        elif not out:                                  # never a silent knock
            out.append(self._pick([ln for ln in mine if ln["reason"] != "ticket"]) or self.rng.choice(mine))
        fine = 0
        if role in POLICE and place in ("road", "off_road"):
            chance = self.config.ticket_chance * (1.0 if place == "road" else 0.5) * ticket_mult   # 0.74.25.56
            if self.rng.random() * 100 < chance:
                lo, hi = sorted((self.config.fine_min, self.config.fine_max))
                fine = self.rng.randint(lo, hi)
                t = self._pick([ln for ln in mine if ln["reason"] == "ticket"])
                if t:
                    out.append(t)
        for ln in out:
            self.recent = (self.recent + [ln["id"]])[-40:]
        c = self.chars[speaker]
        return Scene(place, role, speaker, c.get("name", speaker), out, fine)

    def _weighted(self, weights: dict) -> str:
        roles = [r for r in weights if any(c.get("role") == r for c in self.chars.values())] or list(weights)
        total = sum(weights.get(r, 1) for r in roles)
        x = self.rng.random() * total
        for r in roles:
            x -= weights.get(r, 1)
            if x < 0:
                return r
        return roles[-1]

    def _pick(self, pool: list[dict]) -> dict | None:
        fresh = [ln for ln in pool if ln["id"] not in self.recent]
        pool = fresh or pool
        return self.rng.choice(pool) if pool else None


def audio_for(line_id: str, folders) -> Path | None:
    """The recording of a line, if the NAS sync brought it."""
    for f in folders:
        for ext in (".wav", ".mp3"):
            p = Path(f) / f"{line_id}{ext}"
            if p.is_file():
                return p
    return None
