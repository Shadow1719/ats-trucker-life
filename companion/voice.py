"""Voice announcements for the native tachograph, from WAV files the user supplies.

The app ships no sounds. The user drops ``.wav`` files into
``<data>/sounds``; the default names match the ones the "Simple Tachograph" used,
so its sound folder can be copied over unchanged. ``sound_map.json`` (written on
first run, editable) maps each event to the file names played in sequence.
Missing files are skipped silently; speeding falls back to the bundled chime
(or the Windows beep, if the chime is switched off in Settings).

``TachoVoice`` is pure logic: fed the tachograph status and speed data once per
tick, it returns the announcements to play. ``Announcer`` plays them on a
background thread, one sequence at a time.
"""
from __future__ import annotations

import json
import queue
import sys
import threading
import time
from pathlib import Path

DRIVE_LEFT_STEPS = (120, 90, 60, 40, 20, 10, 0, -30)     # minutes of driving left (negative = over)
DAY_DRIVEN_STEPS = (240, 541, 601)                      # minutes driven today

DEFAULT_MAP = {
    "speeding": ["speed_warning"],
    "speed_limit": ["sound_speed", "sound_speed_{limit}"],
    "drive_left": ["sound_tacho", "sound_tacho_{minutes}"],
    "day_driven": ["sound_driving_{minutes}"],
    "rest_done": ["sound_reset"],
    "hotkey": ["sound_time_remains", "{left}"],
    "end_of_shift": ["sound_time_endofshift"],
    "end_of_week": ["sound_time_endofweek"],
    "info": ["sound_time_remains", "{day_left}", "sound_time_fulldaydt"],
}
# 0.74.14: our own tacho voices (Vocalis CHAR_253 "Tachograph" m / CHAR_254 "Navigator" f, the tacho_voices data
# pack): whole sentences per event ("In two hours, your driving time ends."), 2-3 takes each, durations as one phrase
# ("one hour twenty minutes." -> the nearest recorded value). Files: <pack>/tacho_<event>[_<value>]_<n>.wav
PACK_MAP = {
    "speeding": ["tacho_speeding"],
    "speed_limit": ["tacho_speed_limit_{limit}"],
    "drive_left": ["tacho_drive_left_{minutes}"],
    "day_driven": ["tacho_day_driven_{minutes}"],
    "rest_done": ["tacho_rest_done"],
    "hotkey": ["{left}"],
    "end_of_shift": ["tacho_end_of_shift"],
    "end_of_week": ["tacho_end_of_week"],
    "info": ["tacho_intro_day_left", "{day_left}", "tacho_intro_week_left", "{week_left}"],
}
TIME_VALUES = tuple(range(5, 60, 5)) + tuple(range(60, 901, 10)) + tuple(range(960, 5401, 60))
TACHO_VOICES = ("tachograph", "navigator")


def pack_minutes(minutes, intro: str | None = None) -> list[str]:
    """[intro?, tacho_time_<the nearest recorded duration>]; over the limit -> the "exceeded by" intro."""
    m = int(round(minutes or 0))
    lead = "tacho_intro_over" if (intro == "tacho_intro_drive_left" and m < 0) else intro
    v = min(TIME_VALUES, key=lambda t: abs(t - abs(m)))
    return ([lead] if lead else []) + [f"tacho_time_{v}"]


_DAY_FIRST = ["sound_time_fulldaydt", "sound_time_remains", "{day_left}"]
_OLD_INFO = ["sound_info", "sound_time_fulldaydt", "sound_time_remains", "{day_left}",
             "sound_time_oneweekdt", "sound_time_remains", "{week_left}",
             "sound_time_twoweeksdt", "sound_time_remains", "{two_left}"]

