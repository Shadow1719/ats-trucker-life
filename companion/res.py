"""0.80.0 (the split audit, the maintainer 2026-11-07: "no door / belt / step sounds any more"): where the app's own files are.

A module compiled into an addon lives in that addon's folder (addons/<id>/companion/), while the sounds, the icons and
the data the Framework ships are next to the Framework (companion/assets, companion/data). Looking "next to myself"
(Path(__file__).parent / "assets" / ...) found nothing for an addon - the steps, the cab door, the belt went silent.
find: the first folder that has it - the Framework's own companion/ first, then every checked addon folder
(feature_addons.FINDER) - else the Framework's path (as before: the caller sees it missing). In the dev app (from
source) there is one folder, the source, as always."""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent


def roots() -> list[Path]:
    out = [HERE]
    try:
        from .feature_addons import FINDER
        out += [Path(d) for d in FINDER.dirs if Path(d) not in out]
    except Exception:  # noqa: BLE001 - no addon finder (a tool, a test): the Framework's folder only
        pass
    return out


def dirs(*parts) -> list[Path]:
    """2026-11-08 (the maintainer: "verificatul rotilor nu mai are sunet"): every folder that has this path. A folder can be split
    between packages (assets/needs: the Framework's radio sounds, Mechanical's thumps): find stops at the first."""
    out = [r / Path(*parts) for r in roots() if (r / Path(*parts)).exists()]
    return out or [HERE / Path(*parts)]


def find(*parts) -> Path:
    rel = Path(*parts)
    for r in roots():
        p = r / rel
        if p.exists():
            return p
    return HERE / rel
