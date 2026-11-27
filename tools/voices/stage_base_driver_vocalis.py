"""Stage the Base driver lines for Vocalis on the NAS, in its inbox format (like pending_knockers):
two speakers, a man and a woman, each voicing every line of companion/data/base_driver_lines.json.

    python tools/voices/stage_base_driver_vocalis.py [--out \\\\192.0.2.1\\AI\\cb\\pending_base_driver]

Line ids are <speaker>__<pack id> (e.g. BASE_DRV_101__need_hungry_3), so the app maps a Vocalis take back to the
ElevenLabs line it stands in for. Dry voice (no CB effect): the driver speaks in the cab.
Speakers: BASE_DRV_101 = the man, BASE_DRV_102 = the woman. 2026-11-01: they were BASE_DRV_M / _F, but Vocalis seeds
the voice design with int(id[-3:]) - every id must end in 3 digits ("invalid literal for int(): 'V_M'").
"""
import argparse
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINES = ROOT / "companion" / "data" / "base_driver_lines.json"
REF = ("Alright, that's the load signed for. Fuel's fine, coffee's not great, but it'll do. Road looks clear for the "
       "next couple hours, so I'll keep it steady and find a decent spot to park before it gets dark. Long day, but "
       "a good one. Let's see what the night brings.")
SPEAKERS = [
    {"id": "BASE_DRV_101", "name": "Driver (male)", "gender": "m", "age": 45,
     "voice": {"prompt": "A man in his mid forties with a warm, medium-low voice. Neutral American accent. He talks "
                         "to himself in the cab: relaxed, conversational, a little dry, natural pauses, never "
                         "theatrical.", "reference_text": REF, "pitch": "medium-low", "pace": "steady",
               "energy": "medium", "texture": "warm", "accent": "neutral American", "accent_strength": 0}},
    {"id": "BASE_DRV_102", "name": "Driver (female)", "gender": "f", "age": 41,
     "voice": {"prompt": "A woman in her early forties with a warm, clear, slightly low voice. Neutral American accent. "
                         "She talks to herself in the cab: relaxed, conversational, dry humour, natural pauses, never "
                         "theatrical.", "reference_text": REF, "pitch": "medium", "pace": "steady",
               "energy": "medium", "texture": "warm", "accent": "neutral American", "accent_strength": 0}},
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"\\192.0.2.1\AI\cb\pending_base_driver")
    out = Path(ap.parse_args().out)
    lines = json.loads(LINES.read_text(encoding="utf-8"))["lines"]
    (out / "lines").mkdir(parents=True, exist_ok=True)
    with open(out / "characters.jsonl", "w", encoding="utf-8") as f:
        for sp in SPEAKERS:
            f.write(json.dumps({**sp, "handle": "", "archetype": "driver", "rig": {}}, ensure_ascii=False) + "\n")
    for sp in SPEAKERS:
        with open(out / "lines" / f"{sp['id']}.jsonl", "w", encoding="utf-8") as f:
            for ln in lines:
                f.write(json.dumps({"id": f"{sp['id']}__{ln['id']}", "char": sp["id"], "text": ln["text"],
                                    "category": ln["category"], "tags": ln["tags"], "time": ["any"]},
                                   ensure_ascii=False) + "\n")
    (out / "README.md").write_text(f"""# Base driver voice - waiting for Vocalis (staged {date.today()} by Claude)

the maintainer 2026-10-31: the ElevenLabs driver voice becomes premium; the free Base gets ~10 % of the driver lines
re-voiced locally with Vocalis, a man and a woman. {len(lines)} lines x 2 speakers (BASE_DRV_101 man, BASE_DRV_102 woman), picked by
tools/voices/pick_base_driver_lines.py (every situation keeps at least one line).

NOT in inbox/ yet. To run: back up inbox/characters.jsonl, APPEND characters.jsonl, copy lines/ into inbox/lines,
then in the Vocalis dashboard run Voices + Lines with "Only characters" = BASE_DRV_101, BASE_DRV_102.
DRY voice (out/raw), no CB effect. File names <line id>.wav, e.g. BASE_DRV_101__need_hungry_3.wav.
""", encoding="utf-8")
    print(f"staged {len(lines)} lines x {len(SPEAKERS)} speakers in {out}")


if __name__ == "__main__":
    main()