README = """ATS Trucker Life - your own tachograph sounds

The app speaks the tachograph with its own voices (Settings > Tachograph). To use your own .wav files instead, put
them here: the default names are the ones "Simple Tachograph" uses, so its .wav files can be copied in as they are.

Events (see sound_map.json, which you may edit):
  speeding      over the speed limit                         -> speed_warning
  speed_limit   the speed limit changes (N = the limit)      -> sound_speed, sound_speed_N
  drive_left    N minutes of driving left (120,90,60,40,20,10,0,-30) -> sound_tacho, sound_tacho_N
  day_driven    N minutes driven today (240, 541, 601)       -> sound_driving_N
  rest_done     the rest is over, the clocks are reset       -> sound_reset
  end_of_shift  the shift is over                            -> sound_time_endofshift
  end_of_week   the week is over                             -> sound_time_endofweek
  hotkey        the global key (default `): driving time left -> sound_time_remains + hours / minutes
  info          the "Tell the times" button: day / week / two weeks left
                a time is spoken as sound_time_hH + sound_time_mM (and sound_time_minus when negative)

Missing files are skipped. Over the limit without a file, the Windows sound plays.
"""


def speak_minutes(minutes) -> list[str]:
    """``sound_time_minus``? + ``sound_time_h<H>`` + ``sound_time_m<M>`` (zero parts omitted)."""
    m = int(round(minutes or 0))
    out = ["sound_time_minus"] if m < 0 else []
    m = abs(m)
    h, mm = divmod(m, 60)
    if h:
        out.append(f"sound_time_h{h}")
    if mm or not h:
        out.append(f"sound_time_m{mm}" if mm else "sound_time_m0")
    return out


def expand(template: list[str], **values) -> list[str]:
    out: list[str] = []
    for item in template:
        if item.startswith("{") and item.endswith("}") and isinstance(values.get(item[1:-1]), list):
            out.extend(values[item[1:-1]])
        else:
            out.append(item.format(**{k: v for k, v in values.items() if not isinstance(v, list)}))
    return out


class TachoVoice:
    """Turns successive tachograph states into announcement event names."""

    def __init__(self, sound_map: dict | None = None, pack: bool = False):
        self.pack = pack                    # 0.74.14: our recorded tacho voice (PACK_MAP) instead of the user's files
        self.map = dict(PACK_MAP) if pack else {**DEFAULT_MAP, **(sound_map or {})}
        self.prev: dict | None = None
        self.prev_limit = None
        self.prev_speeding = False
        self.day_over = False               # 0.74.25.85: the last tick ended the working day (see tick)

    def tick(self, status: dict, speeding: bool, limit_display: int | None, shift_length: int,
             week_length: int) -> list[list[str]]:
        out: list[list[str]] = []
        self.day_over = False
        if speeding and not self.prev_speeding:
            out.append(list(self.map["speeding"]))
        self.prev_speeding = speeding
        if limit_display and limit_display != self.prev_limit and self.prev_limit is not None:
            out.append(expand(self.map["speed_limit"], limit=limit_display))
        if limit_display:
            self.prev_limit = limit_display
        if status.get("known") and self.prev and self.prev.get("known"):
            p = self.prev
            left_now, left_before = status["drive_left_signed"], p["drive_left_signed"]
            for step in DRIVE_LEFT_STEPS:
                if left_before > step >= left_now:
                    out.append(expand(self.map["drive_left"], minutes=step))
            for step in DAY_DRIVEN_STEPS:
                if p["day"] < step <= status["day"]:
                    out.append(expand(self.map["day_driven"], minutes=step))
            if p["day"] > 0 and status["day"] == 0 and status["resting"]:
                out.append(list(self.map["rest_done"]))
            if p["since_day_start"] < shift_length <= status["since_day_start"]:
                out.append(list(self.map["end_of_shift"]))
                self.day_over = True
            if "day_max" in p and "day_max" in status and p["day_max"] - p["day"] > 0 >= status["day_max"] - status["day"]:
                self.day_over = True        # today's driving time is used up
            if p["since_week_start"] < week_length <= status["since_week_start"]:
                out.append(list(self.map["end_of_week"]))
        self.prev = status
        return out

    def remaining(self, status: dict) -> list[str]:
        if self.pack:
            if abs(status["drive_left_signed"]) < 3:                 # "Driving time has ended."
                return ["tacho_drive_left_0"]
            return expand(self.map["hotkey"], left=pack_minutes(status["drive_left_signed"], "tacho_intro_drive_left"))
        return expand(self.map["hotkey"], left=speak_minutes(status["drive_left_signed"]))

    def week(self, status: dict) -> list[str]:
        """0.74.25.85 (the maintainer: "a heads-up, tomorrow is another day"): only the week's driving time left."""
        left = status["week_max"] - status["week"]
        if self.pack:
            return expand(["tacho_intro_week_left", "{week_left}"], week_left=pack_minutes(left))
        return expand(["sound_time_oneweekdt", "sound_time_remains", "{week_left}"], week_left=speak_minutes(left))

    def info(self, status: dict, week: bool = True) -> list[str]:
        """The "tell the times" announcement: the day left, then the week (0.74.20, the maintainer: the week can be left out)."""
        items = self.map["info"] if week else [x for x in self.map["info"] if "week" not in x]
        if self.pack:
            return expand(items, day_left=pack_minutes(status["day_max"] - status["day"]),
                          week_left=pack_minutes(status["week_max"] - status["week"]))
        return expand(items, day_left=speak_minutes(status["day_max"] - status["day"]),
                      week_left=speak_minutes(status["week_max"] - status["week"]),
                      two_left=speak_minutes(status["two_weeks_max"] - status["two_weeks"]))


