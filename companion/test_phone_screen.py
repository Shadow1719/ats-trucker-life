"""0.73.23: the phone on the cab accessory (probe 0.8.8 PHONESCREEN) follows the phone mode setting."""
import unittest

from companion.app_settings import DEFAULTS
from companion.phone import Phone


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


class PhoneScreenTests(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from companion import phone
        p = mock.patch.object(phone, "phone_mod_present", lambda: True)
        p.start()
        self.addCleanup(p.stop)

    def sent(self, mode):
        out = []
        Phone(S(hud_phone_mode=mode), lambda line: out.append(line) or True).config()
        return [ln for ln in out if ln.startswith("PHONESCREEN")]

    def test_the_accessory_shows_the_phone_in_every_mode(self):
        # accessory: the real phone there instead of the drawn one; screen / cab (the maintainer: "the cab phone is a blue
        # screen"): mirrored on the accessory too (2), the drawn phone stays; 0.74.23.23: no off switch any more -
        # an old saved "hud_enabled": false changes nothing
        self.assertEqual(self.sent("accessory"), ["PHONESCREEN 1 65"])
        # 0.74.25.57: the mirror (2) only when asked - its hooks are the prime suspect of the crashes after sleeping
        self.assertEqual(self.sent("screen"), ["PHONESCREEN 0 65"])
        self.assertEqual(self.sent("cab"), ["PHONESCREEN 0 65"])
        out = []
        Phone(S(hud_phone_mode="cab", phone_screen_mirror=True), lambda line: out.append(line) or True).config()
        self.assertIn("PHONESCREEN 2 65", out)
        self.assertTrue(any(ln.startswith("HUDCFG 1 ") for ln in out))
        from unittest import mock
        from companion import phone
        with mock.patch.object(phone, "phone_mod_present", lambda: False):
            self.assertEqual(self.sent("cab"), ["PHONESCREEN 0 65"])     # no accessory mod: no screen hook

    def test_the_radio_banners_make_no_sound(self):
        played = []
        p = Phone(S(hud_toasts=True, hud_n_road=True, hud_sound=True), lambda line: True, play=played.append)
        self.assertTrue(p.notify("road", "radio", "Radio", "Volume 25 %", "info", 2))
        self.assertEqual(played, [])                                    # the maintainer's Base test: a ping at every step
        p.notify("road", "bolt", "Mods", "rebuilt")
        self.assertEqual(played, ["phone_note"])

    def test_sent_once_and_again_after_a_reconnect(self):
        out = []
        p = Phone(S(hud_phone_mode="accessory"), lambda line: out.append(line) or True)
        p.config(); p.config()
        self.assertEqual(sum(ln.startswith("PHONESCREEN") for ln in out), 1)
        p.reset(); p.config()
        self.assertEqual(sum(ln.startswith("PHONESCREEN") for ln in out), 2)

    def test_brightness_goes_along(self):
        out = []
        Phone(S(hud_phone_mode="accessory", hud_phone_bright=30), lambda line: out.append(line) or True).config()
        self.assertIn("PHONESCREEN 1 30", out)

    def test_default_is_off(self):
        self.assertEqual(DEFAULTS.get("hud_phone_mode"), "screen")


if __name__ == "__main__":
    unittest.main()
