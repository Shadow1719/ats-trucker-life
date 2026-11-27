"""Import ElevenLabs driver-voice batches: one MP3 holds many lines back to back, a CSV lists them in order.

    python tools/driver_voice/import_elevenlabs.py <folder with *.csv + *.mp3> [--out <data>/driver_voices/elevenlabs]
                                                   [--no-verify] [--model small.en]

CSV columns: filename,tags,line (a row "need_sleepy,," starts the group recorded in need_sleepy.mp3; rows without a
group header belong to the MP3 named after the CSV, e.g. think_out_loud_batch_01.mp3). For every MP3 the N lines are
cut at the N-1 longest pauses, trimmed, faded, saved as <out>/<name>_<n>.wav (mono 24 kHz) and checked with
faster-whisper against the text. manifest.json records text, tags, duration, what Whisper heard and the match score.
Nothing is overwritten unless --force. Lines that do not match (score < 0.6) are listed and kept out of the set.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 24000
FRAME = 0.02              # seconds per analysis frame
MIN_GAP = 0.25            # shortest pause that can separate two lines
PAD = 0.08                # silence kept before / after each line
FADE = 0.01


def decode(mp3: Path) -> np.ndarray:
    import miniaudio
    d = miniaudio.decode_file(str(mp3), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=RATE)
    return np.frombuffer(d.samples, dtype=np.float32).copy()


def split(audio: np.ndarray, n: int) -> list[tuple[int, int]]:
    """Cut ``audio`` into n voiced parts at the n-1 longest pauses."""
    hop = int(RATE * FRAME)
    frames = len(audio) // hop
    rms = np.sqrt(np.mean(audio[:frames * hop].reshape(frames, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    loud = np.percentile(db, 95)
    voiced = db > loud - 38
    # silent runs between voiced frames
    gaps, start = [], None
    first = int(np.argmax(voiced)); last = len(voiced) - int(np.argmax(voiced[::-1])) - 1
    for i in range(first, last + 1):
        if not voiced[i] and start is None:
            start = i
        elif voiced[i] and start is not None:
            if (i - start) * FRAME >= MIN_GAP:
                gaps.append((i - start, start, i))
            start = None
    if len(gaps) < n - 1:
        raise ValueError(f"only {len(gaps) + 1} parts found, {n} expected")
    cuts = sorted(gaps, reverse=True)[:n - 1]
    cuts.sort(key=lambda g: g[1])
    bounds, s = [], first
    for _length, g0, g1 in cuts:
        bounds.append((s, g0))
        s = g1
    bounds.append((s, last + 1))
    pad = int(PAD / FRAME)
    return [(max(0, a - pad) * hop, min(frames, b + pad) * hop) for a, b in bounds]


def for_whisper(x: np.ndarray) -> np.ndarray:
    """faster-whisper takes a numpy array as 16 kHz audio: resample (else its timestamps are off by RATE/16000)."""
    n = int(round(len(x) * 16000 / RATE))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def align_split(audio: np.ndarray, rows: list[dict], model) -> list[tuple[int, int]]:
    """Cut by the words: Whisper word timestamps of the whole file, aligned to the expected text in order.
    Robust against long pauses inside a sentence (where split() would cut wrongly)."""
    segs, _ = model.transcribe(for_whisper(audio), language="en", word_timestamps=True, beam_size=1, vad_filter=False)
    heard = [(w.word, w.start, w.end) for s in segs for w in (s.words or [])]
    hw = [norm(w)[0] if norm(w) else "" for w, _, _ in heard]
    target, owner = [], []
    for i, r in enumerate(rows):
        for w in norm(r["text"]):
            target.append(w); owner.append(i)
    pos = [None] * len(target)                       # target word -> heard word index
    for a, b, size in difflib.SequenceMatcher(None, target, hw, autojunk=False).get_matching_blocks():
        for k in range(size):
            pos[a + k] = b + k
    first = {}; last = {}
    for t, i in enumerate(owner):
        if pos[t] is not None:
            first.setdefault(i, pos[t]); last[i] = pos[t]
    if len(first) != len(rows):
        raise ValueError(f"alignment found {len(first)} of {len(rows)} lines")
    bounds = []
    for i in range(len(rows)):
        start = heard[first[i]][1]
        end = heard[last[i]][2]
        prev_end = heard[last[i - 1]][2] if i else 0.0
        next_start = heard[first[i + 1]][1] if i + 1 < len(rows) else len(audio) / RATE
        s = max(prev_end, start - PAD) if i else max(0.0, start - PAD)
        e = min(next_start, end + 0.35)              # a breath / trailing tag after the last word
        bounds.append((int(s * RATE), int(e * RATE)))
    return bounds


def save(path: Path, x: np.ndarray) -> None:
    f = int(RATE * FADE)
    x = x.copy()
    if len(x) > 2 * f:
        x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm.tobytes())


def norm(t: str) -> list[str]:
    t = re.sub(r"\[[^\]]*\]", " ", t.lower())
    return re.findall(r"[a-z0-9']+", t)


def score(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def read_groups(csv_path: Path) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    current = csv_path.stem
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            fn = (row.get("filename") or "").strip()
            if not fn:
                continue
            if not row.get("line") and not row.get("tags") and not fn.lower().endswith(".mp3"):
                current = fn                                  # group header: the MP3 of the following rows
                continue
            m = re.fullmatch(r"(.+?)_(\d+)(?:\.mp3)?", fn, re.I)       # GPT also writes need_hungry_1
            cb = current.lower().startswith("driver_cb")          # the driver's CB lines: named by asset id
            if not m and not (cb and fn.lower().endswith(".mp3")):
                continue
            groups.setdefault(current, []).append({"file": fn, "name": fn[:-4] if cb else m.group(1),
                                                   "n": None if cb else int(m.group(2)),
                                                   "sub": "cb" if cb else "", "tags": row.get("tags") or "",
                                                   "text": (row.get("line") or "").strip()})
    return groups


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--model", default="small.en")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", nargs="*", help="only these groups / MP3 names, e.g. think_out_loud_batch_01")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    man_path = out / "manifest.json"
    manifest = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {}
    model = None
    if not a.no_verify:
        from faster_whisper import WhisperModel
        model = WhisperModel(a.model, device="cpu", compute_type="int8")
    bad = []
    for folder in map(Path, a.folder):
        for csv_path in sorted(folder.glob("*.csv")):
            for mp3_name, rows in read_groups(csv_path).items():
                if a.only and mp3_name not in a.only:
                    continue
                mp3 = folder / f"{mp3_name}.mp3"
                if mp3.is_file():
                    audio = decode(mp3)
                    try:
                        parts = split(audio, len(rows))
                    except ValueError as exc:
                        print(f"!! {mp3.name}: {exc}")
                        bad += [(f"{r['name']}_{r['n']}", "split failed") for r in rows]
                        continue
                    work = [(row, audio, s, e) for row, (s, e) in zip(rows, parts)]
                else:                                   # one file per line (e.g. generated one by one)
                    singles = [(row, folder / row["file"]) for row in rows if (folder / row["file"]).is_file()]
                    if not singles:
                        print(f"!! {mp3.name} missing and no single files ({len(rows)} lines in {csv_path.name})")
                        continue
                    work = []
                    for row, f in singles:
                        x = decode(f)
                        s, e = split(x, 1)[0]
                        work.append((row, x, s, e))
                def check(items):
                    res = []
                    for row, audio_, s, e in items:
                        heard, sc = "", None
                        if model is not None:
                            segs, _ = model.transcribe(for_whisper(audio_[s:e]), language="en", beam_size=1,
                                                       vad_filter=False)
                            heard = " ".join(x.text.strip() for x in segs)
                            sc = round(score(row["text"], heard), 2)
                        res.append((row, audio_, s, e, heard, sc))
                    return res

                results = check(work)
                misses = sum(1 for r in results if r[5] is not None and r[5] < 0.6)
                if model is not None and mp3.is_file() and misses >= 3:      # pauses inside sentences: cut by words
                    print(f".. {mp3.name}: {misses} mismatches after pause cutting, aligning by words")
                    try:
                        aligned = check([(row, audio, s, e) for row, (s, e) in zip(rows, align_split(audio, rows, model))])
                        if sum(1 for r in aligned if r[5] < 0.6) < misses:
                            results = aligned
                    except ValueError as exc:
                        print(f"!! {mp3.name}: alignment failed ({exc})")
                for row, audio, s, e, heard, sc in results:
                    key = row["name"] if row["n"] is None else f"{row['name']}_{row['n']}"
                    (out / row["sub"]).mkdir(exist_ok=True)
                    wav = out / row["sub"] / f"{key}.wav"
                    clip = audio[s:e]
                    ok = sc is None or sc >= 0.6
                    if ok and (a.force or not wav.is_file()):
                        save(wav, clip)
                    elif not ok and wav.is_file() and a.force:
                        wav.unlink()
                    manifest[key] = {"text": row["text"], "tags": row["tags"], "source": mp3.name,
                                     "seconds": round((e - s) / RATE, 2), "heard": heard, "score": sc, "ok": ok}
                    flag = "" if ok else "   <-- MISMATCH"
                    print(f"{key:28} {(e - s) / RATE:5.1f}s {sc if sc is not None else '-':>5} {row['text'][:60]}{flag}")
                    if not ok:
                        bad.append((key, f"heard: {heard[:80]}"))
    man_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{sum(1 for v in manifest.values() if v['ok'])} lines ok, {len(bad)} not used")
    for k, why in bad:
        print("  not used:", k, why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