def load_sound_map(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / "README.txt"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8")
    path = folder / "sound_map.json"
    if not path.exists():
        path.write_text(json.dumps(DEFAULT_MAP, indent=2), encoding="utf-8")
        return dict(DEFAULT_MAP)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("info") in (_OLD_INFO, _DAY_FIRST):  # earlier defaults: everything / wrong order
            data["info"] = DEFAULT_MAP["info"]
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return {k: v for k, v in data.items() if k in DEFAULT_MAP and isinstance(v, list)}
    except (OSError, ValueError):
        return dict(DEFAULT_MAP)


# sound names with numbered variants (<name>_<n>.wav|mp3): needs, action cues and the driver's own lines
DRIVER_GROUPS = ("need_", "act_", "react_", "think_", "wake_", "pain_", "stretch_break_", "relief_",
                 "pt_",                     # 0.73.97: the pre-trip lines (recorded with ElevenLabs)
                 "tacho_")                  # 0.74.14: our tacho voices (takes _1.._3)
VOLUME_KEYS = ("need_sleepy", "need_thirsty", "need_hungry", "need_stretch", "chime", "tacho", "cb", "actions", "phone")


def sound_place(stem: str, key: str) -> str:
    """2026-11-09: where a sound comes from (one place each): the tacho / chime from the dash, the phone, else the driver."""
    s = stem.lower()
    if s.startswith("tacho_") or key in ("tacho", "chime"):
        return "dash"
    if s.startswith("phone"):
        return "phone"
    return "driver"


def volume_key(name: str) -> str:
    """need_hungry_max -> need_hungry, chime -> chime, any tachograph sound -> tacho."""
    for key in VOLUME_KEYS[:4]:
        if name.startswith(key):
            return key
    if name.startswith(("act_",) + DRIVER_GROUPS[2:]):
        return "actions"
    if name.startswith("phone_"):
        return "phone"
    return "chime" if name == "chime" else "tacho"


def _mp3_wav(path: Path, percent: int) -> bytes | None:
    """An MP3 (e.g. ElevenLabs sound effects) as WAV bytes, scaled; needs the miniaudio module."""
    import array
    import io
    import wave
    try:
        import miniaudio
        d = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1,
                                  sample_rate=22050)
    except Exception:  # noqa: BLE001 - module missing or a broken file
        return None
    k = max(0, percent) / 100.0
    a = array.array("h", (max(-32768, min(32767, int(x * k))) for x in d.samples))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(22050)
        out.writeframes(a.tobytes())
    return buf.getvalue()


