"""City -> state / province, for region.Whereabouts (OSS-01: the public tree ships no table made from game or mod
files).

Where the table comes from, first hit wins:
1. the dev catalog (``data/cabin_catalog.json`` "cities", made by tools/scs-defs/extract_cabins.py) when it is there -
   the dev app keeps its full table;
2. ``<data>/cities.json``, made on this PC from the player's own game files and kept until the game's archives change;
3. nothing yet: ``refresh`` reads the game's own archives (and the player's mod folder) once in the background,
   writes the cache and hands the table to ``on_ready``.
Only ``city_data`` units are read: the city token, ``city_name``, ``country`` (the state / province token) and, since
2026-11-03 (save_unlocks.py), whether the city has a truck dealer (``vehicle_brands``)."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

CATALOG = Path(__file__).resolve().parent / "data" / "cabin_catalog.json"
CACHE_NAME = "cities.json"
CACHE_VERSION = 2                       # 2: + "dealer"
_UNIT = re.compile(r"city_data\s*:\s*city\.(\w+)\s*\{(.*?)\n\}", re.S)
_DEALER = re.compile(r"^\s*vehicle_brands\s*(\[\d*\])?\s*:\s*\S", re.M)


def _field(body: str, key: str) -> str | None:
    m = re.search(rf'^\s*{key}\s*:\s*"?([^"\n]*)"?', body, re.M)
    return m.group(1).strip() if m else None


def parse(text: str) -> dict:
    """{token: {"name", "country", "dealer"}} of every city_data unit in one definition file's text."""
    out = {}
    for m in _UNIT.finditer(text or ""):
        country = _field(m.group(2), "country")
        if country:
            out[m.group(1)] = {"name": _field(m.group(2), "city_name") or m.group(1), "country": country,
                               "dealer": bool(_DEALER.search(m.group(2)))}
    return out


def from_catalog(path: Path = CATALOG) -> dict | None:
    try:
        cities = json.loads(path.read_text(encoding="utf-8")).get("cities")
    except (OSError, ValueError, AttributeError):
        return None
    return {k: {"name": (v or {}).get("name"), "country": (v or {}).get("country"),
                "dealer": bool((v or {}).get("dealer_brands"))} for k, v in cities.items()} \
        if isinstance(cities, dict) and cities else None


def archives() -> list[Path]:
    """The game's own archives (base first, DLCs after), then the player's mod folder."""
    from . import game_files as gf
    out = list(gf.game_archives())
    if gf.MODS.is_dir():
        out += sorted(p for p in gf.MODS.iterdir() if p.suffix.lower() in (".scs", ".zip") and p.is_file())
    return out


def signature(paths) -> list:
    out = []
    for p in paths:
        try:
            st = Path(p).stat()
            out.append([Path(p).name, st.st_size, int(st.st_mtime)])
        except OSError:
            continue
    return out


def scan(paths) -> dict:
    """Read def/city*.sii and def/city/*.sui of each archive (later archives win, as in the game)."""
    from . import game_files as gf
    cities: dict = {}
    for p in paths:
        try:
            src = gf.Source(Path(p))
            names = [f for f in src.list("def") if f.rsplit("/", 1)[-1].startswith("city")] + src.list("def/city")
            for name in names:
                if name.endswith((".sii", ".sui")):
                    cities.update(parse(src.read(name) or ""))
            src.close()
        except Exception:  # noqa: BLE001 - an unreadable archive adds nothing
            continue
    return cities


def from_cache(data_dir: Path, sig: list | None = None) -> dict | None:
    try:
        d = json.loads((Path(data_dir) / CACHE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("v") != CACHE_VERSION or not isinstance(d.get("cities"), dict):
        return None
    if sig is not None and d.get("sig") != sig:
        return None
    return d["cities"]


def build(data_dir: Path) -> dict:
    """Scan this PC's game files and write the cache (not when nothing was found: the next start tries again)."""
    paths = archives()
    cities = scan(paths)
    if cities:
        try:
            f = Path(data_dir) / CACHE_NAME
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"v": CACHE_VERSION, "sig": signature(paths), "cities": cities}), encoding="utf-8")
        except OSError:
            pass
    return cities


def load(data_dir: Path) -> dict:
    """The table to use now: the dev catalog's, else the cache made on this PC (from older game files too), else {}."""
    return from_catalog() or from_cache(data_dir) or {}


def refresh(data_dir: Path, known: dict, on_ready=None, background: bool = True):
    """Without the dev catalog: check the cache against the game's archives, re-read them when they changed (or when
    there is no cache), and hand a table that differs from `known` to on_ready(cities). Call it after the caller has
    put `known` in place: on_ready may run at once. Returns the thread (None when nothing is to be done)."""
    if from_catalog():
        return None

    def work():
        try:
            fresh = from_cache(data_dir, signature(archives()))
            cities = fresh if fresh is not None else build(data_dir)
        except Exception:  # noqa: BLE001 - no game here: no regions
            return
        if cities and cities != known and on_ready is not None:
            on_ready(cities)

    if not background:
        work()
        return None
    th = threading.Thread(target=work, name="city-table", daemon=True)
    th.start()
    return th
