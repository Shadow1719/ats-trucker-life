"""0.70: what a pre-trip finds (the player: "a hose not plugged in, a bulb out... some cost money, some don't").

The catalog (data/pretrip_findings.json): 40 real US pre-trip defects in 8 zones, each with how often it
turns up (weight 1 / 3 / 6, used only AFTER a defect was decided), the fix (free / a part / a service), its cost and
minutes as ranges, what a check may do about it (a fictional, editable fine range for the game) and two phone texts
in EN and RO.

* After a pre-trip: chance_pct that something is found, second_pct for a second one (random - real life is). The
  price and the minutes are drawn once, in the ranges, and shown before you decide.
* Repair: the money goes to the ledger (misc), the minutes move the game clock (the probe's SKIP). A service job also
  waits for the mobile mechanic (30-90 min). Leave it: it stays open and a police stop may write it up.
* A police stop (the game fined you / a scale - an officer is there): each open defect is written up with cite_pct;
  the fine is drawn in its range (x fine_pct). The game cannot show a bulb out - this is the paperwork side only.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

CATALOG = res.find("data", "pretrip_findings.json")


@dataclass
class FindingsConfig:
    enabled: bool = True
    chance_pct: float = 30.0        # a pre-trip finds something
    second_pct: float = 20.0        # ...and a second thing
    cite_pct: float = 50.0          # a police stop writes up each open defect
    fine_pct: float = 100.0         # x the catalog's game fine range
    confirm_s: float = 30.0         # real seconds to press the pre-trip key again = repair

    def clean(self) -> "FindingsConfig":
        for k, lo, hi in (("chance_pct", 0, 100), ("second_pct", 0, 100), ("cite_pct", 0, 100), ("fine_pct", 0, 500),
                          ("confirm_s", 5, 120)):
            setattr(self, k, max(lo, min(hi, float(getattr(self, k)))))
        self.enabled = bool(self.enabled)
        return self


# 0.74.25.10 (the maintainer: "a pre-trip repair that needs no service comes with an F prompt - washer fluid, cleaning the
# lights, whatever a driver can do"): the in-game prompt's words, by the catalog's slug
ON_SITE_ACTIONS = {
    "washer_empty": "Top up the washer fluid", "wiper_blade_torn": "Change the wiper blade",
    "mirror_obscured": "Clean the mirror", "amber_marker_out": "Change the marker bulb",
    "one_low_beam_out": "Change the headlight bulb", "rear_left_turn_out": "Change the turn bulb",
    "plate_lamp_out": "Change the plate bulb", "tire_mildly_low": "Air up the tire",
    "service_gladhand_disconnected": "Connect the glad hand", "gladhand_seal_cracked": "Change the glad hand seal",
    "electrical_plug_unseated": "Seat the electrical plug", "fifth_wheel_not_locked": "Lock the fifth wheel",
    "fifth_wheel_dry": "Grease the fifth wheel", "mudflap_missing": "Fit a mud flap",
    "reflective_tape_obscured": "Clean the reflective tape", "door_latch_unsecured": "Secure the door latch",
    "landing_gear_crank_unsecured": "Stow the landing gear crank", "tandem_pins_not_engaged": "Engage the tandem pins",
    "engine_oil_low_no_leak": "Top up the engine oil", "coolant_low_no_leak": "Top up the coolant",
    "fuel_cap_left_loose": "Tighten the fuel cap", "extinguisher_discharged": "Swap the fire extinguisher",
    "triangle_set_incomplete": "Complete the triangle set", "extinguisher_mount_unlatched": "Latch the extinguisher",
    "annual_inspection_proof_missing": "Put the inspection proof in the cab",
}

def load_catalog(path: Path = CATALOG) -> dict:
    """id -> finding (the catalog's own objects)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {f["id"]: f for f in data.get("findings") or [] if isinstance(f, dict) and f.get("id")}


def _draw(rng: random.Random, rng_range: dict | None, step: int = 1) -> int:
    if not isinstance(rng_range, dict):
        return 0
    lo, hi = int(rng_range.get("min") or 0), int(rng_range.get("max") or 0)
    if hi <= lo:
        return lo
    v = rng.uniform(lo, hi)
    return int(round(v / step) * step) if step > 1 else int(round(v))


CITE_AGAIN_MIN = 24 * 60        # 0.74.25.44: a defect written up is not written up again within a game day


@dataclass
class Defect:
    id: str
    found: float | None = None      # game minutes
    cost: int = 0                   # USD, drawn when found
    minutes: int = 0                # active work, drawn when found
    wait: int = 0                   # a service: the mechanic's arrival
    text: str = ""                  # the phone text shown when found (EN / RO picked then)
    # 0.74.23.14: on the truck but NOT seen - missed on an easy pre-check or at a point not checked; a police / scale
    # inspection still finds it (and then it is known)
    hidden: bool = False
    # 0.74.25.44 (the maintainer: "5 fines for the washer fluid, and the wheel seal - far too many"): when it was last written up
    # (game minutes) - the ticket is in your hand, the next officer within a day does not write it up again
    cited: float | None = None


@dataclass
class Findings:
    open: list = field(default_factory=list)          # [Defect]
    catalog: dict = field(default_factory=dict, repr=False)

    # -- finding ------------------------------------------------------------------------------------------------------
    def roll(self, rng: random.Random, cfg: FindingsConfig, game_time=None, lang: str = "en") -> list:
        """A pre-trip just ended: what it finds now (new ones only, never one already open)."""
        if not cfg.enabled or not self.catalog or rng.random() * 100 >= cfg.chance_pct:
            return []
        n = 2 if rng.random() * 100 < cfg.second_pct else 1
        have = {d.id for d in self.open}
        out = []
        for _ in range(n):
            pool = [f for i, f in self.catalog.items() if i not in have]
            if not pool:
                break
            f = rng.choices(pool, weights=[max(1, int(x["frequency"].get("selection_weight") or 1)) for x in pool])[0]
            have.add(f["id"])
            rep = f.get("repair") or {}
            cost = _draw(rng, rep.get("cost_usd"), 5 if rep.get("mode") == "service" else 1)
            texts = ((f.get("phone") or {}).get("ro" if lang == "ro" else "en") or {}).get("findings") or [f["slug"]]
            d = Defect(f["id"], game_time, cost, _draw(rng, rep.get("time_minutes")),
                       _draw(rng, {"min": 30, "max": 90}) if rep.get("mode") == "service" else 0, rng.choice(texts))
            self.open.append(d)
            out.append(d)
        return out

    def roll_zone(self, rng: random.Random, cfg: FindingsConfig, zones, chance_pct: float, game_time=None,
                  lang: str = "en"):
        """0.73.68: one step of a pre-trip done on foot: maybe one defect from these catalog zones (None = all fine)."""
        if not cfg.enabled or not self.catalog or rng.random() * 100 >= chance_pct:
            return None
        have = {d.id for d in self.open}
        pool = [f for i, f in self.catalog.items() if i not in have and f.get("zone") in zones]
        if not pool:
            return None
        f = rng.choices(pool, weights=[max(1, int(x["frequency"].get("selection_weight") or 1)) for x in pool])[0]
        rep = f.get("repair") or {}
        cost = _draw(rng, rep.get("cost_usd"), 5 if rep.get("mode") == "service" else 1)
        texts = ((f.get("phone") or {}).get("ro" if lang == "ro" else "en") or {}).get("findings") or [f["slug"]]
        d = Defect(f["id"], game_time, cost, _draw(rng, rep.get("time_minutes")),
                   _draw(rng, {"min": 30, "max": 90}) if rep.get("mode") == "service" else 0, rng.choice(texts))
        self.open.append(d)
        return d

    def mode(self, d: Defect) -> str:
        return ((self.catalog.get(d.id) or {}).get("repair") or {}).get("mode") or "driver_free"

    def critical(self, d: Defect) -> bool:
        return bool(((self.catalog.get(d.id) or {}).get("gameplay") or {}).get("block_departure_recommended"))

    def on_site(self, d: Defect) -> bool:
        """0.74.25.10: the driver fixes it himself, there and then (no service)."""
        return bool(((self.catalog.get(d.id) or {}).get("repair") or {}).get("driver_can_fix_on_site"))

    def action(self, d: Defect) -> str:
        """0.74.25.10: the [F] prompt's words for an on-site fix."""
        slug = str((self.catalog.get(d.id) or {}).get("slug") or "")
        return ON_SITE_ACTIONS.get(slug, "Fix it")

    def button(self, d: Defect, lang: str = "en") -> str:
        """'Repair ($20)' / 'Repară (gratis)' / 'Service ($150)'."""
        ro = lang == "ro"
        if d.cost <= 0:
            return "Repară (gratis)" if ro else "Repair (free)"
        word = ("Service" if not ro else "Service") if self.mode(d) == "service" else ("Repară" if ro else "Repair")
        return f"{word} (${d.cost})"

    # -- fixing / leaving -----------------------------------------------------------------------------------------------
    def repair(self, ids=None) -> list:
        """Repair these (default: all open) -> the repaired defects (cost / minutes / wait as drawn)."""
        done = [d for d in self.open if ids is None or d.id in ids]
        self.open = [d for d in self.open if d not in done]
        return done

    # -- a police stop ----------------------------------------------------------------------------------------------------
    def police(self, rng: random.Random, cfg: FindingsConfig, now: float | None = None) -> list:
        """An officer looks at the truck: [(defect, fine USD)] written up (the defects stay open - fix them). A defect
        written up in the last CITE_AGAIN_MIN game minutes is not written up again (``now`` = the game time)."""
        out = []
        for d in self.open:
            if now is not None and d.cited is not None and 0 <= now - d.cited < CITE_AGAIN_MIN:
                continue
            if d.hidden:
                # 0.74.23.32 (the maintainer: "I did the pre-check, all was fine, and still a fine for the washer fluid"): a
                # defect the driver could not know (missed on the check) is a warning - now known, fix it - never a fine
                out.append((d, 0))
                continue
            g = (self.catalog.get(d.id) or {}).get("gameplay") or {}
            fine = _draw(rng, g.get("fine_usd"), 5) * cfg.fine_pct / 100
            if fine <= 0 or rng.random() * 100 >= cfg.cite_pct:
                continue
            out.append((d, int(round(fine))))
        for d, f in out:
            d.hidden = False                             # the officer saw it: known from now on
            if f > 0 and now is not None:
                d.cited = now
        return out

    def known(self) -> list:
        """0.74.23.14: the open defects the driver knows about (the hidden ones wait for an inspection)."""
        return [d for d in self.open if not d.hidden]

    # -- storage ------------------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"open": [asdict(d) for d in self.open]}

    @classmethod
    def load(cls, path: Path, catalog: dict | None = None) -> "Findings":
        cat = catalog if catalog is not None else load_catalog()
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8")).get("open") or []
        except (OSError, ValueError, AttributeError):
            raw = []
        known = set(Defect.__dataclass_fields__)
        ds = [Defect(**{k: v for k, v in r.items() if k in known}) for r in raw if isinstance(r, dict) and r.get("id") in cat]
        return cls(ds, cat)

    def save(self, path: Path) -> None:
        from .ui_util import atomic_write_json
        atomic_write_json(Path(path), self.to_dict())
