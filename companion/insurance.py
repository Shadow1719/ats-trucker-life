"""0.74.14: the monthly insurance premium (the maintainer: "yes, do the monthly premium"; formula:  section 5).

One own-authority tractor - the one YOU drive (hired drivers' trucks are insured inside the game's own per-km
"maintenance + insurance" cost: never twice), its owned trailer added to the value. Quick Jobs in a company truck
cost you nothing. Accrues per covered game day, billed every 30 game days through the app's charge.

    U  = clamp(1 + 0.10 * (miles per 30 days / 10,000 - 1), 0.85, 1.25)   mileage exposure, liability only
    monthly = (L x A x U + 0.04 x V / 12 + CARGO) x S + OCC                Relaxed: x 0.70, a gentler S
    L $650 liability ($1M), CARGO $125 ($100k general freight), V = insured value (truck + owned trailer),
    A 1.5 while the company is younger than 12 game months, S = 1 + 0.20 x minor + 0.50 x major claims
    (weights by age: < 12 months 1, < 24 0.5, < 36 0.25), capped 2.5 (Relaxed 1 + 0.10 / 0.25, cap 1.75),
    OCC $144.40 occupational accident, optional.
Every constant is a gameplay calibration anchored to published ranges, not a quote.
"""
from __future__ import annotations

from dataclasses import dataclass

L_LIABILITY, CARGO, PD_RATE, OCC = 650.0, 125.0, 0.04, 144.40
MONTH = 30                       # game days per billing period
MAJOR_CENTS = 2_500_000          # a crash costing $25,000+ counts as major (when the cost is known)


@dataclass
class PremiumConfig:
    enabled: bool = True
    occ: bool = False            # occupational accident ($144.40)
    value: int = 0               # insured value override, $ (0 = estimated from the truck's parts and miles)
    trailer_value: int = 0       # owned trailer override, $ (0 = estimated)


def claim_weights(crashes: list[tuple[int, int]], today: int) -> tuple[float, float]:
    """crashes = [(game day, cents or 0)] -> (weighted minor, weighted major)."""
    minor = major = 0.0
    for day, cents in crashes:
        age = today - day
        w = 1.0 if age < 360 else 0.5 if age < 720 else 0.25 if age < 1080 else 0.0
        if cents and cents >= MAJOR_CENTS:
            major += w
        else:
            minor += w
    return minor, major


def monthly(value: float, miles_30d: float, new_company: bool, minor: float, major: float,
            relaxed: bool = False, occ: bool = False) -> float:
    u = min(1.25, max(0.85, 1 + 0.10 * (miles_30d / 10000 - 1)))
    a = 1.5 if new_company else 1.0
    if relaxed:
        s = min(1.75, 1 + 0.10 * minor + 0.25 * major)
    else:
        s = min(2.5, 1 + 0.20 * minor + 0.50 * major)
    base = (L_LIABILITY * a * u + PD_RATE * max(0.0, value) / 12 + CARGO) * s
    return round((0.70 * base if relaxed else base) + (OCC if occ else 0.0), 2)


def depreciated(new_price: float, odometer_km: float) -> float:
    """The truck's insured (current) value: -8 % per 100,000 miles, never under 30 % of new. An estimate."""
    miles = max(0.0, odometer_km or 0) / 1.609344
    return round(new_price * min(1.0, max(0.30, 1 - 0.08 * miles / 100000)))


TERM_DAYS = {"real": 360, "relaxed": 90}   # a quote holds for one term: a year (Relaxed: a quarter)
INCIDENT_GAP_MIN = 120                      # crash records closer than this (game minutes) are one accident


def incidents(crashes: list[tuple[int, float | None]]) -> list[int]:
    """0.74.23.41 (an audit): [(game day, game minutes or None)] of the record's CRASH events -> the game day of
    each accident: several impacts of one wreck are one incident. The cost of an accident is not known here (the
    record holds the FINE, never the damage), so every incident counts as minor - never major from a fine."""
    out, last = [], None
    for day, gt in sorted(crashes, key=lambda c: (c[0], c[1] if c[1] is not None else 0)):
        if last is not None and gt is not None and gt - last < INCIDENT_GAP_MIN:
            last = gt
            continue
        out.append(day)
        last = gt
    return out


