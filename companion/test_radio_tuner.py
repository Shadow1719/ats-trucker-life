import random
import unittest

from companion.radio_tuner import Tuner, TunerConfig, km, load, signal

OKC = (35.4676, -97.5164)
TULSA = (36.1540, -95.9928)
AMARILLO = (35.2220, -101.8313)


def st(i, lat, lon, clear, fringe, genre="country", url="http://x/a.mp3", band="FM"):
    return {"id": i, "call": i, "band": band, "freq": 99.5, "city": "c", "st": "OK", "lat": lat, "lon": lon,
            "clear": clear, "fringe": fringe, "genre": genre, "url": url}


class DialTests(unittest.TestCase):
    """0.73.88 (the maintainer): next / previous station by frequency, wrapping round the dial."""

    def tune(self, current_freq, direction, genres=()):
        sts = [dict(st(f"F{f}", *OKC, 60, 120, genre="rock" if f < 100 else "country"), freq=f)
               for f in (91.1, 95.5, 101.1)]
        t = Tuner(sts, TunerConfig(seek_min_s=0.5, seek_max_s=0.5, scale=1, genres=list(genres)))
        t.current = next(s for s in sts if s["freq"] == current_freq)
        t.state = "playing"
        t.seek_now(random.Random(1), direction)
        t.tick(*OKC, 1.0)
        return t.current["freq"]

    def test_up_and_down_the_dial(self):
        self.assertEqual(self.tune(95.5, +1), 101.1)
        self.assertEqual(self.tune(95.5, -1), 91.1)

    def test_wraps_round(self):
        self.assertEqual(self.tune(101.1, +1), 91.1)
        self.assertEqual(self.tune(91.1, -1), 101.1)

    def test_liked_genres_only(self):
        self.assertEqual(self.tune(91.1, +1, genres=["rock"]), 95.5)     # 101.1 is country: skipped
        self.assertEqual(self.tune(95.5, +1, genres=["rock"]), 91.1)     # round to the other rock station


class RadioTunerTests(unittest.TestCase):
    def test_data_loads(self):
        data = load()
        self.assertGreater(len(data), 1000)
        self.assertGreater(sum(1 for s in data if s.get("url")), 900)
        ok = [s for s in data if s["st"] == "OK" and s.get("url")]
        self.assertTrue(ok)
        best = max(signal(s, *OKC) for s in ok)
        self.assertGreater(best, 0.5)                      # something good in Oklahoma City

    def test_signal_falls_with_distance(self):
        s = st("A", *OKC, 50, 100)
        self.assertEqual(signal(s, *OKC), 1.0)
        mid = signal(s, OKC[0] + 0.6, OKC[1])               # ~67 km
        self.assertTrue(0 < mid < 1)
        self.assertEqual(signal(s, *TULSA), 0.0)            # ~170 km
        self.assertAlmostEqual(km(*OKC, *TULSA), 157, delta=5)
        am = dict(s, band="AM", nclear=0, nfringe=0)
        self.assertEqual(signal(am, *OKC, night=True), 0.0)  # off the air at night

    def test_drive_out_of_range_then_seek(self):
        a = st("A", *OKC, 40, 90, genre="rock")
        b = st("B", *TULSA, 60, 120, genre="rock")
        c = st("C", *TULSA, 80, 160, genre="country")
        t = Tuner([a, b, c], TunerConfig(dwell_s=2, seek_min_s=1, seek_max_s=1, scale=1))
        rng = random.Random(1)
        self.assertEqual(t.tick(*OKC, 1, rng=rng)["call"], "A")
        far = (OKC[0] + (TULSA[0] - OKC[0]) * 0.75, OKC[1] + (TULSA[1] - OKC[1]) * 0.75)
        r = t.tick(*far, 1, rng=rng)
        self.assertEqual(r["state"], "fading")
        r = t.tick(*far, 1, rng=rng)                     # 2 s under 'lost' = dwell
        self.assertEqual(r["state"], "seeking")
        r = t.tick(*far, 1.5, rng=rng)
        self.assertEqual(r["call"], "B")                   # same genre first, though C is stronger

    def test_liked_genre_beats_the_one_playing(self):
        a = st("A", *OKC, 80, 160, genre="rock")
        c = st("C", *OKC, 40, 90, genre="Country")
        t = Tuner([a, c], TunerConfig(seek_min_s=1, seek_max_s=1, scale=1))
        self.assertEqual(t.tick(*OKC, 1)["call"], "A")          # no liked genres: the strongest
        t.cfg = TunerConfig(genres=("country",), seek_min_s=1, seek_max_s=1, scale=1)
        self.assertTrue(t.disliked_now())
        t.seek_now(random.Random(3))
        self.assertEqual(t.tick(*OKC, 2)["call"], "C")          # rock was playing, country is liked
        self.assertFalse(t.disliked_now())

    def test_seeks_vary_in_time_and_sound(self):
        t = Tuner([], TunerConfig())
        rng = random.Random(7)
        times, sounds = [], set()
        for _ in range(200):
            t._start_seek(rng)
            times.append(t._seek_left)
            sounds.add(t.seek_sound)
        self.assertLess(min(times), 1.5)
        self.assertGreater(max(times), 6.0)
        self.assertEqual(sounds, {"static", "silent", "sweep"})

    def test_manual_seek_moves_on_and_nothing_means_static(self):
        a = st("A", *OKC, 80, 160)
        b = st("B", *OKC, 80, 160)
        t = Tuner([a, b], TunerConfig(seek_min_s=1, seek_max_s=1, scale=1))
        first = t.tick(*OKC, 1)["call"]
        t.seek_now(random.Random(2))
        self.assertNotEqual(t.tick(*OKC, 2)["call"], first)
        lonely = Tuner([a], TunerConfig(seek_min_s=1, seek_max_s=1, scale=1))
        self.assertEqual(Tuner([a], TunerConfig(scale=2)).tick(*AMARILLO, 1)["state"], "seeking")
        self.assertEqual(signal(a, *TULSA, scale=5), 1.0)        # x5: Oklahoma City's station reaches Tulsa
        r = lonely.tick(*AMARILLO, 1)
        self.assertEqual((r["state"], r["call"]), ("seeking", None))
        self.assertEqual(Tuner([st("N", *OKC, 80, 160, url=None)]).tick(*OKC, 1)["state"], "seeking")


if __name__ == "__main__":
    unittest.main()
