"""0.39: ElevenLabs driver (reactions, thoughts, voice folders) and the NAS CB cast."""
import random
import tempfile
import unittest
from pathlib import Path

from companion import cb_nas
from companion.cb_library import Library
from companion.reactions import Reactions
from companion.think import Thinker
from companion.voice import Announcer


def tel(gt=600, speed=20.0, **kw):
    d = {"game.time": gt, "truck.speed": speed, "truck.navigation.speed.limit": 25, "world.vehicles": 0,
         "world.vehicles_slow": 0, "world.temperature": 18, "world.rain": 0, "world.weather_bad": 0}
    d.update(kw)
    return d


class ReactionTests(unittest.TestCase):
    def test_hard_brake_and_idiot(self):
        r = Reactions(random.Random(1))
        self.assertIsNone(r.tick(0.0, tel(speed=20)))
        self.assertEqual(r.tick(1.0, tel(gt=601, speed=13)), "hard_brake")         # -7 m/s in a second
        self.assertIsNone(r.tick(2.0, tel(gt=602, speed=20)))
        self.assertIsNone(r.tick(3.0, tel(gt=603, speed=13)))                     # cooldown
        r = Reactions(random.Random(1))
        r.tick(0.0, tel(speed=25, **{"world.vehicles": 8}))
        got = {r.tick(1.0, tel(gt=601, speed=17, **{"world.vehicles": 8}))}
        self.assertTrue(got <= {"idiot", "hard_brake"} and got)

    def test_normal_braking_is_quiet(self):
        r = Reactions(random.Random(1))
        r.tick(0.0, tel(speed=20))
        self.assertIsNone(r.tick(1.0, tel(gt=601, speed=17)))                      # -3 m/s: normal
        r.brakes = False
        r.tick(2.0, tel(gt=602, speed=20))
        self.assertIsNone(r.tick(3.0, tel(gt=603, speed=10)))                      # switched off

    def test_sunset_once_a_day(self):
        hits = 0
        for seed in range(20):
            r = Reactions(random.Random(seed))
            got = [r.tick(t, tel(gt=1100 + t / 60, speed=20)) for t in range(0, 300, 5)]
            n = got.count("sunset")
            self.assertLessEqual(n, 1)
            hits += n
        self.assertTrue(5 <= hits <= 15, hits)                                     # with a chance


class ThinkTests(unittest.TestCase):
    def test_topics_follow_the_moment(self):
        th = Thinker(lambda t: True, random.Random(2))
        night = dict(th.topics(tel(gt=23 * 60), {"fatigue": 80, "hunger": 10}, False))
        self.assertIn("night", night); self.assertIn("tired", night); self.assertNotIn("food", night)
        self.assertNotIn("morning", night)
        th.last_topic = "night"
        self.assertNotIn("night", dict(th.topics(tel(gt=23 * 60), None, False)))   # never twice in a row
        only = Thinker(lambda t: t == "road")
        self.assertEqual([t for t, _ in only.topics(tel(), None, True)], ["road"])  # only recorded topics

    def test_rhythm(self):
        th = Thinker(lambda t: True, random.Random(3))
        said = [th.tick(s, tel(speed=25), every_min=10) for s in range(0, 3600, 10)]
        n = sum(1 for x in said if x)
        self.assertTrue(3 <= n <= 9, n)                                            # about every 10 minutes
        self.assertIsNone(Thinker(lambda t: True).tick(99999, tel(speed=2), 5))   # not while crawling


class VoiceFolderTests(unittest.TestCase):
    def test_recorded_first_then_stand_in(self):
        tmp = Path(tempfile.mkdtemp())
        rec, local, own = tmp / "rec", tmp / "local", tmp / "own"
        for p in (rec, local, own):
            p.mkdir()
        (rec / "need_hungry_9.wav").write_bytes(b"x")
        (local / "need_hungry_1.wav").write_bytes(b"x")
        (local / "react_police_1.wav").write_bytes(b"x")
        a = Announcer(own)
        a.driver_dirs = [rec, local]
        self.assertEqual(a._find("need_hungry").parent, rec)      # noqa: SLF001
        self.assertEqual(a._find("react_police").parent, local)   # noqa: SLF001 - not recorded yet: stand-in
        a.driver_dirs = [rec]
        self.assertIsNone(a._find("react_police"))                # noqa: SLF001 - stand-in off: silence


class NasCastTests(unittest.TestCase):
    def test_rows(self):
        x = {"id": "C_1", "char": "C", "text": "hi", "kind": "reply", "intent": "answer", "topic": "road",
             "reply_topics": ["road", "traffic"], "expects_reply": False, "time": ["evening", "night"],
             "context": ["open_road"], "weather": ["any"], "regions": ["any"], "swear": 0}
        rows = cb_nas.rows_for(x)
        self.assertEqual(len(rows), 4)                             # 2 reply topics x 2 times
        self.assertEqual(rows[0]["asset_id"], "C_1")
        self.assertTrue(all(r["asset_id"].split("~")[0] == "C_1" for r in rows))
        self.assertEqual({r["requires"] for r in rows}, {"t.road", "t.traffic"})
        self.assertIn("moving", rows[0]["when"])
        ack = cb_nas.rows_for(dict(x, kind="ack", id="C_2"))
        self.assertEqual(ack[0]["requires"], "answered")

    def test_app_lines_from_vocalis(self):
        # 0.74.18: road rage, report thanks, remark answers and weather warnings voiced by the cast
        x = {"id": "W_1", "char": "C", "text": "Dim those brights!", "kind": "app", "event": "react.highbeam",
             "brand": "Peterbilt", "time": ["night", "late_night"], "swear": 0}
        rows = cb_nas.rows_for(x)
        self.assertEqual([r["asset_id"] for r in rows], ["W_1", "W_1~1"])
        self.assertEqual((rows[0]["kind"], rows[0]["when"]), ("highbeam", "night|brand_peterbilt"))
        ack = cb_nas.rows_for(dict(x, event="ack.report", brand="", time=["any"]))
        self.assertEqual((ack[0]["kind"], ack[0]["requires"]), ("ack", "driver_report"))
        self.assertEqual(cb_nas.rows_for(dict(x, event="warn.wx_snow"))[0]["kind"], "wx_warn")
        self.assertEqual(cb_nas.rows_for(dict(x, event="nonsense")), [])


if __name__ == "__main__":
    unittest.main()
