"""Copy the project's living docs to the NAS at every publish (the maintainer: CHANGELOG + ROADMAP every update; 2026-11-07
the work journal rule adds STATE, DECISIONS, the day journals and the addon cards - docs/journal/README.md).

    python tools/deploy/docs_to_nas.py

Never fails a ship: a NAS that is not reachable is reported and skipped."""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAS = Path(r"\\192.0.2.1\AI\trucker-life")
FILES = {                                   # source (repo) -> target (NAS)
    "CHANGELOG.md": "CHANGELOG.md",
    "ROADMAP.md": "ROADMAP.md",
    "docs/STATE.md": "docs/STATE.md",
    "docs/DECISIONS.md": "docs/DECISIONS.md",
    "docs/RULES.md": "docs/RULES.md",
}
DESKTOP = Path(r"C:\Users\Administrator\Desktop\Trucker Life")   # the rules where the maintainer sees them on a source checkout


def copy_all(nas: Path = NAS) -> list[str]:
    done = []
    try:
        for src, dst in FILES.items():
            if (ROOT / src).is_file():
                (nas / dst).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / src, nas / dst)
                done.append(dst)
        for sub in ("journal", "addons"):                 # day journals + the addon cards
            jr = ROOT / "docs" / sub
            if not jr.is_dir():
                continue
            for f in sorted(jr.rglob("*.md")):
                t = nas / "docs" / sub / f.relative_to(jr)
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, t)
                done.append(str(t.relative_to(nas)))
    except OSError as e:
        print(f"NAS copy failed: {e}")
    try:                                                  # 2026-11-07: "un document fizic si pe sandbox si pe nas"
        if DESKTOP.is_dir():
            shutil.copy2(ROOT / "docs" / "RULES.md", DESKTOP / "RULES.md")
            done.append("Desktop/RULES.md")
    except OSError as e:
        print(f"Desktop copy failed: {e}")
    return done


if __name__ == "__main__":
    print(f"docs to NAS: {len(copy_all())} files")
