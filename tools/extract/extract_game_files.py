"""Copy ONLY a short list of plain-text def files out of the game's archives, read-only, with a report.

For a test PC (docs/plan/GAMING_PC_extract_2026-10-15.md). Uses the repo's own read-only archive reader
(tools/scs-defs/hashfs.py for .scs HashFS, zipfile for .scs/.zip mods) - the same one the app's economy mod uses on
ATS 1.60 - so no extractor, no full extraction, nothing is written outside --out.

    python tools/extract/extract_game_files.py --ats "D:\\SteamLibrary\\steamapps\\common\\American Truck Simulator" --list
    python tools/extract/extract_game_files.py --ats "D:\\...\\American Truck Simulator"          (writes + REPORT.md)

Archives read: <ats>/def.scs, <ats>/dlc_*.scs, the map mods active in the last session (Documents/American Truck
Simulator/game.log.txt "[mods] Active ..." lines, read only) found in the mod folder, and the Steam Workshop items
given with --workshop (default 2164516577 3032249211) under <steamapps>/workshop/content/270880/<id>/.
An archive that cannot be opened, or an entry that is encrypted / unreadable, is skipped and listed in the report:
nothing is ever decrypted or forced.

Round 2 (`--workshop-only`, docs/plan/GAMING_PC_workshop_round2.md): only the given Workshop items, packed (.scs /
.zip) AND unpacked (loose files in the item's folder). Every file of those items is listed by name and size (never
its content); only plain-text SII files on the WS_ALLOWED list are copied. A file that is not plain text (binary or
encrypted SII) is skipped, never decoded.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "scs-defs"))

# the ONLY paths copied (archive-relative, fnmatch patterns; "**" = any depth below)
ALLOWED = (
    ("lights", "def/world/semaphore_profile*.sii"),
    ("right_on_red", "def/world/traffic_rules*.sii"),
    ("daylight", "def/env_data*.sii"),
    ("daylight", "def/climate/**/*.sii"),
    ("daylight", "def/climate/*.sii"),
    ("seat_check", "def/vehicle/physics_interior_camera.sii"),
    ("weigh_check", "def/world/trigger_action.sii"),
)
# round 2 (Workshop items only): their package files and any def/world text, as how a mod does right on red / day
# and night is not known in advance; climate and env_data as in round 1
WS_ALLOWED = (
    ("package", "manifest.sii"),
    ("package", "versions.sii"),
    ("world", "def/world/*.sii"),
    ("daylight", "def/env_data*.sii"),
    ("daylight", "def/climate/**/*.sii"),
    ("daylight", "def/climate/*.sii"),
)
FOLDERS = ("def/world", "def", "def/climate", "def/vehicle")     # where the patterns can match
MAX_FILE = 2_000_000          # a def text file larger than this is not what we want
MAX_TOTAL = 20_000_000
MAP_MODS = ("coast_to_coast", "eastern_canada_expansion", "western_canada_expansion", "more_american_cities",
            "more american cities", "canamania", "reforma", "promods")
DEFAULT_WORKSHOP = ("2164516577", "3032249211")


def match(path: str, allowed=None) -> str | None:
    p = path.replace("\\", "/").lstrip("/").lower()
    for topic, pat in allowed or ALLOWED:
        if "**" in pat:
            base, tail = pat.split("/**/")
            if p.startswith(base + "/") and fnmatch.fnmatch(p.rsplit("/", 1)[-1], tail):
                return topic
        elif fnmatch.fnmatch(p, pat) and p.count("/") == pat.count("/"):    # "*" stays in its folder
            return topic
    return None


class Archive:
    """Read-only view of one archive: list the candidate paths, read one file. Never writes."""

    def __init__(self, path: Path, allowed=None):
        self.path = path
        self.allowed = allowed or ALLOWED
        with open(path, "rb") as f:
            magic = f.read(4)
        self.hfs = self.zip = None
        if magic == b"SCS#":
            from hashfs import HashFS
            self.hfs = HashFS(str(path))
        elif magic[:2] == b"PK":
            self.zip = zipfile.ZipFile(path)
        else:
            raise ValueError(f"not an SCS / ZIP archive (magic {magic!r})")

    def candidates(self) -> list[str]:
        if self.zip is not None:
            return [n for n in self.zip.namelist() if not n.endswith("/") and match(n, self.allowed)]
        out, seen = [], set()

        def walk(folder, deep):
            r = self.hfs.listdir(folder)
            if not r:
                return
            dirs, files = r
            for f in files:
                p = f"{folder}/{f}"
                if p not in seen and match(p, self.allowed):
                    seen.add(p)
                    out.append(p)
            if deep:
                for d in dirs:
                    walk(f"{folder}/{d}", True)
        for folder in FOLDERS:
            walk(folder, folder == "def/climate")
        for p in ("manifest.sii", "versions.sii"):
            if match(p, self.allowed) and self.hfs.read(p) is not None and p not in seen:
                out.append(p)
        return out

    def read(self, path: str) -> bytes:
        if self.zip is not None:
            info = self.zip.getinfo(path)
            if info.flag_bits & 0x1:
                raise PermissionError("encrypted entry - skipped, never decrypted")
            return self.zip.read(info)
        return self.hfs.read(path)


def active_map_mods(log: Path) -> set[str] | None:
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    import re
    # Names can contain spaces and parentheses; metadata starts at the explicit '(name:' delimiter (the 1.60 log).
    # A line without it: the first word (same rule as companion/economy_mod.active_mods).
    found = set()
    for line in re.findall(r"\[mods\] Active (?:local|workshop) mod (.+)", text):
        found.add((line.split(" (name:")[0] if " (name:" in line else line.split()[0]).strip().lower())
    return found or None


class Folder:
    """Read-only view of the LOOSE files of an unpacked Workshop item (round 2). A file's game path starts at its
    first "def/" folder (or is manifest.sii / versions.sii), whatever version subfolder it sits in. Never writes."""

    def __init__(self, root: Path, allowed=None):
        self.root = root
        self.allowed = allowed or ALLOWED
        self.files = sorted(f for f in root.rglob("*") if f.is_file() and f.suffix.lower() not in (".scs", ".zip"))

    @staticmethod
    def game_path(rel: str) -> tuple[str, str]:
        """'v1_60/def/world/x.sii' -> ('v1_60', 'def/world/x.sii'); 'manifest.sii' -> ('', 'manifest.sii')."""
        parts = rel.split("/")
        low = [x.lower() for x in parts]
        if "def" in low[:-1]:
            i = low.index("def")
        else:
            i = len(parts) - 1
        return "/".join(parts[:i]), "/".join(parts[i:])

    def inventory(self) -> list[dict]:
        return [{"file": f.relative_to(self.root).as_posix(), "bytes": f.stat().st_size} for f in self.files]

    def candidates(self) -> list[tuple[str, str]]:
        """(relative path in the item folder, game path) of the allowed files."""
        out = []
        for f in self.files:
            rel = f.relative_to(self.root).as_posix()
            if match(self.game_path(rel)[1], self.allowed):
                out.append((rel, self.game_path(rel)[1]))
        return out

    def read(self, rel: str) -> bytes:
        return (self.root / rel).read_bytes()


def plain_sii(data: bytes) -> bool:
    """A plain-text SII file (starts with SiiNunit). Binary / encrypted SII ('ScsC', 'BSII') is never decoded."""
    head = data[:64].lstrip(b"\xef\xbb\xbf \t\r\n")
    return head.startswith(b"SiiNunit")


def plan(ats: Path, mods: Path, log: Path, workshop_ids, workshop_only: bool = False):
    """(label, archive path or Folder) to read, notes about what was not found, and loose-file inventories."""
    notes, out, inventories = [], [], {}
    if not workshop_only:
        if not (ats / "def.scs").is_file():
            notes.append(f"def.scs not found in {ats} - wrong --ats?")
        else:
            out.append(("def.scs", ats / "def.scs"))
        out += [(p.name, p) for p in sorted(ats.glob("dlc_*.scs"))]
        active = active_map_mods(log)
        if active is not None:
            notes.append(f"active mods in the log ({len(active)}): " + ", ".join(sorted(active)))
        if active is None:
            notes.append(f"no '[mods] Active' lines in {log} - map mods skipped (start the game once with your mods)")
        elif mods.is_dir():
            for p in sorted(mods.iterdir()):
                n = p.name.lower().replace("-", "_")
                if p.suffix.lower() in (".scs", ".zip") and p.stem.lower() in active and any(k in n for k in MAP_MODS):
                    out.append((f"mod_{p.name}", p))
        else:
            notes.append(f"mod folder {mods} not found")
    ws_root = ats.parent.parent / "workshop" / "content" / "270880"
    for wid in workshop_ids:
        d = ws_root / str(wid)
        if not d.is_dir():
            notes.append(f"Workshop {wid}: directory not found ({d}) - not subscribed / not downloaded?")
            continue
        files = sorted(d.rglob("*.scs")) + sorted(d.rglob("*.zip"))
        out += [(f"ws_{wid}/{f.relative_to(d).as_posix()}", f) for f in files]
        if workshop_only:
            folder = Folder(d, WS_ALLOWED)
            inventories[wid] = folder.inventory()
            if folder.files:
                out.append((f"ws_{wid}/files", folder))
        elif not files:
            notes.append(f"Workshop {wid}: no .scs / .zip under {d} (unpacked: read it in round 2, --workshop-only)")
    return out, notes, inventories


def run(ats: Path, mods: Path, log: Path, out_dir: Path, workshop_ids, list_only: bool,
        workshop_only: bool = False) -> dict:
    archives, notes, inventories = plan(ats, mods, log, workshop_ids, workshop_only)
    allowed = WS_ALLOWED if workshop_only else ALLOWED
    rep = {"when": datetime.now().isoformat(timespec="seconds"), "ats": str(ats), "out": str(out_dir),
           "mode": "workshop_only" if workshop_only else "game", "archives": [], "copied": [], "skipped": [],
           "notes": notes, "missing_topics": [], "inventory": inventories}
    total = 0
    topics_found = set()
    for label, src in archives:
        entry = {"archive": label, "path": str(src.root if isinstance(src, Folder) else src), "status": "ok", "matches": 0}
        rep["archives"].append(entry)
        try:
            if isinstance(src, Folder):
                arc, pairs = src, src.candidates()
            else:
                arc = Archive(src, allowed)
                pairs = [(n, n) for n in arc.candidates()]
        except Exception as e:  # noqa: BLE001 - report it, never force it
            entry["status"] = f"unreadable: {type(e).__name__}: {e}"
            continue
        entry["matches"] = len(pairs)
        for name, game_path in pairs:
            topics_found.add(match(game_path, allowed))
            if list_only:
                rep["copied"].append({"archive": label, "file": name, "bytes": None})
                continue
            try:
                data = arc.read(name)
            except Exception as e:  # noqa: BLE001
                rep["skipped"].append({"archive": label, "file": name, "why": f"{type(e).__name__}: {e}"})
                continue
            if data is None:
                continue
            if workshop_only and not plain_sii(data):
                rep["skipped"].append({"archive": label, "file": name,
                                       "why": "not plain-text SII (binary / encrypted) - not decoded"})
                continue
            if len(data) > MAX_FILE or total + len(data) > MAX_TOTAL:
                rep["skipped"].append({"archive": label, "file": name, "why": f"too large ({len(data)} bytes)"})
                continue
            dest = out_dir / label / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            total += len(data)
            rep["copied"].append({"archive": label, "file": name, "bytes": len(data)})
    rep["missing_topics"] = sorted({t for t, _ in allowed} - topics_found)
    rep["total_bytes"] = total
    if not list_only:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "REPORT.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        (out_dir / "REPORT.md").write_text(report_md(rep), encoding="utf-8")
    return rep


def report_md(rep: dict) -> str:
    lines = [f"# Game files extract - {rep['when']} ({rep.get('mode', 'game')})", "", f"Game: `{rep['ats']}`", "",
             "| Archive | Status | Matches |", "|---|---|---|"]
    lines += [f"| {a['archive']} | {a['status']} | {a['matches']} |" for a in rep["archives"]]
    lines += ["", f"Copied: {len(rep['copied'])} files, {rep['total_bytes']:,} bytes", ""]
    lines += [f"- `{c['archive']}/{c['file']}` ({c['bytes']} bytes)" for c in rep["copied"]]
    if rep["skipped"]:
        lines += ["", "Skipped:"] + [f"- `{s['archive']}/{s['file']}`: {s['why']}" for s in rep["skipped"]]
    if rep["missing_topics"]:
        lines += ["", "Nothing found for: " + ", ".join(rep["missing_topics"])]
    if rep["notes"]:
        lines += ["", "Notes:"] + [f"- {n}" for n in rep["notes"]]
    for wid, inv in (rep.get("inventory") or {}).items():
        lines += ["", f"## Workshop {wid}: every loose file (name and size only, {len(inv)} files)", ""]
        lines += [f"- `{f['file']}` ({f['bytes']} bytes)" for f in inv] or ["- (no loose files)"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ats", required=True, help="game folder (contains def.scs)")
    ap.add_argument("--mods", default=str(Path.home() / "Documents" / "American Truck Simulator" / "mod"))
    ap.add_argument("--log", default=str(Path.home() / "Documents" / "American Truck Simulator" / "game.log.txt"))
    ap.add_argument("--out", default=None, help="default: docs/research/game_files_1.60 (round 2: .../workshop_round2)")
    ap.add_argument("--workshop", nargs="*", default=None)
    ap.add_argument("--workshop-only", action="store_true",
                    help="round 2: only the --workshop items, packed and unpacked, with a file inventory")
    ap.add_argument("--list", action="store_true", help="only list what would be copied")
    a = ap.parse_args()
    if a.workshop_only and not a.workshop:
        ap.error("--workshop-only needs --workshop <id> ...")
    wids = a.workshop if a.workshop is not None else list(DEFAULT_WORKSHOP)
    out = Path(a.out) if a.out else ROOT / "docs" / "research" / "game_files_1.60" / ("workshop_round2" if a.workshop_only else "")
    rep = run(Path(a.ats), Path(a.mods), Path(a.log), out, wids, a.list, a.workshop_only)
    if a.list:
        for c in rep["copied"]:
            print(f"{c['archive']}: {c['file']}")
        for x in rep["archives"]:
            if x["status"] != "ok":
                print(f"!! {x['archive']}: {x['status']}")
        for n in rep["notes"]:
            print("note:", n)
        for wid, inv in rep["inventory"].items():
            print(f"Workshop {wid}: {len(inv)} loose files (names and sizes go into REPORT.md)")
        print("nothing found for:", ", ".join(rep["missing_topics"]) or "-")
    else:
        print(report_md(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
