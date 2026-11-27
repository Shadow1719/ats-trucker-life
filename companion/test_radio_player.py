import array
import math
import random
import unittest

from companion.radio_player import BLOCK, RadioDsp
from companion.mf_audio import RATE


def tone(n, f=440, amp=0.5):
    return array.array("h", (int(amp * 32767 * math.sin(2 * math.pi * f * i / RATE)) for i in range(n))).tobytes()


def rms(b):
    a = array.array("h"); a.frombytes(b)
    return math.sqrt(sum(x * x for x in a) / len(a)) / 32768


class RadioDspTests(unittest.TestCase):
    def test_strong_signal_is_the_station_weak_is_noisy_none_is_static(self):
        src = tone(BLOCK)
        strong = RadioDsp(random.Random(1)).process(src, 1.0)
        self.assertEqual(len(strong), len(src))
        self.assertGreater(rms(strong), 0.25)                       # the music, nearly whole
        quiet = tone(BLOCK, amp=0.0)
        hiss_strong = rms(RadioDsp(random.Random(2)).process(quiet, 1.0))
        hiss_weak = rms(RadioDsp(random.Random(2)).process(quiet, 0.2))
        self.assertLess(hiss_strong, 0.02)
        self.assertGreater(hiss_weak, hiss_strong * 4)              # noise grows as the signal falls
        static = RadioDsp(random.Random(3)).process(b"", 0.0)
        self.assertEqual(len(static), BLOCK * 2)
        self.assertGreater(rms(static), 0.05)
        self.assertEqual(RadioDsp(random.Random(3)).process(src, 1.0, volume=0.0), bytes(len(src)))


    def test_between_stations_static_silent_or_sweep(self):
        def rms(between):
            b = array.array("h"); b.frombytes(RadioDsp(random.Random(5)).process(b"", 0.0, between=between))
            return (sum(x * x for x in b) / len(b)) ** 0.5
        self.assertLess(rms("silent"), rms("static") / 20)
        self.assertGreater(rms("sweep"), rms("silent"))


if __name__ == "__main__":
    unittest.main()
