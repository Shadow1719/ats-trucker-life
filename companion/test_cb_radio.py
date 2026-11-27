import random
import tempfile
import unittest

from companion.cb_library import Library
from companion.cb_radio import CBRadio, context_tags, direction, render
from companion.test_cb_library import voiced

CHARS = "character_id,name,sex,age\nA,Ann,female,30\nB,Bob,male,60\nC,Cy,male,40\n"
LINES = """asset_id,character_id,semantic_event,kind,text,requires,provides,response_probability,when,mood
A_Q,A,question.road,question,How's it look up ahead?,,t.road|said,0.8,,neutral
B_A,B,answer.road,answer,Wide open here.,t.road,t.road|answered,0.3,,calm
C_N,C,statement.night,statement,Quiet night out here.,,said,0.1,night,calm
C_R,C,statement.rain,statement,Rain's coming down good.,,said,0.1,rain,calm
B_F,B,statement.fine,statement,Got a ticket back there.,,said,0.1,fine,annoyed
"""


class CBRadioTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Library(voiced(self.td.name, CHARS, LINES))
        self.cb = self.radio(5)

    def tearDown(self):
        self.td.cleanup()

    def radio(self, seed):
        cb = CBRadio(random.Random(seed))
        cb.library = self.lib
        return cb

    def test_mostly_silence(self):
        played, t = 0, 0.0
        for _ in range(3 * 3600):                 # three real hours, one tick a second
            t += 1
            if self.cb.tick(t, {"day", "moving"}, "normal"):
                played += 1
        self.assertTrue(20 <= played <= 75, played)   # ~5 min apart on average (DENSITY_MINUTES normal) + short bursts

    def test_paused_or_offline_holds_the_channel(self):
        self.cb.tick(0, set(), "chatty")
        due = self.cb.next_at
        for t in range(1, 200):
            self.assertIsNone(self.cb.tick(t, set(), "chatty", active=False))
        self.assertGreater(self.cb.next_at, due)

    def test_events_get_reactions_and_context_filters(self):
        cb = self.radio(1)
        cb.tick(0, set(), "rare")
        cb.notify("fine", now=1)
        got = []
        for t in range(2, 200):
            p = cb.tick(t, {"day", "moving"}, "rare")
            if p:
                got.append(p)
        self.assertTrue(got)                       # a fine usually gets talked about soon
        for _ in range(300):                       # rain-only lines never without rain
            self.lib.recent.clear()
            p = cb.pick({"day", "moving"}, 500)
            self.assertNotIn("rain", " ".join(t.text for t in p.turns).lower())

    def test_only_recordings(self):
        self.assertIsNone(CBRadio(random.Random(1)).pick({"day"}, 0))          # no library: silence, no stand-in
        p = self.cb.pick({"day", "moving"}, 0)
        self.assertTrue(all(t.file for t in p.turns))
        clips = render(p, random.Random(1))
        self.assertEqual(len(clips), len(p.turns))
        self.assertTrue(all(c[:4] == b"RIFF" for c in clips))

    def test_context_tags_and_direction(self):
        tags = context_tags({"game.time": 2 * 60, "truck.speed": 30, "truck.navigation.speed.limit": 25},
                            {"known": True, "drive_left_signed": 30}, {"hunger": 70, "fatigue": 10})
        self.assertEqual(tags, {"late_night", "night", "moving", "speeding", "hos_low", "hungry"})
        self.assertEqual(direction((0, 0), (100, 10)), "eastbound")
        self.assertEqual(direction((0, 0), (5, -200)), "northbound")
        self.assertIsNone(direction((0, 0), (5, 5)))


class RealDensityTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Library(voiced(self.td.name, CHARS, LINES))

    def tearDown(self):
        self.td.cleanup()

    def test_night_is_quiet_evening_is_busy(self):
        def count(hour):
            cb = CBRadio(random.Random(9))
            cb.library = self.lib
            n, t = 0, 0.0
            for _ in range(6 * 3600):
                t += 1
                self.lib.recent.clear()
                if cb.tick(t, {"moving"}, "real", hour=hour):
                    n += 1
            return n
        night, evening = count(3), count(17)
        self.assertLess(night * 3, evening, (night, evening))

    def test_hour_change_rerolls_mood_and_can_wake_the_channel(self):
        cb = CBRadio(random.Random(2))
        cb.tick(0, set(), "real", hour=3)
        far = cb.next_at
        cb.tick(1, set(), "real", hour=17)
        self.assertLessEqual(cb.next_at, far)
        self.assertTrue(0.5 <= cb.mood <= 1.8)


if __name__ == "__main__":
    unittest.main()
