"""2026-11-08, his test of 0.80.0 - a regression test per in-game bug."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import actions_hours, app_settings, needs, probe_dashboard, res

ROOT = Path(__file__).resolve().parents[1]


class SplitFolderTests(unittest.TestCase):
    """the maintainer: verificatul rotilor nu mai are sunet. assets/needs lives in the Framework AND in Mechanical."""

    def test_dirs_gives_every_folder_find_only_the_first(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "framework"), Path(d, "addon")
            (a / "assets" / "needs").mkdir(parents=True)
            (b / "assets" / "needs").mkdir(parents=True)
            (b / "assets" / "needs" / "insp_thump_1.wav").write_bytes(b"x")
            with mock.patch.object(res, "roots", return_value=[a, b]):
                self.assertEqual(res.find("assets", "needs"), a / "assets" / "needs")
                self.assertEqual(res.dirs("assets", "needs"), [a / "assets" / "needs", b / "assets" / "needs"])
                self.assertEqual(res.find("assets", "needs", "insp_thump_1.wav").parent, b / "assets" / "needs")

    def test_the_thumps_and_the_icons_do_not_ask_for_the_folder(self):
        src = (ROOT / "companion" / "inspect_ui.py").read_text(encoding="utf-8")
        self.assertIn("res.find('assets', 'needs', 'insp_thump_1.wav').parent", src)
        self.assertIn('res.dirs("assets", "inventory")', (ROOT / "companion" / "inventory_ui.py").read_text(encoding="utf-8"))


class LongStopTests(unittest.TestCase):
    """the maintainer: al doilea stop. One refuel seen twice (508 l + 161 l) gave two long stops."""

    def app(self, n):
        class Session:
            _lock = mock.MagicMock()
            counts = {"derived_refuel": n}

        class App(actions_hours.HoursActionsMixin):
            settings = {"long_stop": True, "long_stop_chance": 100}
            needs = mock.Mock(level={})
            logs, toasts = [], []

            def t(self, k, **kw):
                return k

            def _log(self, s):
                self.logs.append(s)

            def _toast(self, *a):
                self.toasts.append(a)
        a = App()
        a._long_stop_seen = n - 1
        return a, Session

    def test_one_per_stop_until_the_truck_left(self):
        a, session = self.app(1)
        sent = []
        d = {"truck.speed": 0.0, "game.time": 100}
        with mock.patch.object(probe_dashboard, "session", session), \
                mock.patch.object(probe_dashboard, "send_command", side_effect=lambda l: sent.append(l) or True), \
                mock.patch.object(probe_dashboard, "skip_screen"), mock.patch.object(probe_dashboard, "skip_screen_off_later"):
            a._long_stop_tick(d)
            session.counts["derived_refuel"] = 2
            a._long_stop_tick(d)
            self.assertEqual(len([x for x in sent if x.startswith("SKIP")]), 1)
            a._long_stop_tick({"truck.speed": 20.0})             # drove away
            session.counts["derived_refuel"] = 3
            a._long_stop_tick(d)
            self.assertEqual(len([x for x in sent if x.startswith("SKIP")]), 2)


class NothingByItselfTests(unittest.TestCase):
    """the maintainer: nu e ok sa faca toate astea de unul singur. acum avem picoare si radial."""

    def test_a_stop_uses_nothing_by_default(self):
        n = needs.DriverNeeds(needs.NeedsConfig(consume_chance=100))
        n.set_cabin({"water"})
        t = 1000.0
        n.update(1000, 20, now=t)
        n.level["thirst"] = 95
        before = dict(n.stock), dict(n.carry)
        for _ in range(120):
            t += 1
            n.update(1000, 0, now=t)
        self.assertEqual((dict(n.stock), dict(n.carry)), before)

    def test_the_defaults_and_the_saved_settings_go_off(self):
        d = app_settings.DEFAULTS
        for k in ("shop_at_parking", "shop_after_sleep", "shop_at_refuel", "insp_auto_start"):
            self.assertIs(d[k], False, k)
        self.assertIn('for k in ("shop_at_parking", "shop_after_sleep", "insp_auto_start")',
                      (ROOT / "companion" / "migrations.py").read_text(encoding="utf-8"))   # 2026-11-10: out of host.py


class SkyTests(unittest.TestCase):
    def test_one_sky_kept_not_a_new_one_each_tick(self):
        src = (ROOT / "companion" / "sky_ui.py").read_text(encoding="utf-8")
        self.assertIn("self._sky_back = target", src)


class WaitingScreenTests(unittest.TestCase):
    def test_no_prompt_through_it_and_one_line_centred(self):
        src = (ROOT / "tools" / "spf-probe" / "hud_overlay.hpp").read_text(encoding="ascii")
        self.assertIn("if (g_skipfx.load() == SKX_OFF) {                     // 0.9.71", src)
        self.assertIn("tw > 0 && tw < wrap ? cx - tw / 2", src)


class PacksTests(unittest.TestCase):
    def test_the_packs_may_land_where_the_app_reads(self):
        from companion.updater import pack_path_ok
        for f in ("cb_library/lines_app.csv", "driver_voices/elevenlabs/cb/a.wav", "knock_audio/a.wav", "portraits/a.png"):
            self.assertTrue(pack_path_ok(f), f)


if __name__ == "__main__":
    unittest.main()
