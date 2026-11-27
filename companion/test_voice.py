import tempfile
import unittest
from pathlib import Path

from companion.voice import DEFAULT_MAP, TachoVoice, expand, load_sound_map, speak_minutes


def st(day=0, left=600, resting=False, since_day=0, since_week=0):
    return {"known": True, "day": day, "drive_left_signed": left, "resting": resting,
            "since_day_start": since_day, "since_week_start": since_week,
            "day_max": 660, "week": 100, "week_max": 4200, "two_weeks": 100, "two_weeks_max": 8400}


class VoiceTests(unittest.TestCase):
    def test_speak_minutes(self):
        self.assertEqual(speak_minutes(192), ["sound_time_h3", "sound_time_m12"])
        self.assertEqual(speak_minutes(120), ["sound_time_h2"])
        self.assertEqual(speak_minutes(-35), ["sound_time_minus", "sound_time_m35"])
        self.assertEqual(speak_minutes(0), ["sound_time_m0"])

    def test_threshold_crossings_fire_once(self):
        v = TachoVoice()
        self.assertEqual(v.tick(st(day=200, left=125), False, None, 1440, 11520), [])
        out = v.tick(st(day=245, left=85), False, None, 1440, 11520)
        self.assertIn(["sound_tacho", "sound_tacho_120"], out)
        self.assertIn(["sound_tacho", "sound_tacho_90"], out)
        self.assertIn(["sound_driving_240"], out)
        self.assertEqual(v.tick(st(day=246, left=84), False, None, 1440, 11520), [])
        self.assertIn(["sound_tacho", "sound_tacho_-30"], v.tick(st(day=700, left=-31), False, None, 1440, 11520))

    def test_speeding_limit_change_reset_shift_and_week(self):
        v = TachoVoice()
        v.tick(st(day=300, since_day=1400, since_week=11500), False, 55, 1440, 11520)
        out = v.tick(st(day=0, resting=True, since_day=1450, since_week=11530), True, 65, 1440, 11520)
        for expected in (["speed_warning"], ["sound_speed", "sound_speed_65"], ["sound_reset"],
                         ["sound_time_endofshift"], ["sound_time_endofweek"]):
            self.assertIn(expected, out)
        self.assertNotIn(["speed_warning"], v.tick(st(), True, 65, 1440, 11520))   # only when it starts

    def test_info_sequence_and_files(self):
        info = TachoVoice().info(st(day=468))
        # current day only (week / two weeks are shown as text, not spoken)
        self.assertEqual(info, ["sound_time_remains", "sound_time_h3", "sound_time_m12", "sound_time_fulldaydt"])
        self.assertEqual(expand(["sound_speed_{limit}"], limit=55), ["sound_speed_55"])
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "sounds"
            self.assertEqual(load_sound_map(folder), DEFAULT_MAP)
            self.assertTrue((folder / "README.txt").is_file() and (folder / "sound_map.json").is_file())

    def test_the_week_can_be_left_out(self):
        # 0.74.20 (the maintainer: "I don't care how much is left of the week")
        v = TachoVoice(pack=True)
        self.assertIn("tacho_intro_week_left", v.info(st(day=468)))
        self.assertEqual([x for x in v.info(st(day=468), week=False) if "week" in x], [])

class GameSoundSinkTests(unittest.TestCase):
    """2026-11-09 (RULES 4.9): with the game there, the announcer's sounds go to the game's 3D sound, one place each."""

    def test_the_sink_plays_and_windows_does_not(self):
        import io
        import wave
        from companion import voice
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(bytes(160))
        got = []
        a = voice.Announcer.__new__(voice.Announcer)
        a.sink = lambda data, kind: got.append(kind) or 0.0
        self.assertTrue(a._sunk(buf.getvalue(), "dash"))
        self.assertEqual(got, ["dash"])
        a.sink = lambda data, kind: None                               # no game: Windows plays it
        self.assertFalse(a._sunk(buf.getvalue(), "driver"))

    def test_places(self):
        from companion.voice import sound_place
        self.assertEqual(sound_place("tacho_drive_left_120", "tacho"), "dash")
        self.assertEqual(sound_place("phone_note", "actions"), "phone")
        self.assertEqual(sound_place("act_meal_2", "actions"), "driver")


if __name__ == "__main__":
    unittest.main()


class HotkeyTests(unittest.TestCase):
    def test_key_names(self):
        from companion.hotkey import key_to_vk
        self.assertEqual(key_to_vk("`"), 0xC0)
        self.assertEqual(key_to_vk("F9"), 0x78)
        self.assertEqual(key_to_vk("k"), ord("K"))
        self.assertEqual(key_to_vk("numpad5"), 0x65)
        self.assertIsNone(key_to_vk("nope"))

    def test_remaining_announcement(self):
        self.assertEqual(TachoVoice().remaining(st(left=192)), ["sound_time_remains", "sound_time_h3", "sound_time_m12"])
