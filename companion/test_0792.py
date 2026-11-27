"""0.79.2 (the maintainer 2026-11-06): "Low sun ahead - lower your sun visor" in the dark - the warning used ATS's 21 June
while the daylight mod had given the game 2 November; the map and the warning now share the game's date."""
import unittest
from pathlib import Path

from companion import sun_glare

SRC = (Path(__file__).parent / "live_ui.py").read_text(encoding="utf-8")


class GlareDateTests(unittest.TestCase):
    def test_the_same_hour_is_low_sun_in_june_and_night_in_november(self):
        # 20:00 local (summer time), latitude 46 (Portland, OR), heading 295: 21 June = low sun ahead
        june = sun_glare.glare(20 * 60, 46.0, 295.0, 172)
        nov = sun_glare.glare(20 * 60, 46.0, 295.0, 306)
        self.assertGreater(june, 0.25)
        self.assertEqual(nov, 0.0)
        self.assertLess(sun_glare.sun(20 * 60, 46.0, 306)[0], 0.0)      # under the horizon in November

    def test_the_warning_and_the_map_take_the_game_date_from_one_place(self):
        tick = SRC.split("def _glare_tick(self):")[1].split("def _live_tick")[0]
        self.assertIn("doy = self._game_light_doy()", tick)
        self.assertIn("sun_glare.glare(gm, ll[0], b, doy)", tick)
        self.assertIn("sun_glare.side(gm, ll[0], b, doy)", tick)
        self.assertIn("map_dusk(d.get(\"game.time\"), ll[0] if ll else None, self._game_light_doy())", SRC)


class DockWaitExplainedTests(unittest.TestCase):
    """the maintainer 2026-11-06: two dock skips "for no reason" - "if the game had explained it the way you did, I would have
    understood". The note says why, until when, how long each part, in all."""

    def test_the_text_says_why_until_when_and_how_long(self):
        from companion.i18n import STRINGS
        en = STRINGS["wait_why_gate"][0].format(w="Unloading", f="retail DC", o="06:00", g="7 h 06 min",
                                                 x="unloading", l="3 h 47 min", d="10 h 53 min")
        self.assertEqual(en, "Unloading at the retail DC. The dock is closed until 06:00 - you wait 7 h 06 min, then "
                             "unloading takes 3 h 47 min. 10 h 53 min in all: the clock moves on now.")

    def test_the_wait_uses_it_and_shows_it_long_enough(self):
        src = (Path(__file__).parent / "waits_ui.py").read_text(encoding="utf-8")
        start = src.split("def _wait_start")[1].split("def waits_no_loads")[0]
        self.assertIn('"wait_why_gate"', start)
        self.assertIn('self.t("wait_title"), text, "info", 20)', start)
        from companion.waits_ui import _hm
        self.assertEqual((_hm(426), _hm(45), _hm(653)), ("7 h 06 min", "45 min", "10 h 53 min"))

    def test_the_credit_toast_does_not_repeat_its_label(self):
        src = (Path(__file__).parent / "actions_economy.py").read_text(encoding="utf-8")
        self.assertIn('self._toast(item.get("why") or f"+${item[\'dollars\']:,}", "money", "money", label, "good")', src)
        self.assertNotIn('self._toast(f"{label}: +${item[\'dollars\']:,}"', src)


class LiveWeatherInGameTests(unittest.TestCase):
    """the maintainer 2026-11-06: no rain under a huge radar cloud - "Also in LIVE mode" was off; "default ON"."""

    def test_on_by_default_everywhere(self):
        from companion.app_settings import DEFAULTS
        from companion.game_weather import ControlConfig
        from companion.tiers import BASE_FIRST_ON
        self.assertIs(DEFAULTS["wx_apply_live"], True)
        self.assertIs(ControlConfig().apply_live, True)
        self.assertIn("wx_apply_live", BASE_FIRST_ON)

    def test_turned_on_once_for_everybody(self):
        # 2026-11-10 (refactor): the migrations left host.py for migrations.py - tested by running them now
        from companion.migrations import startup_migrations

        class S(dict):
            def set(self, k, v):
                self[k] = v
        s = S(wx_apply_live=False)
        startup_migrations(s)
        self.assertIs(s["wx_apply_live"], True)
        self.assertIs(s["wx_live_on_v1"], True)
        s["wx_apply_live"] = False                      # turned off by the player afterwards: stays off
        startup_migrations(s)
        self.assertIs(s["wx_apply_live"], False)


if __name__ == "__main__":
    unittest.main()
