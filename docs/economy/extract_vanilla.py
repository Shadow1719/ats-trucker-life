"""Vanilla economy inventory for the ATS Trucker Life economy mod (phase 1). READ-ONLY on the game and Documents.

Reads def.scs + dlc_*.scs (SCS HashFS v1/v2) and the map mods' archives (HashFS or ZIP), keeps only the
economy definitions in a scratch folder, and writes:
  docs/economy/vanilla_inventory.csv   file, archive, unit type, unit name, key, value, comment
  docs/economy/vehicle_prices.csv      price/unlock summary by category (count, min, median, max)
  <work>/summary.json                  small facts for the report (versions, country fuel, key lists)

    python docs/economy/extract_vanilla.py [--work C:\\ade\\work\\economy_extract] [--keep-raw]
"""
from __future__ import annotations

import csv
import io
import json
import re
import statistics
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools" / "scs-defs"))
from hashfs import HashFS  # noqa: E402

sys.path.insert(0, str(HERE.parents[1]))
from companion.autostart import find_ats_dir  # noqa: E402

ATS = find_ats_dir(Path(r"C:\Program Files (x86)\Steam\steamapps\common\American Truck Simulator"))
MODS = Path.home() / "Documents" / "American Truck Simulator" / "mod"
MAP_MODS = ("coast_to_coast", "eastern_canada", "western_canada", "more_american_cities", "more american cities")

ECON_FILES = re.compile(
    r"^def/(economy_data[^/]*\.sii|bank_data\.sii|police_data\.sii|damage_data\.sii|skill_data\.sii|"
    r"used_vehicle_config\.sii|special_event_data\.sii|oversize_data\.sii|world/trigger_action\.sii)$|"
    r"^def/(country|cargo|company|ferry|initial_save)/|^def/.*toll[^/]*$|^ui/bank\.sii$", re.I)
VEHICLE = re.compile(r"^def/vehicle/", re.I)
UNIT = re.compile(r"^\s*([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_.]+)\s*\{?\s*$")
KV = re.compile(r"^\s*([A-Za-z0-9_\[\]]+)\s*:\s*(.*?)\s*$")


class ZipArchive:
    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        self.names = [n for n in self.z.namelist() if not n.endswith("/")]

    def files(self):
        return self.names

    def read(self, name):
        return self.z.read(name)


class HashArchive:
    def __init__(self, path):
        self.h = HashFS(str(path))

    def files(self):
        out = []
        for root in ("def", "ui"):
            try:
                out += [f"{d.strip('/')}/{x}" for d, _dirs, files in self.h.walk(root) for x in files]
            except Exception:  # noqa: BLE001 - the archive has no such folder
                pass
        return out

    def read(self, name):
        return self.h.read(name)


def open_archive(path: Path):
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic == b"SCS#":
        return HashArchive(path)
    if magic[:2] == b"PK":
        return ZipArchive(path)
    return None


def split_comment(v: str) -> tuple[str, str]:
    q = False
    for i, c in enumerate(v):
        if c == '"':
            q = not q
        elif not q and (c == "#" or v[i:i + 2] == "//"):
            return v[:i].rstrip(), v[i:].lstrip("#/ ").strip()
    return v, ""


def parse_sii(text: str):
    """Yields (unit type, unit name, key, value, comment) for every key line; includes stay as keys."""
    utype, uname = "", ""
    lines = text.splitlines()
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith(("#", "//")) or line in ("SiiNunit", "{", "}"):
            if line == "}":
                utype, uname = "", ""
            continue
        if line.startswith("@include"):
            yield utype, uname, "@include", line.split(None, 1)[1].strip().strip('"'), ""
            continue
        m = UNIT.match(line)
        nxt = next((x.strip() for x in lines[i + 1:i + 4] if x.strip()), "")
        if m and (line.endswith("{") or nxt.startswith("{")):
            utype, uname = m.group(1), m.group(2)
            continue
        m = KV.match(line)
        if m:
            value, comment = split_comment(m.group(2))
            yield utype, uname, m.group(1), value, comment


def num(v: str):
    try:
        return float(v.strip().strip('"'))
    except ValueError:
        return None


def vehicle_category(path: str) -> str:
    parts = path.lower().split("/")
    # def/vehicle/truck/<brand.model>/<category>/... | def/vehicle/trailer/... | def/vehicle/trailer_owned/...
    if len(parts) > 2 and parts[2] == "truck" and len(parts) > 4:
        return "truck/" + parts[4]
    if len(parts) > 2:
        return parts[2] + ("/" + parts[3] if len(parts) > 4 and parts[2].startswith("trailer") else "")
    return "vehicle"


