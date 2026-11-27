import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard
from companion import tire_wear_bridge as tw
from companion.test_inspect import App


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def test_paths_and_install(self):
        self.assertEqual(tw.tire_wear_dir("ats", self.d), self.d / "American Truck Simulator" / "TireWear")
        self.assertFalse(tw.installed(None, "ats", self.d))
        plugins = self.d / "plugins"
        plugins.mkdir()
        (plugins / "ets2_tire_wear.dll").write_bytes(b"")
        self.assertTrue(tw.installed(plugins, "ats", self.d))

    def test_read_state(self):
        f = self.d / "s.txt"
        f.write_text("truck|volvo.vnl|AB123\t3\t0.82\ntrailer|scs.box|ZZ9\t5\t0.7\nbroken line\n\tx\n", encoding="utf-8")
        self.assertEqual(tw.read_state(f), {("truck", "truck|volvo.vnl|AB123"): (3, 0.82),
                                            ("trailer", "trailer|scs.box|ZZ9"): (5, 0.7)})
        self.assertEqual(tw.read_state(self.d / "none.txt"), {})

    def test_zone_of(self):
        self.assertEqual(tw.zone_of("truck", 1, ["steer_l", "steer_r"], []), "steer_r")
        self.assertEqual(tw.zone_of("trailer", 0, ["steer_l"], ["trailer_tires_l1"]), "trailer_tires_l1")
        self.assertEqual(tw.zone_of("truck", 9, ["steer_l"], []), "")

    def test_watcher_news_and_repairs(self):
        f = self.d / "s.txt"
        f.write_text("truck|a|b\t2\t0.9\n", encoding="utf-8")
        w = tw.Watcher(f)
        self.assertEqual(w.poll(), ([], []))                      # the first read only learns
        f.write_text("truck|a|b\t2\t0.9\ntrailer|c|d\t4\t0.7\n", encoding="utf-8")
        w.mtime = None
        self.assertEqual(w.poll(), ([("trailer", "trailer|c|d", 4)], []))
        f.write_text("", encoding="utf-8")
        w.mtime = None
        self.assertEqual(sorted(w.poll()[1]), [("trailer", "trailer|c|d", 4), ("truck", "truck|a|b", 2)])


class BookIntegrationTests(unittest.TestCase):
    def test_a_blown_tyre_is_red_at_the_next_stop(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = App()
        app.data_dir = Path(tmp.name)
        app._book_vid = lambda: "p|T1"
        f = Path(tmp.name) / "s.txt"
        f.write_text("truck|volvo|AB\t3\t0.9\n", encoding="utf-8")
        app._tw = tw.Watcher(f)
        app._tw.poll()
        with mock.patch.object(probe_dashboard, "state", {"data": {"game.time": 900}}):
            app._tw_apply({"wmap": ["steer_l", "steer_r", "drive_l", "drive_r"], "tmap": [], "trl": ""})
        self.assertEqual(app.insp_book().state("p|T1", "drive_r", 905)[0], "found")
        self.assertEqual(app.insp_book().state("p|T1", "drive_l", 905)[0], "never")


if __name__ == "__main__":
    unittest.main()