@dataclass
class Policy:
    """Per profile. 0.74.23.41 (an audit): the price is LOCKED for a term (a year, Relaxed a quarter) and
    re-quoted only at renewal - a crash raises the NEXT term, never the days already gone; a new truck / another level
    re-prices from that day on. The premium accrues per COVERED game day (switched off = not covered = not billed),
    billed every 30 game days."""
    start_day: int | None = None          # the billing period's first game day
    odo_start: float | None = None        # km at the term's start (the miles that drive U at renewal)
    billed: tuple = ()                    # period ids already charged
    first_day: int | None = None          # the first day insured (the company's age, if the profile is unknown)
    rate: float | None = None             # the locked monthly $ of this term
    rate_sig: str = ""                    # what the rate was quoted for (truck, level, OCC, value override)
    term_start: int | None = None
    last_day: int | None = None           # the last game day accrued
    accrued: float = 0.0                  # $ owed for the covered days of this period
    covered_days: int = 0

    def to_dict(self) -> dict:
        return {"start_day": self.start_day, "odo_start": self.odo_start, "billed": list(self.billed)[-24:],
                "first_day": self.first_day, "rate": self.rate, "rate_sig": self.rate_sig,
                "term_start": self.term_start, "last_day": self.last_day, "accrued": round(self.accrued, 4),
                "covered_days": self.covered_days}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Policy":
        d = d or {}
        return cls(d.get("start_day"), d.get("odo_start"), tuple(d.get("billed") or ()), d.get("first_day"),
                   d.get("rate"), d.get("rate_sig") or "", d.get("term_start"), d.get("last_day"),
                   float(d.get("accrued") or 0.0), int(d.get("covered_days") or 0))

    def pause(self, today: int) -> None:
        """Not covered today (switched off, no own truck): the days until the next tick are never billed."""
        if self.start_day is not None:
            self.last_day = today

    def tick(self, today: int, odo_km: float | None, quote, sig: str = "", term: int = TERM_DAYS["real"]
             ) -> tuple[str, float, int] | None:
        """Once a game day is enough, on a covered day. quote(miles_30d) -> monthly $. Returns (period id, $ to
        charge, covered days) when a 30-day period closes, else None."""
        if self.start_day is None:
            self.start_day, self.odo_start, self.term_start, self.last_day = today, odo_km, today, today
            self.first_day = self.first_day if self.first_day is not None else today
            self.rate, self.rate_sig = quote(10000.0), sig       # no miles yet: average exposure
            return None
        if self.rate is None:                                    # a policy saved before 0.74.23.41: start a term
            self.rate, self.rate_sig, self.term_start, self.odo_start = quote(10000.0), sig, today, odo_km
            self.last_day = self.start_day if self.last_day is None else self.last_day
        if self.last_day is None or today < self.last_day:       # an older save loaded: nothing to accrue
            self.last_day = today
        days = today - self.last_day
        if days > 0:
            self.accrued += self.rate * days / MONTH
            self.covered_days += days
            self.last_day = today
        if self.term_start is None or today - self.term_start >= term:      # renewal: the claims and miles count now
            miles = max(0.0, ((odo_km or 0) - (self.odo_start or odo_km or 0)) / 1.609344)
            span = max(1, today - (self.term_start if self.term_start is not None else today))
            self.rate, self.rate_sig = quote(miles * MONTH / span), sig
            self.term_start, self.odo_start = today, odo_km
        elif sig != self.rate_sig:                               # another truck / level: priced from today on
            self.rate, self.rate_sig = quote(10000.0), sig
        if today - self.start_day < MONTH:
            return None
        pid = f"p{self.start_day}"
        bill, n = round(self.accrued, 2), self.covered_days
        self.start_day, self.accrued, self.covered_days = today, 0.0, 0
        if pid in self.billed or n <= 0:
            return None
        self.billed = (*self.billed, pid)
        return pid, bill, n
