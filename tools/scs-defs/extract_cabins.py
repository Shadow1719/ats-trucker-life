"""Extract every player-truck cabin and cabin-bound accessory from an ATS install.

Reads the game's own archives (base + DLC HashFS ``*.scs``) and, optionally,
the user's mod folder (HashFS or ZIP ``*.scs``), and writes the catalog the
companion uses to turn a save's ``vehicle_accessory.data_path`` into a cab
profile (daycab / small_sleeper / big_sleeper).

    python tools/scs-defs/extract_cabins.py ^
        --game "D:/SteamLibrary/steamapps/common/American Truck Simulator" ^
        --mods "%USERPROFILE%/Documents/American Truck Simulator/mod" ^
        --out companion/data/cabin_catalog.json

Read-only: archives are opened for reading, nothing in the game folder is
touched. Re-run after a game/DLC update to refresh the catalog.

Classification comes from the cabin's own ``name`` token (``@@cabin_day_cab@@``,
``@@cabin_72in_sleeper@@`` ...), not from the file name or the truck model.
Tokens that carry no sleeper length (Volvo series numbers, "Hi Rise", ...)
are classified through ``TOKEN_CLASSES`` below; anything not listed there is
written as ``unknown`` so the app fails closed instead of guessing.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hashfs import HashFS  # noqa: E402

BIG_SLEEPER_MIN_INCHES = 70  # sleepers this long or longer are "big"; shorter ones small/mid

# Cabin name tokens without an "<N>in" length: (sleeper inches or None for a day cab, basis).
# "game" = length is in the game's own interior/file naming,
# "spec" = manufacturer sleeper length for that cab, not stated by the game.
DAYCAB = "daycab"
TOKEN_CLASSES: dict[str, tuple[int | str | None, str]] = {
    "cabin_day_cab": (DAYCAB, "game"),
    "cabin_300": (DAYCAB, "spec"),               # Volvo VNL 300 = day cab
    "cabin_440": (42, "game"),                   # vnl2025 interior "42m_*"
    "cabin_730": (61, "spec"),                   # VNL 730 61" mid roof
    "cabin_780": (61, "spec"),                   # VNL 780 61" high roof
    "cabin_740": (70, "spec"),                   # VNL 740 70" mid roof (vnl2018 "s740")
    "cabin_840": (74, "game"),                   # vnl2025 interior "74m_*"
    "cabin_860": (74, "game"),                   # vnl2025 interior "74h_*"; VNL 860 77"
    "cabin_mid_roof_sleeper": (52, "spec"),      # Kenworth T680 52" mid roof
    "cabin_hi_rise_sleeper": (76, "spec"),       # T680 76" / 579 80" hi rise
    "cabin_hi_dash_rise_sleeper": (73, "spec"),  # International 73" Hi-Rise
    "cabin_sky_rise_sleeper": (73, "spec"),      # International 73" Sky-Rise
    "cabin_stand_up_sleeper": (72, "spec"),      # Peterbilt 579 72" stand-up
    "cabin_ultra_cab_sleeper": (70, "spec"),     # Peterbilt 389 UltraCab
    "cabin_low_roof_sleeper": (None, "spec"),    # Peterbilt 389 flat top, length not given: small/mid
}

_INCH = re.compile(r"cabin_(\d+)in_")
_UNIT = re.compile(r"^\s*(accessory_\w+)\s*:\s*([\w.]+)\s*\{(.*?)^\}", re.S | re.M)


def _sleeper(inches: int | None) -> str:
    return "big_sleeper" if inches is not None and inches >= BIG_SLEEPER_MIN_INCHES else "small_sleeper"


def classify(token: str | None) -> dict:
    t = (token or "").strip().strip("@")
    if t in TOKEN_CLASSES:
        inches, basis = TOKEN_CLASSES[t]
        if inches == DAYCAB:
            return {"profile": "daycab", "sleeper_inches": None, "basis": basis}
        return {"profile": _sleeper(inches), "sleeper_inches": inches, "basis": basis}
    m = _INCH.match(t)
    if m and "sleeper" in t:
        inches = int(m.group(1))
        return {"profile": _sleeper(inches), "sleeper_inches": inches, "basis": "game"}
    return {"profile": "unknown", "sleeper_inches": None, "basis": "unclassified"}


def _field(body: str, key: str) -> str | None:
    m = re.search(rf'^\s*{key}\s*:\s*"?([^"\n]*)"?', body, re.M)
    return m.group(1).strip() if m else None


def _list(body: str, key: str) -> list[str]:
    return re.findall(rf'^\s*{re.escape(key)}\[\]\s*:\s*"([^"]*)"', body, re.M)


class _Source:
    """Uniform read access over a HashFS or ZIP archive."""

    def __init__(self, path: str):
        self.name = os.path.basename(path)
        with open(path, "rb") as fh:
            magic = fh.read(4)
        if magic == b"PK\x03\x04":
            self.zip = zipfile.ZipFile(path)
            self.fs = None
        else:
            self.zip = None
            self.fs = HashFS(path)

    def truck_files(self):
        """Yield (relative_path, text) for every def/vehicle/truck/**/*.sii."""
        if self.zip is not None:
            for info in self.zip.infolist():
                n = info.filename
                if n.startswith("def/vehicle/truck/") and n.endswith(".sii"):
                    if info.flag_bits & 1:      # encrypted by the mod author: only the name is used
                        yield n, ""
                    else:
                        yield n, self.zip.read(n).decode("utf-8", "replace")
            return
        if self.fs.listdir("def/vehicle/truck") is None:
            return
        for d, _dirs, files in self.fs.walk("def/vehicle/truck"):
            if "/paint_job" in d:
                continue
            for fn in files:
                if fn.endswith(".sii"):
                    raw = self.fs.read(f"{d}/{fn}")
                    if raw is not None:
                        yield f"{d}/{fn}", raw.decode("utf-8", "replace")

    def city_files(self):
        """Yield the text of def/city*.sii and def/city/*.sui (city_data units)."""
        if self.zip is not None:
            for info in self.zip.infolist():
                n = info.filename
                if n.startswith("def/city") and n.endswith((".sii", ".sui")) and not info.flag_bits & 1:
                    yield self.zip.read(n).decode("utf-8", "replace")
            return
        for folder, pick in (("def", lambda f: f.startswith("city")), ("def/city", lambda f: True)):
            listing = self.fs.listdir(folder)
            for fn in (listing[1] if listing else []):
                if pick(fn) and fn.endswith((".sii", ".sui")):
                    raw = self.fs.read(f"{folder}/{fn}")
                    if raw is not None:
                        yield raw.decode("utf-8", "replace")

    def locale(self, lang: str) -> dict[str, str]:
        out: dict[str, str] = {}
        if self.fs is None:
            return out
        listing = self.fs.listdir(f"locale/{lang}")
        for fn in listing[1] if listing else []:
            raw = self.fs.read(f"locale/{lang}/{fn}")
            if raw is None:
                continue
            text = raw.decode("utf-8-sig", "replace")
            keys = re.findall(r'key\[\]:\s*"((?:[^"\\]|\\.)*)"', text)
            vals = re.findall(r'val\[\]:\s*"((?:[^"\\]|\\.)*)"', text)
            out.update(zip(keys, (v.replace('\\"', '"') for v in vals)))
        return out


def _workshop_archives(item: str, game_mm: str | None) -> list[str]:
    """Archives of one workshop item; for versioned items only the package for this game version."""
    versions = os.path.join(item, "versions.sii")
    if not os.path.isfile(versions):
        return sorted(glob.glob(os.path.join(item, "*.scs")) + glob.glob(os.path.join(item, "*.zip")))
    text = open(versions, encoding="utf-8", errors="replace").read()
    picked = []
    for m in re.finditer(r'package_name:\s*"([^"]+)"(.*?)\}', text, re.S):
        name, body = m.group(1), m.group(2)
        compat = re.findall(r'compatible_versions\[\]:\s*"([^"]+)"', body)
        if game_mm and any(c.rstrip(".*").startswith(game_mm) for c in compat):
            picked.append(name)
    picked.append("universal")
    return [p for n in picked for p in (os.path.join(item, n + ".zip"), os.path.join(item, n + ".scs")) if os.path.isfile(p)]


def _archives(game: str, mods: str | None, workshop: str | None = None) -> list[tuple[str, str]]:
    found = [("game", p) for p in sorted(glob.glob(os.path.join(game, "*.scs")))]
    if mods:
        found += [("mod", p) for p in sorted(glob.glob(os.path.join(mods, "*.scs")))]
    if workshop:
        version = _game_version(game) or ""
        game_mm = ".".join(version.split(".")[:2]) or None
        for item in sorted(glob.glob(os.path.join(workshop, "*"))):
            if os.path.isdir(item):
                found += [("workshop", p) for p in _workshop_archives(item, game_mm)]
    return found


def extract(game: str, mods: str | None = None, workshop: str | None = None) -> dict:
    cabins: dict[str, dict] = {}
    accessories: dict[str, dict] = {}
    names: dict[str, str] = {}
    sources: list[str] = []
    errors: list[str] = []

    pending_acc = []
    cities: dict[str, dict] = {}
    all_items: dict[str, set[str]] = {}
    interior_slots: set[str] = set()
    for origin, path in _archives(game, mods, workshop):
        try:
            src = _Source(path)
        except Exception as exc:  # unreadable / unsupported archive
            errors.append(f"{os.path.basename(path)}: {exc}")
            continue
        if origin == "game" and src.name == "locale.scs":
            names = src.locale("en_us")
        touched = False
        for text in src.city_files():
            for m in re.finditer(r"city_data\s*:\s*city\.(\w+)\s*\{(.*?)\n\}", text, re.S):
                body = m.group(2)
                cities[m.group(1)] = {"name": _field(body, "city_name"), "country": _field(body, "country"),
                                      "dealer_brands": sorted(set(_list(body, "vehicle_brands"))),
                                      "source": f"{origin}:{src.name}"}
                touched = True
        for rel, text in src.truck_files():
            parts = rel.split("/")
            if len(parts) < 6:
                continue
            truck, kind = parts[3], parts[4]
            data_path = "/" + rel
            if kind == "accessory" and len(parts) == 7:
                all_items.setdefault(parts[5], set()).add(parts[6][:-4])
                touched = touched or (origin == "workshop" and not text)
                if re.search(r"^\s*accessory_addon_int_data\s*:", text, re.M) or parts[5].startswith("set_"):
                    interior_slots.add(parts[5])
            for m in _UNIT.finditer(text):
                unit_type, unit_id, body = m.groups()
                if unit_type == "accessory_cabin_data" and kind == "cabin":
                    token = (_field(body, "name") or "").strip("@")
                    entry = cabins.setdefault(unit_id, {})
                    cls = classify(token)
                    if cls["profile"] == "unknown" and entry.get("profile", "unknown") != "unknown":
                        # A mod overrode the unit with a plain-text name ("740");
                        # keep the game's own classification for the same id.
                        token, cls = entry["name_token"], {k: entry[k] for k in ("profile", "sleeper_inches", "basis")}
                    entry.update({
                        "unit_id": unit_id,
                        "truck": truck,
                        "data_path": data_path,
                        "name_token": token,
                        "variant": _field(body, "variant"),
                        "default_interior": next((d for d in _list(body, "defaults") if "/interior/" in d), None),
                        **cls,
                    })
                    entry.setdefault("sources", []).append(f"{origin}:{src.name}")
                    touched = True
                else:
                    suit = _list(body, "suitable_for")
                    conf = _list(body, "conflict_with")
                    if unit_type == "accessory_interior_data" or any(".cabin" in s for s in suit + conf):
                        pending_acc.append((origin, src.name, truck, kind, data_path, unit_type,
                                            unit_id, _field(body, "name"), suit, conf))
                        touched = True
        if touched:
            sources.append(f"{origin}:{src.name}")

    for (origin, sname, truck, kind, data_path, unit_type, unit_id, name, suit, conf) in pending_acc:
        entry = accessories.setdefault(data_path, {})
        entry.update({
            "unit_id": unit_id,
            "truck": truck,
            "kind": kind,
            "unit_type": unit_type,
            "name_token": (name or "").strip("@") or None,
            "suitable_for_cabins": [s for s in suit if s in cabins],
            "conflict_with_cabins": [s for s in conf if s in cabins],
        })
        entry.setdefault("sources", []).append(f"{origin}:{sname}")

    for c in cabins.values():
        c["display_name"] = names.get(c["name_token"], c["name_token"]).replace('\\"', '"')

    return {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "game_version": _game_version(game),
        "big_sleeper_min_inches": BIG_SLEEPER_MIN_INCHES,
        "sources": sources,
        "errors": errors,
        "cabins": dict(sorted(cabins.items())),
        "cabin_accessories": dict(sorted(accessories.items())),
        # interior items (cup holder, toys, ...) as "<slot>": [names]; the save
        # shows them as "<slot>/<name>", which the supply tags match against
        "interior_items": {k: sorted(all_items[k]) for k in sorted(interior_slots)},
        # every city_data unit (game + mods): dealer_brands = truck dealers in that city
        "cities": dict(sorted(cities.items())),
    }


def _game_version(game: str) -> str | None:
    try:
        raw = HashFS(os.path.join(game, "version.scs")).read("version.sii")
    except Exception:
        return None
    if not raw:
        return None
    m = re.search(rb'version\s*:\s*"?([\w.]+)', raw)
    return m.group(1).decode() if m else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--game", required=True, help="ATS install folder (contains def.scs)")
    ap.add_argument("--mods", help="optional mod folder to include")
    ap.add_argument("--workshop", help="optional Steam workshop folder (steamapps/workshop/content/270880)")
    ap.add_argument("--out", default=os.path.join("companion", "data", "cabin_catalog.json"))
    args = ap.parse_args(argv)

    catalog = extract(args.game, args.mods, args.workshop)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(catalog, fh, indent=1, ensure_ascii=False)
        fh.write("\n")

    cabs = catalog["cabins"].values()
    unknown = [c["unit_id"] for c in cabs if c["profile"] == "unknown"]
    print(f"{len(catalog['cabins'])} cabins, {len(catalog['cabin_accessories'])} cabin accessories, "
          f"{sum(map(len, catalog['interior_items'].values()))} interior items, {len(catalog['cities'])} cities "
          f"from {len(catalog['sources'])} archives -> {args.out}")
    for e in catalog["errors"]:
        print("  skipped:", e)
    if unknown:
        print("  UNCLASSIFIED (add to TOKEN_CLASSES):", ", ".join(unknown))
    return 1 if unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
