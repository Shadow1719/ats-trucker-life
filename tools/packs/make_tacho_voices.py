"""0.74.14: the tacho voices data pack from Vocalis (CHAR_253 "Tachograph", CHAR_254 "Navigator").

Reads the line metadata (<inbox>/lines/CHAR_25x.jsonl: tacho_event, tacho_value) and the clean renders
(<out>/raw/<line id>.wav) and writes tacho_voices/<voice>/tacho_<event>[_<value>]_<take>.wav into a .datapack.zip
(installed once into the app's data folder, like the driver voices).

    py -3 tools/packs/make_tacho_voices.py --out C:/ade/tacho_voices-v1.datapack.zip
"""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import defaultdict
from pathlib import Path

VOICES = {"CHAR_253": "tachograph", "CHAR_254": "navigator"}
VALUED = {"drive_left", "day_driven", "speed_limit", "time"}      # the value is part of the name


def name(event: str, value) -> str:
    return f"tacho_{event}_{int(value)}" if event in VALUED else f"tacho_{event}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inbox", default="//192.0.2.1/AI/cb/inbox")
    ap.add_argument("--raw", default="//192.0.2.1/AI/cb/out/raw")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n, missing = 0, []
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        for char, voice in VOICES.items():
            takes: dict[str, int] = defaultdict(int)
            for line in Path(a.inbox, "lines", f"{char}.jsonl").read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                d = json.loads(line)
                wav = Path(a.raw, f"{d['id']}.wav")
                if not wav.is_file():
                    missing.append(d["id"])
                    continue
                base = name(d["tacho_event"], d.get("tacho_value") or 0)
                takes[base] += 1
                z.write(wav, f"tacho_voices/{voice}/{base}_{takes[base]}.wav")
                n += 1
            z.writestr(f"tacho_voices/{voice}/CREDITS.txt",
                       f"Trucker Life tacho voice '{voice}' ({char}), generated with Vocalis for Trucker Life.\n"
                       "The set of announcements follows the events of Simple Tachograph by Knox_xss.\n")
    print(f"{n} clips -> {a.out}" + (f"; missing: {', '.join(missing[:10])}{'...' if len(missing) > 10 else ''}" if missing else ""))
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
