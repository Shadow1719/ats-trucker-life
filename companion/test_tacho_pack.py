"""0.74.14: our recorded tacho voices (voice.py PACK_MAP / pack_minutes, tacho_voices data pack)."""
import tempfile
import unittest
from pathlib import Path

from companion.voice import Announcer, TachoVoice, pack_minutes


class TachoPackTests(unittest.TestCase):
    def test_durations_are_the_nearest_recorded_phrase(self):
        self.assertEqual(pack_minutes(63), ["tacho_time_60"])
        self.assertEqual(pack_minutes(127, "tacho_intro_drive_left"), ["tacho_intro_drive_left", "tacho_time_130"])
        self.assertEqual(pack_minutes(-31, "tacho_intro_drive_left"), ["tacho_intro_over", "tacho_time_30"])
        self.assertEqual(pack_minutes(4000), ["tacho_time_4020"])
        self.assertEqual(TachoVoice(pack=True).remaining({"drive_left_signed": 1}), ["tacho_drive_left_0"])

    def test_events_map_to_whole_sentences(self):
        v = TachoVoice(pack=True)
        st = {"known": True, "drive_left_signed": 125, "day": 100, "resting": False, "since_day_start": 0,
              "since_week_start": 0}
        v.tick(st, False, 55, 840, 4200)
        out = v.tick({**st, "drive_left_signed": 119}, True, 65, 840, 4200)
        self.assertIn(["tacho_speeding"], out)
        self.assertIn(["tacho_speed_limit_65"], out)
        self.assertIn(["tacho_drive_left_120"], out)
        info = v.info({"day_max": 660, "day": 600, "week_max": 4200, "week": 4100})
        self.assertEqual(info, ["tacho_intro_day_left", "tacho_time_60", "tacho_intro_week_left", "tacho_time_100"])

    def test_the_week_heads_up_at_the_end_of_the_working_day(self):
        """0.74.25.85 (the maintainer): the week's time left once, at the end of the day - not with every "Announce today"."""
        v = TachoVoice(pack=True)
        st = {"known": True, "drive_left_signed": 5, "day": 655, "day_max": 660, "resting": False,
              "since_day_start": 700, "since_week_start": 0}
        v.tick(st, False, None, 840, 4200)
        self.assertFalse(v.day_over)
        v.tick({**st, "day": 661, "drive_left_signed": -1}, False, None, 840, 4200)
        self.assertTrue(v.day_over)                     # today's driving time used up
        v.tick({**st, "day": 662, "drive_left_signed": -2}, False, None, 840, 4200)
        self.assertFalse(v.day_over)                    # only the tick that crossed it
        v.tick({**st, "day": 600, "since_day_start": 845}, False, None, 840, 4200)
        self.assertTrue(v.day_over)                     # the shift is over
        self.assertEqual(v.week({"week_max": 4200, "week": 4100}), ["tacho_intro_week_left", "tacho_time_100"])
        self.assertEqual(v.info({"day_max": 660, "day": 600, "week_max": 4200, "week": 4100}, week=False),
                         ["tacho_intro_day_left", "tacho_time_60"])
        files = TachoVoice()
        self.assertEqual(files.week({"week_max": 4200, "week": 4080}),
                         ["sound_time_oneweekdt", "sound_time_remains", "sound_time_h2"])

    def test_the_week_is_said_once_per_working_day(self):
        from types import SimpleNamespace
        from companion.tacho_ui import TachoMixin
        from companion.tachograph import Tachograph, TachoConfig

        played, toasts = [], []
        host = SimpleNamespace(settings={}, tacho=Tachograph(TachoConfig()), voice=TachoVoice(pack=True),
                               announcer=SimpleNamespace(play=played.append),
                               t=lambda k, **kw: k, _toast=toasts.append, _log=lambda m: None)
        host.settings = SimpleNamespace(get=lambda k, d=None: {"tacho_week_when": "day_end"}.get(k, d))
        host.tacho.update(10, 5); host.tacho.update(300, 5)
        say = lambda: TachoMixin._tacho_week_headsup(host)  # noqa: E731
        host._tacho_week_mode = lambda: TachoMixin._tacho_week_mode(host)
        say(); say()
        self.assertEqual(len(played), 1)
        self.assertEqual(played[0][0], "tacho_intro_week_left")
        self.assertEqual(toasts, ["tacho_week_left"])
        host.settings = SimpleNamespace(get=lambda k, d=None: {"tacho_week_when": "off"}.get(k, d))
        host._week_said_for = "another day"
        say()
        self.assertEqual(len(played), 1)

    def test_the_announcer_finds_a_take_in_the_tacho_folder(self):
        d = Path(tempfile.mkdtemp())
        for n in (1, 2):
            (d / f"tacho_drive_left_10_{n}.wav").write_bytes(b"x")
        (d / "tacho_drive_left_100_1.wav").write_bytes(b"x")
        a = Announcer(Path(tempfile.mkdtemp()))
        a.tacho_dir = d
        self.assertIn(a._find("tacho_drive_left_10").name, ("tacho_drive_left_10_1.wav", "tacho_drive_left_10_2.wav"))