def scaled_wav(path: Path, percent: int) -> bytes | None:
    """The WAV at ``path`` with its samples scaled to ``percent`` (PCM 8/16-bit), or None to play as is."""
    import array
    import io
    import wave
    if Path(path).suffix.lower() == ".mp3":
        return _mp3_wav(path, percent)
    try:
        with wave.open(str(path)) as w:
            params, raw = w.getparams(), w.readframes(w.getnframes())
    except (OSError, wave.Error, EOFError):
        return None
    k = max(0, percent) / 100.0
    if params.sampwidth == 2:
        a = array.array("h", raw)
        if sys.byteorder == "big":
            a.byteswap()
        a = array.array("h", (max(-32768, min(32767, int(x * k))) for x in a))
        if sys.byteorder == "big":
            a.byteswap()
        raw = a.tobytes()
    elif params.sampwidth == 1:
        raw = bytes(max(0, min(255, int((b - 128) * k) + 128)) for b in raw)
    else:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(params)
        out.writeframes(raw)
    return buf.getvalue()


class Announcer:
    """Plays sequences of WAV names from ``folder`` on a background thread, in order."""

    def __init__(self, folder: Path, chime: bool = True, fallback: Path | None = None):
        self.folder = Path(folder)
        self.fallback = Path(fallback) if fallback else None     # bundled sounds (assets/needs)
        self.driver_dir: Path | None = None    # the driver's voice set (assets/needs/driver_male|female), variants
        self.driver_dirs: list[Path] = []      # 0.39: in order, e.g. [ElevenLabs pack, Kokoro stand-in]; wins over driver_dir
        self.tacho_dir: Path | None = None     # 0.74.14: the chosen tacho voice (tacho_voices/<voice>)
        self.extra_dirs: list[Path] = []       # 2026-11-04: the loaded addons' own sounds (<addon>/companion/assets/needs)
        self.volumes: dict = {}                                   # volume_key -> percent (Settings > Sounds)
        self.chime = chime          # Settings: chime.wav instead of the Windows sound for the speed warning
        self.q: queue.Queue = queue.Queue(maxsize=8)
        self.on_play = None         # 0.69.12: callback(text) - every sound goes into the log (the player: "what beeps?")
        # 0.74.25.55 (the maintainer 2026-11-01: "lines play with the game closed - it crashed - although the app does not see
        # it running"): gate() False = the game is not there, nothing is said (the test buttons pass force=True)
        self.gate = None
        # 2026-11-09 (the maintainer: "toate sunetele trebuie sa fie 3d, dar MONO ... toate au o singura sursa"): sink(data,
        # kind) plays a clip through the game's 3D sound at that kind's place and returns its length in seconds, or
        # None (no game) - then Windows plays it as before
        self.sink = None
        threading.Thread(target=self._loop, daemon=True).start()

    def _find(self, name: str):
        import random
        import re
        drivers = self.driver_dirs or ([self.driver_dir] if self.driver_dir else [])
        folders = [f for f in (self.tacho_dir if name.startswith("tacho_") else None, self.folder, *drivers, self.fallback,
                               *self.extra_dirs) if f is not None]
        # variants first, in EVERY folder (0.63.5: an old single act_water.wav in <data>/sounds won over the bundled
        # act_water_1..4 because that folder is searched first)
        if name.startswith(DRIVER_GROUPS):        # variants: need_hungry_1.wav, _2 ...
            pat = re.compile(re.escape(name) + r"_\d+\.(wav|mp3)$", re.I)
            for folder in folders:
                found = [p for p in folder.iterdir() if pat.match(p.name)] if folder.is_dir() else []
                if found:
                    # 0.73.97: never the same take twice in a row (the maintainer hates repetition)
                    last = getattr(self, "_last_take", {}).get(name)
                    pick = random.choice([p for p in found if p != last] or found)
                    self._last_take = {**getattr(self, "_last_take", {}), name: pick}
                    return pick
        for folder in folders:
            for ext in (".wav", ".mp3"):          # the user's own .mp3 (e.g. ElevenLabs) works too
                if (folder / f"{name}{ext}").is_file():
                    return folder / f"{name}{ext}"
        return None

    def _gated(self, force: bool) -> bool:
        try:
            return not force and self.gate is not None and not self.gate()
        except Exception:  # noqa: BLE001 - a broken gate never silences everything
            return False

    def play_raw(self, clips: list[bytes], force: bool = False) -> None:
        """Ready-made WAV clips (the CB radio), played in order in the same queue."""
        if self._gated(force):
            return
        try:
            self.q.put_nowait((("raw", list(clips)), False))
        except queue.Full:
            pass

    def play(self, names: list[str], beep_fallback: bool = False, force: bool = False) -> None:
        if self._gated(force):
            return
        try:
            self.q.put_nowait((list(names), beep_fallback))
        except queue.Full:
            pass  # never pile up announcements

    def _loop(self):
        while True:
            names, beep = self.q.get()
            if self.on_play is not None:
                try:
                    raw = isinstance(names, tuple) and names[0] == "raw"
                    self.on_play("CB radio / alert tone" if raw else ", ".join(names) if names else
                                 ("speed warning chime" if beep else ""))
                except Exception:  # noqa: BLE001 - the log never stops a sound
                    pass
            if isinstance(names, tuple) and names[0] == "raw":
                for clip in names[1]:
                    if self._sunk(clip, "cb"):
                        continue
                    if sys.platform == "win32":
                        import winsound
                        try:
                            winsound.PlaySound(clip, winsound.SND_MEMORY)
                        except RuntimeError:
                            pass
                continue
            files = [f for f in (self._find(n) for n in names) if f is not None]
            if sys.platform != "win32":
                continue
            import winsound
            if not files and beep:
                chime = Path(__file__).resolve().parent / "assets" / "chime.wav"
                if self.chime and chime.is_file():
                    self._play(chime, "chime")
                elif not self._sunk(None, "dash"):
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            for f in files:
                self._play(f, volume_key(f.stem))

    def _sunk(self, data: bytes | None, kind: str) -> bool:
        """Through the game's 3D sound: True when it played there (this thread waits its length, so the order holds)."""
        if self.sink is None or data is None:
            return False
        try:
            secs = self.sink(data, kind)
        except Exception:  # noqa: BLE001 - the game's sound failing never silences a line: Windows plays it
            secs = None
        if secs is None:
            return False
        time.sleep(max(0.0, float(secs)) + 0.15)
        return True

    def _play(self, path: Path, key: str) -> None:
        import winsound
        percent = int(self.volumes.get(key, 100))
        if percent <= 0:
            return
        try:
            data = scaled_wav(path, percent) if percent < 100 or path.suffix.lower() == ".mp3" else None
            if data is None and path.suffix.lower() == ".mp3":
                return
            if self._sunk(data if data is not None else path.read_bytes(), sound_place(path.stem, key)):
                return
            if data is not None:
                winsound.PlaySound(data, winsound.SND_MEMORY)
            else:
                winsound.PlaySound(str(path), winsound.SND_FILENAME)
        except RuntimeError:
            pass

    def preview(self, key: str) -> None:
        """Play one sample sound of a volume group (Settings > Sounds)."""
        import random
        acts = ["act_snack", "act_water", "act_coffee", "act_stretch", "act_soda", "act_food", "act_meal", "act_microwave", "act_after_drink",
                "act_bag", "act_stomach"]
        name = {"chime": None, "tacho": "sound_time_remains", "actions": random.choice(acts)}.get(key, key)
        if name is None:
            self.play([], beep_fallback=True)
        else:
            self.play([name])
