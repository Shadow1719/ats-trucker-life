"""dev 2026-11-07 (LAB) - the ADR course, the model (adr_course_ui.py does the rest; core 0.9.68 adr_lock.hpp / quiz.hpp).

the maintainer 2026-11-07: "Cursurile se fac doar mergand fizic la Agency. Acolo unde gasesti soferi. Cand esti in curte si te
duci langa cladire ai prompt de soferi (cel vanilla de la poarta) si adr, meniul nostru, care deschide clasele vanila.
Cand dai click pe unul porneste ecranul cu testul"; "Clasele adr - examen = loading screen si 1-2-3 intrebari reale cu
variante de raspuns. Nu nimeresti, nu iei examenul. Cu time skip si bani cheltuiti"; "Poti folosi eventul din vanilla
cand vrei sa iei o clasa dar nu ai puncte, si il fortezi mereu cand e fara curs/test"; "Fara easy. Poti pune o bifa
undeva de hint".

Here: where the agencies are (data/agencies.json, from the map), the game's ADR ranks -> classes, the test's questions
(data/adr_questions.json: 2 of the class + 1 general, answers shuffled), the grading. A free skill point is still the
game's rule: the core reports a pick only when the game itself would allow it."""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from . import res

RANK_CLASS = {1: "1", 2: "2", 3: "3", 4: "4", 5: "6", 6: "8"}     # the game's ADR ranks (skill_data rank_classes)
CLASS_NAME = {"1": "Explosives", "2": "Gases", "3": "Flammable liquids", "4": "Flammable solids",
              "6": "Toxic and infectious substances", "8": "Corrosives"}
YARD_M = 150.0            # the truck parked this near an agency's map point = you are in its yard
# the maintainer 2026-11-07: "Putem pune si un program luni - vineri 9-13? ... (ora 13 pt ca 13+6 =19) nu poti avea cursurile
# 24/7" - a course starts Monday to Friday, 09:00 - 13:00 (the game's clock: minute 0 = Monday 00:00); fixed, like a
# real school's timetable
OPEN_DAYS = (0, 1, 2, 3, 4)
OPEN_FROM = 9 * 60
LAST_START = 13 * 60
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass
class CourseConfig:
    enabled: bool = False
    hint: bool = False        # "Hint": a marker on the right answer
    fee: int = 350            # dollars per class (the course and the test)
    hours: float = 6.0        # the course's time (the clock skips it)

    def clean(self) -> "CourseConfig":
        self.fee = max(0, min(5000, int(self.fee or 0)))
        self.hours = max(0.5, min(24.0, float(self.hours or 6.0)))
        return self


def _data(name: str):
    try:
        return json.loads(Path(res.find("data", name)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def agencies() -> list:
    d = _data("agencies.json") or {}
    return [a for a in d.get("agencies") or [] if isinstance(a.get("x"), (int, float)) and isinstance(a.get("z"), (int, float))]


def agency_near(x, z, rows: list | None = None, radius: float = YARD_M) -> dict | None:
    if not isinstance(x, (int, float)) or not isinstance(z, (int, float)):
        return None
    best, dist = None, radius
    for a in agencies() if rows is None else rows:
        d = math.hypot(a["x"] - x, a["z"] - z)
        if d <= dist:
            best, dist = a, d
    return best


def is_open(game_min) -> bool:
    if not isinstance(game_min, (int, float)):
        return False
    m = int(game_min)
    return (m // 1440) % 7 in OPEN_DAYS and OPEN_FROM <= m % 1440 <= LAST_START


def next_open(game_min) -> tuple[int, str]:
    """(minutes until the next course start, "Tue 09:00"); (0, ...) when it is open now."""
    m = int(game_min)
    if is_open(m):
        return 0, f"{DAYS[(m // 1440) % 7]} {m % 1440 // 60:02d}:{m % 60:02d}"
    day0 = m // 1440
    for k in range(0, 8):
        start = (day0 + k) * 1440 + OPEN_FROM
        if start > m and (day0 + k) % 7 in OPEN_DAYS:
            return start - m, f"{DAYS[(day0 + k) % 7]} 09:00"
    return 0, ""


def opening_wait_screen(minutes, rng: random.Random | None = None) -> tuple[str, str]:
    """(waiting-screen kind, picture) while you wait for the agency to open - a classic wait, never the classroom
    (the maintainer 2026-11-07: "Skip nu trebuie sa afiseze poza cu clasa. Tu nu esti in clasa ... Stat in cabina, somn, cafea
    pe scara cabinei"): a night or a weekend = asleep in the bunk; shorter = coffee on the cab step or waiting by the
    truck (one of them, by chance)."""
    if int(minutes or 0) >= 6 * 60:
        return "sleep", "wait_sleep"
    return (rng or random.Random()).choice((("rest", "wait_rest"), ("wait", "wait_noload")))


def questions_for(rank: int, n_class: int = 2, n_general: int = 1, rng: random.Random | None = None) -> list:
    """The test: [{q, a: [...], right}] - n_class of the class + n_general, each answer list shuffled."""
    rng = rng or random.Random()
    bank = _data("adr_questions.json") or {}
    pool = list((bank.get("classes") or {}).get(RANK_CLASS.get(rank, ""), []))
    gen = list(bank.get("general") or [])
    picked = rng.sample(pool, min(n_class, len(pool))) + rng.sample(gen, min(n_general, len(gen)))
    out = []
    for q in picked:
        order = list(range(len(q["a"])))
        rng.shuffle(order)
        out.append({"q": q["q"], "a": [q["a"][i] for i in order], "right": order.index(int(q["right"]))})
    return out


def grade(test: list, picks: list) -> bool:
    """Passed only with every answer right ("Nu nimeresti, nu iei examenul")."""
    return len(picks) == len(test) and all(p == q["right"] for p, q in zip(picks, test))
