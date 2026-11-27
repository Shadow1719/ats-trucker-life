"""0.73.36: the radio's sound handed to the game through the shared-memory ring (the probe's side: radio3d.hpp)."""
import struct
import threading
import time
import unittest
from unittest import mock

from companion import radio_player, radio_ring
from companion.radio_ring import HEADER, RingOut


class RingTests(unittest.TestCase):
    def test_header_and_samples_as_the_probe_reads_them(self):
        r = RingOut(22050, seconds=0.5)
        self.addCleanup(r.close)
        self.assertEqual(struct.unpack_from("<4sIII", r.mm, 0), (b"TLRA", 1, 22050, r.cap))
        pcm = struct.pack("<4h", 1, 2, 3, 4)
        self.assertTrue(r.write(pcm))
        self.assertEqual(struct.unpack_from("<Q", r.mm, 16)[0], 4)
        self.assertEqual(struct.unpack_from("<4h", r.mm, HEADER), (1, 2, 3, 4))
        r.written = r.cap - 2                                   # wraps around the end
        r.mm[24:32] = struct.pack("<Q", r.cap - 2)
        r.write(pcm)
        self.assertEqual(struct.unpack_from("<2h", r.mm, HEADER + (r.cap - 2) * 2), (1, 2))
        self.assertEqual(struct.unpack_from("<2h", r.mm, HEADER), (3, 4))

    def test_nobody_reading_is_a_stall_not_a_hang(self):
        r = RingOut(22050, seconds=0.5, ahead=0.01)
        self.addCleanup(r.close)
        clock = [100.0]
        with mock.patch.object(radio_ring.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(radio_ring.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + 1)):
            r.last_read_at = clock[0]
            self.assertTrue(r.write(b"\0\0" * 500))
            self.assertFalse(r.write(b"\0\0" * 500))            # the game never took a sample: 8 s, then False


class OutputTests(unittest.TestCase):
    def test_falls_back_to_the_speakers_and_tries_the_game_later(self):
        logs, waves = [], []

        class Ring:
            def __init__(self, rate):
                pass

            read = 0

            def write(self, pcm, stop):
                return False

            def read_pos(self):
                return Ring.read

            def close(self):
                pass

        class Wave:
            def __init__(self, *a, **k):
                waves.append(self)

            def write(self, pcm, stop):
                pass

            def close(self):
                pass
        with mock.patch.object(radio_ring, "RingOut", Ring), mock.patch("companion.mf_audio.WaveOut", Wave):
            out = radio_player.Output(lambda: True, logs.append)
            out.write(b"\0\0", threading.Event())
            self.assertEqual(len(waves), 1)
            self.assertIn("PC speakers", logs[-1])
            self.assertGreater(out.retry_at, time.monotonic() + 50)
            Ring.read = 5000                                  # 0.73.45: it had played - a menu: quiet, no speakers
            menu = radio_player.Output(lambda: True, logs.append)
            menu.write(b"\0\0", threading.Event())
            self.assertEqual(len(waves), 1)
            self.assertIsNotNone(menu.ring)
            off = radio_player.Output(lambda: False, logs.append)
            off.write(b"\0\0", threading.Event())
            self.assertIsNone(off.ring)


class CushionAndVolumeTests(unittest.TestCase):
    """0.73.40: short pauses (the net) go into a few seconds of buffer; 0 % is a volume."""

    def test_prefetch_waits_for_a_cushion_and_survives_a_slow_moment(self):
        import queue as _q
        feed = _q.Queue()

        class Stream:
            def read(self):
                return feed.get()

            def close(self):
                pass
        pf = radio_player.Prefetch(Stream())
        self.addCleanup(pf.close)
        n = radio_player.BLOCK * 2
        feed.put(bytes((1, 0)) * radio_player.BLOCK)                 # 0.1 s: not enough to start
        time.sleep(0.05)
        self.assertEqual(pf.take(n), b"")
        for _ in range(20):
            feed.put(bytes((2, 0)) * radio_player.BLOCK)
        time.sleep(0.1)
        got = [pf.take(n) for _ in range(21)]
        self.assertTrue(all(len(g) == n for g in got))       # 2.1 s played without one more read
        self.assertEqual(pf.take(n), b"")                    # dry: silence, not a stop
        feed.put(b"")                                        # the station ends
        time.sleep(0.05)
        self.assertIsNone(pf.take(n))

    def test_volume_zero_is_zero(self):
        from companion.radio_ui import volume_of
        self.assertEqual([volume_of({"radio_volume": v}) for v in (0, 35, 100, 150, None, "x")], [0, 35, 100, 100, 60, 60])


if __name__ == "__main__":
    unittest.main()
