"""0.72: the local radio's sound - the station's stream, worn down by the signal (radio_tuner): hiss, a thinner sound,
dropouts near the edge, only static while seeking. Played by the app for now (winmm, mf_audio); later through the
game's sound (FMOD) once the in-game test says it works.

How a weak FM / AM station sounds (real radio, not random for its own sake - the signal is what varies):
* hiss rises as the signal falls; FM gets "thin" (the radio blends to mono and cuts highs), AM is narrow anyway
  and crackles more;
* close to the edge the station drops out for a moment (multipath / fading), more often the weaker it is;
* between stations (seeking) there is only static.
The DSP is pure Python on 22 kHz mono (a few ms per 100 ms block).
"""
from __future__ import annotations

import array
import math
import re
import random
import threading

from .mf_audio import RATE

BLOCK = RATE // 10                      # 100 ms


class RadioDsp:
    """Station audio + signal level -> what the cab speaker plays. Keeps its filter / dropout state between blocks."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.lp = 0.0                   # low-pass state
        self.hp_x = self.hp_y = 0.0     # hiss colour
        self.drop_left = 0              # samples still dropped out
        self.flutter = 0.0

    def process(self, pcm: bytes, level: float, band: str = "FM", volume: float = 1.0, between: str = "static") -> bytes:
        """pcm: s16 mono (b"" = no station: static only). level 0..1. between (no station): "static", "silent" (the
        radio mutes while it scans) or "sweep" (static that swells past other stations)."""
        rng = self.rng
        level = max(0.0, min(1.0, level))
        src = array.array("h")
        if pcm:
            src.frombytes(pcm[: len(pcm) // 2 * 2])
        n = len(src) if src else BLOCK
        am = band == "AM"
        # the station's part and the noise's part
        gain = (level ** 0.5) if src else 0.0
        hiss = 0.006 + 0.55 * (1.0 - level) ** 1.4 + (0.03 if am else 0.0)
        if not src:
            hiss = 0.35
            if between == "silent":
                hiss = 0.004                  # muted: only the speaker's own faint noise
            elif between == "sweep":
                self.flutter = max(0.0, self.flutter - 0.25) if rng.random() > 0.3 else rng.uniform(0.6, 1.0)
                hiss = 0.12 + 0.4 * self.flutter
        cutoff = (4200.0 if am else 7500.0) - (1 - level) * (1500.0 if am else 4800.0)
        a = 1.0 - math.exp(-2.0 * math.pi * max(800.0, cutoff) / RATE)
        # a dropout now and then near the edge (100-300 ms), more often the weaker the signal
        if src and self.drop_left <= 0 and level < 0.4 and rng.random() < (0.4 - level) * 0.6:
            self.drop_left = int(RATE * rng.uniform(0.1, 0.3))
        out = array.array("h", bytes(2 * n))
        lp, hx, hy = self.lp, self.hp_x, self.hp_y
        crackle = (0.002 if am else 0.0005) + (0.004 if not src and between != "silent" else 0.0)
        for i in range(n):
            s = src[i] / 32768.0 if src else 0.0
            if self.drop_left > 0:
                s *= 0.05
                self.drop_left -= 1
            lp += a * (s - lp)
            w = rng.uniform(-1.0, 1.0)
            hy = 0.6 * (hy + w - hx)          # high-passed white = radio hiss
            hx = w
            noise = hy * hiss
            if rng.random() < crackle:
                noise += rng.uniform(-0.6, 0.6) * hiss
            v = (lp * gain + noise) * volume
            out[i] = max(-32767, min(32767, int(v * 32767)))
        self.lp, self.hp_x, self.hp_y = lp, hx, hy
        return out.tobytes()


class Prefetch:
    """0.73.40 (the maintainer: "it still has short pauses"): the station is read on a thread of its own into a buffer of a few
    seconds; the play loop only takes ready 100 ms blocks. A slow network moment empties the buffer instead of
    stopping the sound; playback starts once ~1.5 s is in hand."""
    START, MOST = int(RATE * 1.5) * 2, int(RATE * 6) * 2

    def __init__(self, stream):
        self.stream, self.buf, self.error = stream, bytearray(), None
        self.lock, self.stop, self.started = threading.Lock(), threading.Event(), False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import time
        while not self.stop.is_set():
            with self.lock:
                full = len(self.buf) >= self.MOST
            if full:
                time.sleep(0.05)
                continue
            try:
                part = self.stream.read()
            except OSError as e:
                self.error = str(e)
                return
            if not part:
                self.error = "end of stream"
                return
            with self.lock:
                self.buf += part

    def take(self, n: int) -> bytes | None:
        """n bytes, b"" while it fills up (or after an underrun, until 1.5 s is back), None when the stream ended."""
        with self.lock:
            if not self.started and len(self.buf) >= self.START:
                self.started = True
            if self.started and len(self.buf) >= n:
                out = bytes(self.buf[:n])
                del self.buf[:n]
                return out
            if self.started:
                self.started = False                     # an underrun: wait for a full cushion again
            dead = self.error is not None and len(self.buf) < n
        return None if dead else b""

    def close(self):
        self.stop.set()
        try:
            self.stream.close()
        except Exception:  # noqa: BLE001
            pass


class Output:
    """0.73.36: where the finished sound goes - the game (radio_ring -> the probe's FMOD stream from the dash) when
    in_game, else the PC's speakers; the game not taking it (no probe / an old one) falls back to the speakers and
    tries the game again after a minute."""

    def __init__(self, in_game, on_log):
        self.in_game, self.on_log = in_game, on_log
        self.ring = self.wave = None
        self.retry_at = 0.0

    def write(self, pcm: bytes, stop) -> None:
        import time
        from .mf_audio import WaveOut
        if self.in_game() and time.monotonic() >= self.retry_at:
            if self.wave is not None:
                self.wave.close()
                self.wave = None
            if self.ring is None:
                from .radio_ring import RingOut
                try:
                    self.ring = RingOut(RATE)
                except OSError as e:
                    self.on_log(f"Radio: no shared memory for the game ({e}) - PC speakers")
                    self.retry_at = time.monotonic() + 60
            if self.ring is not None:
                if self.ring.write(pcm, stop):
                    return
                if stop.is_set():
                    return
                if self.ring.read_pos() > 0:
                    # 0.73.45 (the maintainer: in the main menu the PC speakers took over): the game played it and stopped
                    # reading - a menu / loading screen. Quiet until it reads again, not the speakers.
                    stop.wait(len(pcm) / 2 / RATE)
                    return
                self.on_log("Radio: the game is not taking the sound (Trucker Life Core missing?) - PC speakers for a minute")
                self.ring.close()
                self.ring = None
                self.retry_at = time.monotonic() + 60
        elif self.ring is not None:
            self.ring.close()
            self.ring = None
        if self.wave is None:
            self.wave = WaveOut(RATE, depth=6)               # 6 x 100 ms queued: no gaps on a slow read
        self.wave.write(pcm, stop)

    def close(self):
        if self.ring is not None:
            self.ring.close()
        if self.wave is not None:
            self.wave.close()


# 2026-11-06 (the maintainer near Edmonton: "this station is not allowed outside Canada - a message in a loop"): a stream that
# answers outside its country with a "not available" loop instead of the station. Seen: Stingray's leanstream relays
# (newcap / goldenwest / rawlco...) send StreamTitle='stingray-loop.aac'. The ICY title is read once per stream URL.
GEO_LOOP = re.compile(r"(?i)(^|[^a-z])loop\.(aac|mp3|m4a)|geo.?block|not available in your (country|region)")
_GEO_SEEN: dict = {}


def icy_title(url: str, timeout: float = 6.0) -> str | None:
    """The stream's first ICY StreamTitle (None when it sends no metadata or cannot be read)."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Icy-MetaData": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:          # noqa: S310 - the station's own stream
        every = int(r.headers.get("icy-metaint") or 0)
        if not 0 < every <= 65536:
            return None
        r.read(every)
        n = (r.read(1) or bytes(1))[0] * 16
        meta = r.read(n).decode("utf-8", "replace") if n else ""
    m = re.search(r"StreamTitle='([^']*)'", meta)
    return m.group(1) if m else None


def geo_blocked(url: str, title_of=icy_title) -> bool:
    """True when the stream plays its owner's "not in your country" loop (checked once per URL)."""
    if url in _GEO_SEEN:
        return _GEO_SEEN[url]
    try:
        t = title_of(url)
    except Exception:  # noqa: BLE001 - unreadable metadata says nothing: let the player try
        t = None
    _GEO_SEEN[url] = bool(t and GEO_LOOP.search(t))
    return _GEO_SEEN[url]


class RadioPlayer:
    """A thread: plays what set() says - a stream url with its level, or static. on_fail(url) when a stream cannot be
    played (the tuner then moves on)."""

    def __init__(self, on_fail=None, on_log=None):
        self.on_fail, self.on_log = on_fail, on_log or (lambda m: None)
        self._want = {"url": None, "level": 0.0, "band": "FM", "volume": 0.6, "on": False, "between": "static"}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self.playing_url = None
        self.error = ""
        self.in_game = False                    # 0.73.36: the sound goes to the game (the probe) - set by radio_ui

    def set(self, url, level: float, band: str, volume: float, on: bool = True, between: str = "static"):
        with self._lock:
            self._want = {"url": url, "level": level, "band": band or "FM", "volume": volume, "on": on,
                          "between": between}
        if on and not (self._thread and self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        from .mf_audio import MfStream
        out = Output(lambda: self.in_game, self.on_log)
        dsp = RadioDsp()
        stream, stream_url, opener = None, None, None
        opened: dict = {}
        try:
            while not self._stop.is_set():
                with self._lock:
                    w = dict(self._want)
                if not w["on"]:
                    break
                url = w["url"]
                if url != stream_url:                         # another station: open it in the background
                    if stream:
                        stream.close()
                    stream, stream_url, opened = None, url, {}
                    self.playing_url = None
                    if url:
                        def _open(u=url, box=opened):
                            try:
                                if geo_blocked(u):
                                    raise OSError("not available outside its country (the stream plays a loop)")
                                box["s"] = MfStream(u)
                            except OSError as e:
                                box["e"] = str(e)
                        opener = threading.Thread(target=_open, daemon=True)
                        opener.start()
                if url and stream is None and opened:
                    if "s" in opened:
                        stream = Prefetch(opened.pop("s"))
                        self.playing_url = url
                        self.on_log(f"Radio: playing {url}")
                    elif "e" in opened:
                        self.on_log(f"Radio: cannot play {url}: {opened['e']}")
                        opened.clear()
                        if self.on_fail:
                            self.on_fail(url)
                        stream_url = None
                pcm = b""
                if stream is not None:
                    got = stream.take(BLOCK * 2)                  # 0.73.40: from the cushion, never waits on the net
                    if got is None:
                        self.on_log(f"Radio: stream stopped ({stream.error})")
                        stream.close()
                        stream = None
                        if self.on_fail:
                            self.on_fail(url)
                        stream_url = None
                    else:
                        pcm = got
                try:
                    out.write(dsp.process(pcm, w["level"] if pcm else 0.0, w["band"], w["volume"],
                                          w.get("between", "static") if not url else "static"), self._stop)
                except OSError as e:
                    self.error = str(e)
                    self.on_log(f"Radio: no audio output ({e})")
                    break
        finally:
            if stream:
                stream.close()
            out.close()
            self.playing_url = None
