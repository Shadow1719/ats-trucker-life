"""0.73.36: the radio's sound handed to the game (the maintainer: "it still does not sound dimensional").

The player (radio_player) writes its finished 100 ms blocks here instead of the PC's speakers: a named shared-memory
ring, "Local\\TruckerLifeRadioPCM", that the probe (radio3d.hpp, 0.8.16) reads from an FMOD stream on the game's own
sound engine and plays from the dashboard speaker. Layout (little endian, the probe checks it):
  0 'TLRA'  4 version 1  8 rate  12 capacity (samples)  16 u64 written  24 u64 read (the probe)  32 u64 heartbeat ms
  64.. int16 mono samples
write keeps ~0.3 s ahead of the game, like the speakers' queue did; ``stalled`` = the game has not taken anything
for a while (no probe, the probe too old, FMOD said no) - the player then goes back to the PC's speakers.
"""
from __future__ import annotations

import mmap
import struct
import time

NAME = "Local\\TruckerLifeRadioPCM"
HEADER = 64


class RingOut:
    def __init__(self, rate: int, seconds: float = 2.0, ahead: float = 0.30):
        self.rate = rate
        self.cap = int(rate * seconds)
        self.ahead = int(rate * ahead)
        self.mm = mmap.mmap(-1, HEADER + self.cap * 2, tagname=NAME)
        self.written = 0
        self.mm[0:16] = struct.pack("<4sIII", b"TLRA", 1, rate, self.cap)
        self.mm[16:40] = struct.pack("<QQQ", 0, 0, int(time.monotonic() * 1000))
        self.started = time.monotonic()
        self.last_read, self.last_read_at = 0, time.monotonic()

    def read_pos(self) -> int:
        return struct.unpack_from("<Q", self.mm, 24)[0]

    def stalled(self, after: float = 2.5) -> bool:
        r = self.read_pos()
        now = time.monotonic()
        if r != self.last_read:
            self.last_read, self.last_read_at = r, now
        return now - self.last_read_at > (after if r else 8.0)   # the probe looks for the ring every 3 s

    def write(self, pcm: bytes, stop=None) -> bool:
        """Blocks until there is room (or stop is set / the game stopped reading). False = stalled."""
        n = len(pcm) // 2
        while self.written - self.read_pos() > self.ahead:
            if (stop is not None and stop.is_set()) or self.stalled():
                return False
            time.sleep(0.01)
        pos = self.written % self.cap
        first = min(n, self.cap - pos)
        self.mm[HEADER + pos * 2:HEADER + (pos + first) * 2] = pcm[:first * 2]
        if first < n:
            self.mm[HEADER:HEADER + (n - first) * 2] = pcm[first * 2:n * 2]
        self.written += n
        struct.pack_into("<Q", self.mm, 16, self.written)
        struct.pack_into("<Q", self.mm, 32, int(time.monotonic() * 1000))
        return True

    def close(self):
        try:
            self.mm.close()
        except (BufferError, ValueError):
            pass
