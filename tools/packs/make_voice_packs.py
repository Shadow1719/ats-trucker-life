"""2026-11-08 (the maintainer's test: no reports on the CB, no police voice, no portraits): the content the app's data folder needs,
as data packs for the test channel (never the public one). Read only from its sources:
    python tools/packs/make_voice_packs.py [--out C:/ade/packs]
cb_lines            cb_library/lines_app.csv      the driver's CB reports
driver_voices       driver_voices/elevenlabs/**   the driver's voice (old_needs left out)
knock_audio         the scene lines' recordings (the NAS, out/raw, dry)
portraits           portraits/*.png
"""
from __future__ import annotations

import argparse
import json
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ["LOCALAPPDATA"]) / "ATSDriverExpenses"
RAW = Path(r"\\192.0.2.1\AI\cb\out\raw")


def pack(out: Path, name: str, files: dict) -> None:
    dst = out / f"{name}.datapack.zip"
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_STORED) as z:
        for arc, src in sorted(files.items()):
            z.write(src, arc)
    print(f"{dst.name}: {len(files)} files, {dst.stat().st_size / 1e6:.0f} MB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="C:/ade/packs")
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    pack(out, "cb_lines", {"cb_library/lines_app.csv": DATA / "cb_library" / "lines_app.csv"})
    voices = DATA / "driver_voices" / "elevenlabs"
    pack(out, "driver_voices", {f"driver_voices/elevenlabs/{p.relative_to(voices).as_posix()}": p for p in voices.rglob("*")
                                if p.is_file() and "old_needs" not in p.parts})
    knock = {}
    for name in ("scene_lines.jsonl", "lines.jsonl"):
        for line in (ROOT / "companion" / "data" / "knockers" / name).read_text(encoding="utf-8").splitlines():
            lid = json.loads(line).get("id") if line.strip() else None
            if lid and (RAW / f"{lid}.wav").is_file():
                knock[f"knock_audio/{lid}.wav"] = RAW / f"{lid}.wav"
    pack(out, "knock_audio", knock)
    pics = DATA / "portraits"
    pack(out, "portraits", {f"portraits/{p.name}": p for p in pics.glob("*.png")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
