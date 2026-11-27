"""2026-11-07 (LAB) - the maintainer 2026-11-06: "I do not want to drop our blowout - I like the tilted truck AND the shredded
texture; nothing is dropped, they work together" + "lower the grip with the wear".

Our flats (flat_tyre.py / flat_ui.py) decide when and which wheel, tilt the truck, make the sound, the pull and the
drag. Tyre wear (Rhaiderr, MIT) draws the shredded tread - in OUR fork of it (C:/ade/forks/tire-wear, branch
trucker-life), which takes requests from outside:
    Documents\\<game>\\TireWear\\tl_tyre_request.txt   "blow truck 3" / "new trailer 1" (one per line)
    Documents\\<game>\\TireWear\\tl_caps.txt           "tyre_request 1" - written by the fork at start
With the sync on, its own random blowouts and its own effect are off in its INI ([blowout] enabled = 0,
[effect] enabled = 0) and it tells the player nothing itself ([trucker_life] external = 1): one source decides.

Also the Truck dirt fork's capability (wash_request) is read here (same file name, its own folder) - truck_wash.py.
The original plugins never write tl_caps.txt, so nothing is asked of a build that cannot answer."""
from __future__ import annotations

import os
from pathlib import Path

GAME_DIR = {"ats": "American Truck Simulator", "ets2": "Euro Truck Simulator 2"}
TYRE_INI = "ets2_tire_wear.ini"
SYNC_ON = {("blowout", "enabled"): "0", ("effect", "enabled"): "0", ("trucker_life", "external"): "1"}
SYNC_OFF = {("blowout", "enabled"): "1", ("effect", "enabled"): "1", ("trucker_life", "external"): "0"}
WEAR_FREE = 0.30                    # below this wheel wear the flat chance is the card's own
WEAR_MAX_X = 4.0                    # at 100 % wear: x4 the card's chance


def game_dir(game: str = "ats", documents: Path | None = None) -> Path:
    docs = documents or Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents"
    return Path(docs) / GAME_DIR.get(game, GAME_DIR["ats"])


_CAPS: dict = {}                    # folder -> (monotonic time, caps): read again after CAPS_TTL seconds
CAPS_TTL = 30.0


def caps(folder: Path) -> set[str]:
    """The fork's capabilities ("tyre_request", "wash_request"); empty = the original plugin or none at all."""
    import time
    key, now = str(folder), time.monotonic()
    hit = _CAPS.get(key)
    if hit is not None and now - hit[0] < CAPS_TTL:
        return hit[1]
    out = _read_caps(folder)
    _CAPS[key] = (now, out)
    return out


_LEVELS: dict = {}


def caps_level(folder: Path, name: str) -> int:
    """2026-11-10: the level of one ability in tl_caps.txt (0 = not there)."""
    return _LEVELS.get((str(folder), name), 0) if name in caps(folder) else 0


def _read_caps(folder: Path) -> set[str]:
    out = set()
    try:
        for line in (Path(folder) / "tl_caps.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            f = line.split()
            # 2026-11-10: a level > 1 is a newer form of the same ability (wash_request 3 = partial + trailer-only)
            if len(f) >= 2 and f[1].isdigit() and int(f[1]) >= 1:
                out.add(f[0])
                _LEVELS[(str(folder), f[0])] = int(f[1])
    except OSError:
        pass
    return out


def request(folder: Path, action: str, unit: str, wheel: int) -> bool:
    """Ask the fork: action "blow" / "new", unit "truck" / "trailer", wheel = the telemetry index. Appended."""
    if action not in ("blow", "new") or unit not in ("truck", "trailer") or not isinstance(wheel, int) or wheel < 0:
        return False
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        with open(Path(folder) / "tl_tyre_request.txt", "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{action} {unit} {wheel}\n")
        return True
    except OSError:
        return False


def ini_path(plugins_dir: Path | None, folder: Path, name: str = TYRE_INI) -> Path:
    """The INI the plugin reads: next to its DLL when there (the release zip puts it there), else its own folder."""
    if plugins_dir is not None and (Path(plugins_dir) / name).is_file():
        return Path(plugins_dir) / name
    return Path(folder) / name


def ini_set(path: Path, values: dict) -> bool:
    """Set {(section, key): value} in an INI, keeping every other line (comments, order) as it is. Returns True when
    the file changed. A missing section / key is added."""
    try:
        text = ""
        if Path(path).is_file():
            with open(path, encoding="utf-8", errors="replace", newline="") as f:   # its own line ends kept
                text = f.read()
    except OSError:
        return False
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    todo = dict(values)
    section, out, changed = None, [], False

    def flush(sec):
        nonlocal changed
        for (s, k), v in list(todo.items()):
            if s.lower() == (sec or "").lower():
                out.append(f"{k} = {v}")
                del todo[(s, k)]
                changed = True

    for line in lines:
        st = line.strip()
        if st.startswith("[") and st.endswith("]"):
            flush(section)
            section = st[1:-1].strip()
            out.append(line)
            continue
        if section is not None and "=" in st and not st.startswith((";", "#")):
            k = st.split("=", 1)[0].strip()
            hit = next(((s, kk) for (s, kk) in todo if s.lower() == section.lower() and kk.lower() == k.lower()), None)
            if hit is not None:
                v = todo.pop(hit)
                if st.split("=", 1)[1].strip() != str(v):
                    line, changed = f"{k} = {v}", True
        out.append(line)
    flush(section)
    for s in dict.fromkeys(s for s, _k in todo):
        out.append(f"[{s}]")
        flush(s)
    if not changed:
        return False
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(nl.join(out) + nl, encoding="utf-8", newline="")
        return True
    except OSError:
        return False


def flat_factor(wear) -> float:
    """x the card's flat chance from the tyres' game wear (0..1): 1 up to 30 %, then up to x4 at 100 %."""
    if not isinstance(wear, (int, float)) or wear <= WEAR_FREE:
        return 1.0
    w = min(1.0, (float(wear) - WEAR_FREE) / (1.0 - WEAR_FREE))
    return 1.0 + (WEAR_MAX_X - 1.0) * w * w
