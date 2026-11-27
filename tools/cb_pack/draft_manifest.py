"""Draft a CB voice-pack manifest from loose audio files (e.g. ElevenLabs MP3s with no manifest).

    python tools/cb_pack/draft_manifest.py <folder with .mp3/.wav> [pack_id]

Transcribes every clip locally (faster-whisper, model small.en; MP3 decoded by miniaudio),
flags exact duplicates, estimates each voice's pitch, and writes <folder>/manifest.draft.json
with one single-line conversation per clip. Group the lines into conversations, give the
speakers handles and set topic / when / event by hand (or ask Claude), then save it as
manifest.json inside <data>/cb_packs/<pack>/.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path


def _pitch(a, sr=16000):
    import numpy as np
    fr, hop, f0 = int(0.04 * sr), int(0.01 * sr), []
    for i in range(0, len(a) - fr, hop):
        x = a[i:i + fr] * np.hanning(fr)
        if np.sqrt((x ** 2).mean()) < 0.03:
            continue
        ac = np.correlate(x, x, "full")[fr - 1:]
        lo, hi = sr // 350, sr // 70
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.4 * ac[0]:
            f0.append(sr / k)
    return round(float(np.median(f0))) if f0 else None


def main() -> int:
    import miniaudio
    import numpy as np
    from faster_whisper import WhisperModel
    folder = Path(sys.argv[1])
    pack_id = sys.argv[2] if len(sys.argv) > 2 else f"gpt-{folder.name}-{date.today():%Y%m%d}"
    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    seen, convs = {}, []
    for f in sorted(p for p in folder.iterdir() if p.suffix.lower() in (".mp3", ".wav")):
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        if digest in seen:
            print(f"{f.name}: duplicate of {seen[digest]}, skipped")
            continue
        seen[digest] = f.name
        d = miniaudio.decode_file(str(f), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=16000)
        a = np.asarray(d.samples, dtype=np.float32)
        segs, _ = model.transcribe(a, beam_size=5)
        text = " ".join(s.text.strip() for s in segs)
        pitch = _pitch(a)
        print(f"{f.name}: {len(a) / 16000:.1f}s, ~{pitch} Hz: {text}")
        convs.append({"id": f.stem, "topic": "smalltalk", "turns": [
            {"speaker": f"voice_{pitch}hz", "file": f.name, "text": text}]})
    out = folder / "manifest.draft.json"
    out.write_text(json.dumps({"pack_id": pack_id, "source": "chatgpt-elevenlabs", "format": 1,
                               "created": f"{date.today()}", "conversations": convs}, indent=2), encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
