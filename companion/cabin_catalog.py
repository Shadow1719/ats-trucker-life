"""Game-derived cabin catalog (companion/data/cabin_catalog.json).

Generated from the installed game by ``tools/scs-defs/extract_cabins.py``:
every player-truck ``accessory_cabin_data`` unit with its daycab/sleeper class,
the accessories bound to specific cabins, and every interior item name.
Nothing in it is hand-maintained; re-run the extractor after a game update.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

if getattr(sys, "_MEIPASS", None):  # PyInstaller one-file bundle (Nuitka keeps the data next to the module)
    CATALOG_PATH = Path(getattr(sys, "_MEIPASS", ".")) / "companion" / "data" / "cabin_catalog.json"
else:
    CATALOG_PATH = res.find("data", "cabin_catalog.json")


def _norm(path: str) -> str:
    p = path.strip().strip('"').replace("\\", "/").lower()
    return p if p.startswith("/") else "/" + p


class CabinCatalog:
    def __init__(self, data: dict[str, Any]):
        self.game_version = data.get("game_version")
        self.interior_items: dict[str, list[str]] = data.get("interior_items") or {}
        self.cities: dict[str, dict] = data.get("cities") or {}
        self._by_path: dict[str, dict] = {}
        self._by_key: dict[str, dict] = {}
        for unit_id, cab in (data.get("cabins") or {}).items():
            cab = dict(cab, unit_id=unit_id)
            self._by_path[_norm(cab["data_path"])] = cab
            stem = cab["data_path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
            self._by_key[f"{cab['truck']}:{stem}".lower()] = cab
        self._acc: dict[str, tuple[str, ...]] = {
            _norm(p): tuple(a.get("suitable_for_cabins") or ())
            for p, a in (data.get("cabin_accessories") or {}).items() if a.get("suitable_for_cabins")}
        self._by_unit = {c["unit_id"]: c for c in self._by_path.values()}

    def by_key(self, key: str | None) -> dict | None:
        """Cabin for a cab_detect key ``"<model>:<cabin file stem>"`` (e.g. ``volvo.vnl2018:s860``)."""
        return self._by_key.get(key.lower()) if key else None

    def by_path(self, data_path: str | None) -> dict | None:
        return self._by_path.get(_norm(data_path)) if data_path else None

    def from_accessory_paths(self, paths) -> dict | None:
        """Cabin implied by accessories that only fit certain cabins (the interior, ...)."""
        candidates: set[str] | None = None
        for p in paths:
            fits = self._acc.get(_norm(p)) if p else None
            if fits:
                candidates = set(fits) if candidates is None else candidates & set(fits)
        if not candidates:
            return None
        cabs = [self._by_unit[c] for c in candidates if c in self._by_unit]
        if len({c["profile"] for c in cabs}) == 1:
            return cabs[0] if len(cabs) == 1 else dict(cabs[0], unit_id=None, display_name=None, sleeper_inches=None)
        return None


@lru_cache(maxsize=1)
def catalog() -> CabinCatalog | None:
    try:
        return CabinCatalog(json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
