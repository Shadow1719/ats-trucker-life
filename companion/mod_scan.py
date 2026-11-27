"""0.73.37: the mods' cab objects, found by themselves (the maintainer: "scan at launch, note what it found, and at the next
launch check if there is anything new").

At app start (in the background) every Workshop item and every mod in Documents/American Truck Simulator/mod is
looked at - only the ones that are new or changed since the last scan (size / time), the rest come from
<data>/mod_scan.json. In each: the interior accessories (def/vehicle/truck/<truck>/accessory/<slot>/<file>.sii, as the
save names them: "slot/file") and their display names ("Mug - Starbucks", "CB Radio", "Water Bottles").
The display name (or the file name when there is none) decides the supply tag by plain words - mug / coffee /
kettle -> coffee, water -> water, cola / pepsi / soda / energy drink -> soda, chips / pizza / snack -> snacks,
CB / Midland / Cobra -> cb ... An item the words do not place is listed as unknown (tag it yourself in
Settings > Supplies). auto_tags feeds the matches to the cab detection beside the user's own patterns.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

ACC = re.compile(r"def/vehicle/(?:truck|truck_dealer)/[^/]+/accessory/([^/]+)/([^/]+)\.sii$", re.I)
UNIT = re.compile(r"(accessory_[a-z_]*data)\s*:\s*[\w.]+\s*\{(.*?)\n\s*\}", re.S)
NAME = re.compile(r'\bname\s*:\s*"([^"]+)"')
# only interior object slots are reported as unknown (not paint, deflectors, door handles, steering wheels...)
OBJECTS = re.compile(r"^(cup_holder|set_cuphold|toy|acc_|l_pillow|int_|cabinet|shelf|table|bed|seat|dash)")
WORDS = [   # (tag, words) - whole words of the display name / file name; the first match wins
    ("cb", r"\bcb\b|cb ?radio|\bmidland\b|\bcobra\b|\buniden\b|\bpresident (?:lincoln|mckinley|jfk|bill)"),
    ("first_aid", r"first ?aid|medicine|medkit|\bpills?\b|ilkyardim|ilaclar"),
    ("water", r"\bwater\b|\bbottles?\b"),
    ("coffee", r"\bmugs?\b|\bcups?\b|\bcoffee|\bkettle|\bthermos|\bespresso|\bstarbucks|\bnescaf"),
    ("soda", r"\bcola\b|coca.?cola|\bpepsi|\bfanta\b|\bsprite\b|\bsoda\b|energy drink|red ?bull|\bmonster\b|"
             r"irn.?bru|\bcans?\b|\bcooler|coolbox"),
    ("snacks", r"\bchips\b|\bcrisps\b|\bsnacks?\b|\bpizza|\bburger|sandwich|chocolate|\bnutella|\bcandy|donut|"
               r"\bcookies?\b|\bpretzel|\bjerky|\bapple\b|\bbanana|biscuit|\bcrackers?\b|\bwafers?\b|"
               r"\bgum\b|\bmints?\b|\bcandy|\bchoco|\bsweets\b|\bcroissant|\bmuffin"),
    ("toiletries", r"paper towel|\btissues?\b|toilet paper|deodorant|\bshaver|\bsoap\b|\bwipes\b|toothbrush|"
                   r"cleaning kit"),
    ("air_freshener", r"freshener|wunderbaum|fragrance|little tree"),
    ("reading", r"magazines?|\bbooks?\b|\bmap\b|\batlas\b|notebook|notepad|\bjournal\b|newspaper"),
    ("pet", r"\bcat\b|\bdog\b|\bkitten\b|\bpuppy\b|\bdoggo\b"),
]
WORDS = [(t, re.compile(w, re.I)) for t, w in WORDS]


def tag_of(display: str, file: str) -> str | None:
    for text in (display, file.replace("_", " ")):
        if not text or text.startswith("@@"):
            continue
        for tag, rx in WORDS:
            if rx.search(text):
                return tag
    return None


def _files(path: Path):
    """(name, read) of every .sii in a mod: a folder, a ZIP or a HashFS .scs (nested packages too)."""
    if path.is_dir():
        for f in path.rglob("*"):
            if f.suffix.lower() == ".sii":
                yield f.relative_to(path).as_posix(), f.read_bytes
            elif f.suffix.lower() in (".zip", ".scs"):
                yield from _files(f)
        return
    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
    except OSError:
        return
    if magic[:2] == b"PK":
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            return
        for n in z.namelist():
            if n.lower().endswith(".sii") and "/accessory/" in n.replace("\\", "/"):
                yield n.replace("\\", "/"), (lambda n=n, z=z: z.read(n))
    elif magic == b"SCS#":
        from .game_files import Source
        try:
            src = Source(path)
            for n in src.walk("def/vehicle"):
                if n.lower().endswith(".sii") and "/accessory/" in n:
                    yield n, (lambda n=n, s=src: (s.read(n) or "").encode("utf-8"))
        except Exception:  # noqa: BLE001 - an archive we cannot read
            return


def has_map(path: Path) -> bool:
    """0.73.38: the mod changes the map (map/usa/*.base sectors) - its roads are not in a road pack built without it."""
    def zip_has(z: Path) -> bool:
        try:
            with zipfile.ZipFile(z) as zf:
                return any(n.replace("\\", "/").lower().startswith("map/usa/") and n.lower().endswith(".base")
                           for n in zf.namelist())
        except (zipfile.BadZipFile, OSError):
            return False
    if path.is_dir():
        if any(path.glob("map/usa/*.base")):
            return True
        return any(zip_has(z) for z in list(path.rglob("*.zip")) + list(path.rglob("*.scs")))
    return zip_has(path)


def scan_mod(path: Path) -> dict:
    """{"items": {"slot/file": display name}, "map": bool} of one mod."""
    items: dict[str, str] = {}
    for name, read in _files(path):
        m = ACC.search(name)
        if not m:
            continue
        key = f"{m.group(1).lower()}/{m.group(2).lower()}"
        if key in items and items[key]:
            continue
        try:
            text = read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            continue
        disp = ""
        for cls, body in UNIT.findall(text):
            if "int" in cls or "addon" in cls:
                n = NAME.search(body)
                disp = n.group(1) if n else ""
                break
        else:
            continue
        items[key] = disp
    return {"items": items, "map": has_map(path)}


def stamp(path: Path) -> str:
    try:
        if path.is_dir():
            files = [f for f in path.rglob("*") if f.is_file()]
            return f"{len(files)}|{sum(f.stat().st_size for f in files)}|{int(max((f.stat().st_mtime for f in files), default=0))}"
        st = path.stat()
        return f"{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        return ""


def mod_paths() -> dict[str, Path]:
    from .game_files import MODS
    from .physics_mod import workshop_dirs
    out = {}
    for w in workshop_dirs():
        for d in w.iterdir():
            if d.is_dir():
                out[f"workshop {d.name}"] = d
    if MODS.is_dir():
        for p in MODS.iterdir():
            if p.suffix.lower() in (".scs", ".zip") and not p.name.lower().startswith("zz_trucker_life"):
                out[p.name] = p
    return out


def scan(data_dir: Path, paths: dict[str, Path] | None = None) -> dict:
    """Scan what is new / changed, keep the rest. Returns {"new": [...], "changed": [...], "gone": [...],
    "found": {mod: {tag: n}}, "unknown": {mod: [items]}}; the full result is in <data>/mod_scan.json."""
    f = Path(data_dir) / "mod_scan.json"
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    first = not old
    mods = old.get("mods") or {}
    paths = mod_paths() if paths is None else paths
    report = {"first": first, "new": [], "changed": [], "gone": sorted(set(mods) - set(paths)), "found": {},
              "unknown": {}}
    for key in report["gone"]:
        mods.pop(key, None)
    for key, p in sorted(paths.items()):
        st = stamp(p)
        if key in mods and mods[key].get("stamp") == st:
            continue
        r = scan_mod(p)
        report["changed" if key in mods else "new"].append(key)
        mods[key] = {"stamp": st, "items": r["items"], "map": r["map"]}
    for key in report["new"] + report["changed"]:
        tags: dict[str, int] = {}
        unknown = []
        for item, disp in mods[key]["items"].items():
            slot, file = item.split("/", 1)
            t = tag_of(disp, file)
            if t:
                tags[t] = tags.get(t, 0) + 1
            elif OBJECTS.match(slot):
                unknown.append(f"{item} ({disp})" if disp else item)
        if tags:
            report["found"][key] = tags
        if unknown:
            report["unknown"][key] = unknown[:40]
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"v": 1, "mods": mods}, indent=1), encoding="utf-8")
    tmp.replace(f)
    return report


def map_check(data_dir: Path, active: set[str] | None) -> dict | None:
    """0.73.38: the map mods that are active now against the ones the road pack (<data>/road_surface.json "mods",
    archive names) was built with. None = nothing to say (unknown / the same). Mods with an unknown map flag (scanned
    before 0.73.38) count as map mods only when the pack names them."""
    try:
        mods = json.loads((Path(data_dir) / "mod_scan.json").read_text(encoding="utf-8")).get("mods") or {}
        pack = json.loads((Path(data_dir) / "road_surface.json").read_text(encoding="utf-8")).get("mods")
    except (OSError, ValueError):
        return None
    if pack is None or active is None:
        return None
    from .mod_sources import workshop_package
    def is_active(key: str) -> bool:
        if key.startswith("workshop "):
            wid = key.split()[1]
            return wid in active or workshop_package(wid) in active
        return Path(key).stem.lower() in active
    now = sorted(k for k, v in mods.items() if v.get("map") and is_active(k))
    built = sorted(pack)
    if now == built:
        return None
    return {"missing": [m for m in now if m not in built], "extra": [m for m in built if m not in now]}


def auto_tags(data_dir: Path) -> dict[str, list[str]]:
    """{tag: ["slot/file", ...]} of every scanned mod item the words placed (exact names, no wildcards)."""
    try:
        mods = json.loads((Path(data_dir) / "mod_scan.json").read_text(encoding="utf-8")).get("mods") or {}
    except (OSError, ValueError):
        return {}
    out: dict[str, list[str]] = {}
    for m in mods.values():
        for item, disp in (m.get("items") or {}).items():
            t = tag_of(disp, item.split("/", 1)[1])
            if t and item not in out.setdefault(t, []):
                out[t].append(item)
    return out
