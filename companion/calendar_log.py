"""0.73.99: the calendar's day log (the maintainer: "I want everything noted there - configurable"). Every notable thing the app
tells the player (the phone's notes: road, police, pre-trip, the spare, the service, jobs, money, weather, CB...) plus
the duty changes (slept, pre-trip done) goes into a small per-profile journal, by game day; the Calendar page shows it
under the day. Each kind has its own switch (Settings > Calendar); the money itself stays the ledger's.
"""
from __future__ import annotations

import json
from pathlib import Path

KINDS = ("road", "pretrip", "job", "money", "rest", "needs", "weather", "cb", "game")
MAX_PER_DAY = 300
# the phone's note categories -> our kinds (anything else: road)
FROM_PHONE = {"road": "road", "job": "job", "money": "money", "weather": "weather", "cb": "cb", "needs": "needs",
              "general": "game", "walk_failed": "pretrip"}


class CalendarLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.days: dict[str, list] = {}
        self._loaded = False

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                    self.days.setdefault(e["day"], []).append(e)
                except (ValueError, KeyError, TypeError):
                    continue
        except OSError:
            pass

    def add(self, day: str, game_time, kind: str, text: str, style: str = "info") -> bool:
        """One line for that game day; repeated identical text within 10 game minutes is dropped."""
        if not day or not text:
            return False
        self._load()
        lst = self.days.setdefault(day, [])
        gt = float(game_time) if isinstance(game_time, (int, float)) else None
        for e in lst[-8:]:
            if e["text"] == text and (gt is None or e.get("gt") is None or abs(gt - e["gt"]) < 10):
                return False
        if len(lst) >= MAX_PER_DAY:
            return False
        e = {"day": day, "gt": gt, "kind": kind if kind in KINDS else "road", "text": str(text)[:240], "style": style}
        lst.append(e)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return True

    def on(self, day: str) -> list:
        self._load()
        return sorted(self.days.get(day, []), key=lambda e: e.get("gt") or 0)

    def count(self, day: str) -> int:
        self._load()
        return len(self.days.get(day, []))
