"""2026-11-05 (the maintainer: "a quick script to copy all the settings from the test profile to a new one"): the keys, the game
settings (graphics, gameplay - config_local.cfg / the profile's cfg) and the Mod Manager order of one ATS profile copied
onto another - the same code as the app's "New profile" card (companion/profile_config.py), with a backup of every file
it changes. Money, level, garages and trucks are the save's - never touched.

    python tools/profile_copy.py                 # lists the profiles, asks which one to copy from and to
    python tools/profile_copy.py --from 2 --to 1 # by the numbers of the list

ATS must be closed (it rewrites the profile when it exits). The mods come along only when the profile is readable as
text (g_save_format "2"); otherwise the keys and settings are copied and the mods are said to be left out."""
from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from companion import profile_config as pc  # noqa: E402
from companion.updater import ats_running  # noqa: E402


def ats_dirs() -> list[Path]:
    """Documents\\American Truck Simulator, plus Steam Cloud's own copy (userdata/<id>/270880/remote)."""
    out = [Path.home() / "Documents" / "American Truck Simulator"]
    for steam in (Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")):
        out += sorted((steam / "userdata").glob("*/270880/remote"))
    return [d for d in out if d.is_dir()]


def all_profiles() -> list[dict]:
    rows = []
    for d in ats_dirs():
        rows += pc.profiles(d)
    return sorted(rows, key=lambda r: r["mtime"], reverse=True)


def show(rows: list[dict]) -> None:
    for i, r in enumerate(rows, 1):
        when = datetime.fromtimestamp(r["mtime"]).strftime("%Y-%m-%d %H:%M")
        kind = "Steam Cloud" if r["cloud"] else "local"
        mods = "mods: not readable" if r["mods"] is None else f"{r['mods']} mods"
        print(f"  {i:>2}. {r['name']:<24} last played {when}  ({kind}, {mods}, {r['saves']} saves)")


def pick(rows: list[dict], text: str, given: int | None) -> dict:
    if given is None:
        given = int(input(text).strip())
    if not 1 <= given <= len(rows):
        raise SystemExit(f"no profile number {given}")
    return rows[given - 1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Copy an ATS profile's keys, settings and mod order to another profile")
    ap.add_argument("--from", dest="src", type=int)
    ap.add_argument("--to", dest="dst", type=int)
    a = ap.parse_args(argv)
    if ats_running():
        raise SystemExit("Close American Truck Simulator first (it rewrites the profile when it exits).")
    rows = all_profiles()
    if len(rows) < 2:
        raise SystemExit("Fewer than two profiles found - make the new one in game first, play it once, then exit.")
    print("ATS profiles (newest played first):")
    show(rows)
    src = pick(rows, "Copy FROM profile number: ", a.src)
    dst = pick(rows, "Copy TO profile number: ", a.dst)
    if src["path"] == dst["path"]:
        raise SystemExit("The same profile twice - nothing to do.")
    if a.src is None or a.dst is None:
        ok = input(f"Copy keys + settings + mod order from '{src['name']}' to '{dst['name']}'? [y/N] ").strip().lower()
        if ok not in ("y", "yes", "d", "da"):
            print("Nothing changed.")
            return 0
    with tempfile.TemporaryDirectory() as tmp:
        s = pc.save_template(Path(src["path"]), Path(tmp))
        r = pc.apply_template(Path(tmp), Path(dst["path"]))
    print(f"Done: {len(r['keys'])} key files, {len(r['cfg'])} settings files copied from '{s['from']}' to '{dst['name']}'.")
    print("Mod order: " + ("not copied (the profile is not readable as text - g_save_format \"2\" needed)"
                           if r["mods"] is None else f"{r['mods']} mods, in the same order"))
    print(f"Backups of the files that changed: {len(r['backups'])} (next to them, *.bak-<time>).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
