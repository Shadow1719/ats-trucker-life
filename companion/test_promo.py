"""0.74.26: the promo module - the welcome once, then a pop-up only after a drive ended and enough play, rotating."""
import random
import unittest

from companion import promo
from companion.promo import DRIVE_MIN_S, PARKED_S, PLAY_GAP_S, PromoClock


def drive(clock, secs, step=1.0, moving=True):
    out = []
    t = 0.0
    while t < secs:
        p = clock.tick(step, True, moving)
        if p:
            out.append(p)
        t += step
    return out


class PromoTests(unittest.TestCase):
    def test_the_welcome_comes_once_then_one_at_every_start(self):
        c = PromoClock(rng=random.Random(1))
        self.assertEqual(c.tick(1, False, False)["kind"], "welcome")
        self.assertIsNone(c.tick(1, False, False))
        again = PromoClock(c.state(), rng=random.Random(1))                 # the next start of the app
        self.assertEqual(again.tick(1, False, False)["kind"], "spot")      # 2026-11-05: an addon spotlight at start
        self.assertIsNone(again.tick(1, False, False))

    def test_never_while_driving_only_after_the_drive(self):
        c = PromoClock({"welcomed": True}, rng=random.Random(2))
        c.started = True
        self.assertEqual(drive(c, PLAY_GAP_S + 60, step=5.0), [])          # hours of driving: nothing
        got = drive(c, PARKED_S + 5, step=5.0, moving=False)               # parked a while: one
        self.assertEqual(len(got), 1)
        self.assertIn(got[0]["kind"], ("link", "spot"))
        self.assertIn(got[0]["link"], promo.ORDER + ("addons",))

    def test_game_closed_ends_the_drive_too(self):
        c = PromoClock({"welcomed": True, "play_s": PLAY_GAP_S}, rng=random.Random(3))
        c.started = True
        drive(c, DRIVE_MIN_S + 10, step=5.0)
        self.assertIsNotNone(c.tick(1, False, False))

    def test_a_short_drive_or_little_play_gives_nothing(self):
        c = PromoClock({"welcomed": True, "play_s": PLAY_GAP_S}, rng=random.Random(4))
        c.started = True
        drive(c, DRIVE_MIN_S / 2, step=5.0)
        self.assertIsNone(c.tick(1, False, False))                         # 10 min: not a drive
        c = PromoClock({"welcomed": True, "play_s": 0}, rng=random.Random(4))
        c.started = True
        drive(c, DRIVE_MIN_S + 10, step=5.0)
        self.assertIsNone(c.tick(1, False, False))                         # not enough play since the last one

    def test_the_links_rotate_and_a_line_never_repeats_back_to_back(self):
        c = PromoClock({"welcomed": True}, rng=random.Random(5))
        seen = [c.next_popup() for _ in range(9)]
        links = [p["link"] for p in seen]
        self.assertTrue(all(a != b for a, b in zip(links, links[1:])))
        self.assertEqual(set(links), {"addons", "discord", "patreon", "youtube"})   # "spot" opens the Addons tab
        self.assertIsNone(promo.url_for("addons"))                                  # a page of the app, not a URL
        self.assertTrue(all(p["text"] and p["title"] and p["button"] for p in seen))
        self.assertFalse(any("full version" in (p["text"] + p["title"]).lower() for p in seen))

    def test_the_spotlight_is_a_real_addon_never_twice_in_a_row(self):
        c = PromoClock({"welcomed": True}, rng=random.Random(7))
        pool = {a["id"] for a in promo.spot_pool()}
        self.assertNotIn("test_addon", pool)
        spots = [c.next_spot() for _ in range(40)]
        ids = [s["addon"] for s in spots]
        self.assertTrue(set(ids) <= pool)
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))
        self.assertGreater(len(set(ids)), 5)                                        # variety, not the same few
        paid = next(s for s in spots if s["paid"])
        self.assertTrue(paid["features"] and paid["badge"].startswith("Paid"))
        again = PromoClock(c.state(), rng=random.Random(7))
        self.assertEqual(again.last_spot, ids[-1])                                  # remembered across starts

    def test_no_full_version_left_in_the_texts(self):
        texts = [t for lines in promo.LINES.values() for t in lines] + list(promo.BARS) + [promo.WELCOME]
        self.assertFalse(any("full version" in t.lower() for t in texts))

    def test_links_file_wins_but_only_https(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.json"
            f.write_text(json.dumps({"links": {"discord": "https://discord.gg/x", "youtube": "javascript:x"}}), encoding="utf-8")
            got = promo.links(f)
        self.assertEqual(got["discord"], "https://discord.gg/x")
        self.assertEqual(got["youtube"], promo.LINKS["youtube"])
        self.assertEqual(promo.links(Path("nope.json")), promo.LINKS)


class SupporterTests(unittest.TestCase):
    """2026-11-05 (the maintainer: "a Patreon supporter gets no 'ads' at all")."""

    def app(self, supporter: bool):
        from unittest import mock
        from companion.promo_ui import PromoMixin

        class App(PromoMixin):
            def __init__(self):
                self.settings = mock.Mock()
                self.settings.get.return_value = None
                self.logs = []

            def _log(self, m):
                self.logs.append(m)

            def _addons_data(self):
                return "x"
        a = App()
        self.patch = mock.patch("companion.early_access.lab", return_value=supporter)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.edition = mock.patch("companion.edition.edition", return_value="base")
        self.edition.start()
        self.addCleanup(self.edition.stop)
        return a

    def test_a_supporter_gets_no_bar_and_no_pop_up(self):
        a = self.app(True)
        self.assertIsNone(a.promo_bar())
        a._web_promo = {"kind": "spot", "text": "x"}
        a._promo_tick()
        self.assertIsNone(a._web_promo)
        self.assertTrue(a.about_info()["supporter"])

    def test_a_free_user_gets_the_bar_with_the_addons(self):
        a = self.app(False)
        bar = a.promo_bar()
        self.assertIn(bar["text"], promo.BARS)
        self.assertEqual(a.promo_bar()["text"], bar["text"])                       # one line per start
        a._promo_tick()
        self.assertEqual(a._web_promo["kind"], "welcome")

    def test_browse_addons_is_a_one_shot_nav(self):
        a = self.app(False)
        self.assertTrue(a.promo_open("addons"))
        self.assertEqual(a._web_nav["page"], "addons")
        n = a._web_nav["n"]
        a.promo_answer("addons", addon="cb")
        self.assertEqual((a._web_nav["n"], a._web_nav["addon"]), (n + 1, "cb"))


class AddonTextsTests(unittest.TestCase):
    """2026-11-05: a paid addon brings its own texts (companion/addon_texts_<id>, written by build_paid_addons.py)."""

    def test_an_addon_texts_module_registers_and_a_missing_one_is_fine(self):
        import sys
        import types
        from companion import feature_addons, i18n
        mod = types.ModuleType("companion.addon_texts_zz_test")
        i18n_key = "zz_test_card_title"
        mod.__dict__["_run"] = lambda: i18n.register({i18n_key: "ZZ card"})
        sys.modules["companion.addon_texts_zz_test"] = mod
        try:
            mod._run()
            self.assertTrue(feature_addons.texts("zz_test"))
            self.assertEqual(i18n.tr(i18n_key), "ZZ card")
        finally:
            sys.modules.pop("companion.addon_texts_zz_test", None)
            i18n.STRINGS.pop(i18n_key, None)
        self.assertFalse(feature_addons.texts("no_such_addon"))


if __name__ == "__main__":
    unittest.main()
