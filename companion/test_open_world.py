"""2026-11-03 (open_world.py): one button opens every city and truck dealer of the profile played last - only with ATS
closed, never during a delivery, a binary save switches the game to text saves; the city table knows the dealers."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from companion import city_table, open_world
from companion.test_unlocks_fleet import SAVE

CITIES = {"helena": {"dealer": True}, "fresno": {"dealer": True}, "great_falls": {"dealer": False},
          "or21": {"dealer": False}}


class Host(open_world.OpenWorldMixin):
    def __init__(self, ats, data):
        self.api = type("Api", (), {"ats_dir": ats})()
        self.data_dir = data
        self.status, self.logs = [], []

    def t(self, key, **kw):
        return key + (" " + repr(sorted(kw.items())) if kw else "")

    def feature_status(self, fid, text=None):
        self.status.append((fid, text))

    def _log(self, m):
        self.logs.append(m)


class OpenWorldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.ats, self.data = root / "ats", root / "data"
        prof = self.ats / "profiles" / "4472756E6B"
        (prof).mkdir(parents=True)
        (prof / "profile.sii").write_text("SiiNunit\n{\n}\n")
        self.old = prof / "save" / "1" / "game.sii"
        self.new = prof / "save" / "autosave" / "game.sii"
        for i, g in enumerate((self.old, self.new)):
            g.parent.mkdir(parents=True)
            g.write_bytes(SAVE.encode())
            os.utime(g, (time.time() - 100 + i * 50,) * 2)
        self.host = Host(self.ats, self.data)
        p = mock.patch("companion.updater.ats_running", lambda: False)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(city_table, "load", lambda d: CITIES)
        p.start()
        self.addCleanup(p.stop)

    def press(self, action):
        self.assertTrue(self.host._act_open_world("open_world", action, None))
        return self.host.status[-1][1]

    def test_unlock_everything_opens_the_cities_and_dealers_of_the_newest_save(self):
        self.assertIn("opow_preview_text", self.press("opow_preview"))
        self.assertIn("opow_done", self.press("opow_apply"))
        text = self.new.read_bytes().decode("utf-8")
        for city in ("fresno", "great_falls", "or21"):
            self.assertIn(f": {city}\r\n", text.split("visited_cities_count")[0])
        self.assertIn(" unlocked_dealers: 2\r\n", text)                 # helena + fresno: the cities with a dealer
        self.assertIn(" visited_cities: 1\r\n", self.old.read_bytes().decode("utf-8"))   # the older save untouched
        self.assertEqual(len(list(self.new.parent.glob("game.sii.editor-*.bak"))), 1)

    def test_refused_while_ats_runs_or_during_a_delivery(self):
        with mock.patch("companion.updater.ats_running", lambda: True):
            self.assertEqual(self.press("opow_apply"), "web_ats_running")
        busy = SAVE.replace(" current_job: null", " current_job: _nameless.9")
        self.new.write_bytes(busy.encode())
        self.assertEqual(self.press("opow_apply"), "opow_busy")
        self.assertEqual(self.new.read_bytes(), busy.encode())

    def test_a_binary_save_switches_the_game_to_text_saves(self):
        self.new.write_bytes(b"ScsC" + bytes(64))
        with mock.patch("companion.scs_container.is_scsc", lambda raw: True), \
                mock.patch("companion.scs_container.decode", lambda raw: (b"BSII", None)), \
                mock.patch("companion.scs_container.payload_kind", lambda p: "binary_bsii"), \
                mock.patch("companion.save_format.ensure_text") as ensure:
            self.assertEqual(self.press("opow_apply"), "opow_binary")
        ensure.assert_called_once()

    def test_no_profile_no_save(self):
        self.assertEqual(Host(self.ats / "nothing", self.data)._act_open_world("open_world", "opow_apply", None), True)
        self.assertFalse(self.host._act_open_world("open_world", "something_else", None))

    def test_the_city_table_knows_which_cities_have_a_truck_dealer(self):
        text = ("city_data: city.helena {\n city_name: \"Helena\"\n country: montana\n vehicle_brands[]: kenworth\n}\n"
                "city_data: city.or21 {\n city_name: \"Rest\"\n country: oregon\n}\n")
        got = city_table.parse(text)
        self.assertTrue(got["helena"]["dealer"])
        self.assertFalse(got["or21"]["dealer"])


if __name__ == "__main__":
    unittest.main()