def main() -> int:
    args = sys.argv[1:]
    work = Path(args[args.index("--work") + 1]) if "--work" in args else Path(r"C:\ade\work\economy_extract")
    keep_raw = "--keep-raw" in args
    work.mkdir(parents=True, exist_ok=True)
    archives = [ATS / "def.scs"] + sorted(ATS.glob("dlc_*.scs"))
    mods = []
    if MODS.is_dir():
        for p in sorted(MODS.iterdir()):
            if p.suffix.lower() in (".scs", ".zip") and any(k in p.name.lower().replace("-", "_") for k in MAP_MODS):
                mods.append(p)
    rows, vstats, sources, unreadable = [], {}, {}, []
    for arch_path in archives + mods:
        try:
            arch = open_archive(arch_path)
        except Exception as e:  # noqa: BLE001
            unreadable.append(f"{arch_path.name}: {e}")
            continue
        if arch is None:
            unreadable.append(f"{arch_path.name}: unknown format")
            continue
        name = arch_path.name
        n_econ = 0
        for f in arch.files():
            econ, veh = bool(ECON_FILES.search(f)), bool(VEHICLE.search(f)) and f.endswith((".sii", ".sui"))
            if not (econ or veh):
                continue
            try:
                data = arch.read(f)
            except Exception as e:  # noqa: BLE001
                unreadable.append(f"{name}:{f}: {e}")
                continue
            if data[:4] in (b"ScsC", b"BSII") or b"\x00" in data[:64]:
                unreadable.append(f"{name}:{f}: encrypted/binary")
                continue
            text = data.decode("utf-8", "replace")
            if econ:
                n_econ += 1
                if keep_raw or not f.lower().startswith(("def/company/", "def/cargo/")):
                    out = work / name / f
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)
                sources.setdefault(f, []).append(name)
                for ut, un, k, v, c in parse_sii(text):
                    rows.append((f, name, ut, un, k, v, c))
            if veh:
                cat = vehicle_category(f)
                for ut, un, k, v, c in parse_sii(text):
                    if k in ("price", "unlock"):
                        x = num(v)
                        if x is not None:
                            vstats.setdefault((cat, k), []).append(x)
        print(f"{name}: {n_econ} economy files", flush=True)

    docs = HERE
    with open(docs / "vanilla_inventory.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "source_archive", "unit_type", "unit_name", "key", "vanilla_value", "file_comment"])
        w.writerows(rows)
    with open(docs / "vehicle_prices.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["category", "key", "count", "min", "median", "max"])
        for (cat, k), xs in sorted(vstats.items()):
            w.writerow([cat, k, len(xs), min(xs), statistics.median(xs), max(xs)])

    # small facts for the report
    def units_of(prefix):
        return [r for r in rows if r[0].lower().startswith(prefix)]
    countries = {}
    for f, a, ut, un, k, v, c in units_of("def/country/"):
        if ut == "country_data" and k in ("fuel_price", "petrol_price", "name", "country_code"):
            countries.setdefault(un, {})[k] = v
            countries[un].setdefault("archives", set()).add(a)
    for c in countries.values():
        c["archives"] = sorted(c["archives"])
    collisions = {f: a for f, a in sources.items() if len(a) > 1 and not f.lower().startswith(("def/company/", "def/cargo/"))}
    small = {}
    for f, a, ut, un, k, v, c in rows:
        fl = f.lower()
        if fl.startswith(("def/country/", "def/cargo/", "def/company/", "def/ferry/")):
            continue
        small.setdefault(f"{a}:{f}", []).append(f"{un} {k}: {v}" + (f"   # {c}" if c else ""))
    cargo_keys, company_keys, ferry_keys = {}, {}, {}
    for f, a, ut, un, k, v, c in rows:
        fl = f.lower()
        bucket = cargo_keys if fl.startswith("def/cargo/") else company_keys if fl.startswith("def/company/") else (
            ferry_keys if fl.startswith("def/ferry/") else None)
        if bucket is not None:
            bucket.setdefault(f"{ut}.{k}", []).append(v)
    def ksum(d):
        out = {}
        for k, vs in sorted(d.items()):
            xs = [x for x in (num(v) for v in vs) if x is not None]
            out[k] = {"n": len(vs), "examples": sorted(set(vs))[:4]} if not xs or len(xs) < len(vs) / 2 else {
                "n": len(vs), "min": min(xs), "median": statistics.median(xs), "max": max(xs)}
        return out
    summary = {"rows": len(rows), "unreadable": unreadable[:40], "n_unreadable": len(unreadable),
               "mods_scanned": [p.name for p in mods], "countries": countries, "collisions": collisions,
               "small_files": small, "cargo_keys": ksum(cargo_keys), "company_keys": ksum(company_keys),
               "ferry_keys": ksum(ferry_keys)}
    (work / "summary.json").write_text(json.dumps(summary, indent=1, default=list), encoding="utf-8")
    print(f"rows {len(rows)}, vehicle stat groups {len(vstats)}, countries {len(countries)}, "
          f"unreadable {len(unreadable)} -> {docs}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
