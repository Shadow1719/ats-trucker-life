"""The Generate's progress line (0.74.23.10): the text bar, and which parts count as done (settings_store's
_bundle_parts_done / _bundle_progress with a stub app)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from companion import mod_bundle as mb
from companion import our_mods as om
from companion.actions_mods import ModsActionsMixin
from companion.settings_store import SettingsMixin


class BarTest(unittest.TestCase):
    def test_bar(self):
        self.assertEqual(om.progress_bar(0, 13), "░" * 12)
        self.assertEqual(om.progress_bar(13, 13), "▓" * 12)
        self.assertEqual(om.progress_bar(4, 13), "▓▓▓▓" + "░" * 8)
        self.assertEqual(om.progress_bar(5, 0), "▓" * 12)
        self.assertEqual(len(om.progress_bar(7, 9, 20)), 20)


class _Settings(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)

    def set(self, k, v):
        self[k] = v


class _Root:
    def __init__(self):
        self.scheduled = []

    def after(self, ms, fn):
        self.scheduled.append((ms, fn))


class _App(SettingsMixin, ModsActionsMixin):      # 0.74.26: the bundle code lives in actions_mods
    def __init__(self):
        self.settings = _Settings()
        self.root = _Root()
        self.status = {}
        self._log_lines = []

    def t(self, key, **kw):
        return key + ("(" + ",".join(f"{k}={v}" for k, v in kw.items()) + ")" if kw else "")

    def _log(self, line):
        self._log_lines.append(line)

    def feature_status(self, fid, text=None):
        if text is not None:
            self.status[fid] = text
        return self.status.get(fid, "")

    def _bundle_status(self):
        self.status["bundle"] = "LIST"


class ProgressTest(unittest.TestCase):
    def test_done_pending_and_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts = Path(tmp) / "parts"
            mods = Path(tmp) / "mod"
            parts.mkdir()
            mods.mkdir()
            app = _App()
            app._bundle_started = time.time()
            app._bundle_made = ["economy", "light", "smoke", "rstop"]
            app._bundle_log_from = 0
            app.settings["rstop_preset"] = "game"             # nothing to build: counts as done
            with mock.patch.object(mb, "parts_dir", return_value=parts), mock.patch.object(mb, "MODS", mods):
                done, pending = app._bundle_parts_done()
                self.assertEqual((done, pending), (["rstop"], ["economy", "light", "smoke"]))
                app._log("Settings: light_apply -> x")
                app._bundle_progress()
                self.assertTrue(app.status["bundle"].startswith("bundle_progress(bar=▓▓▓░░░░░░░░░,n=1,t=4,pct=25,now="))
                self.assertIn("\nSettings: light_apply -> x", app.status["bundle"])
                self.assertEqual(app.root.scheduled[-1][0], 700)
                for f in ("zz_trucker_life_economy.scs", "zz_trucker_life_light.scs", "zz_trucker_life_smoke.scs"):
                    (parts / f).write_bytes(b"PK")
                app._bundle_progress()
                self.assertTrue(app.status["bundle"].startswith("bundle_finished(n=4,s="))
                self.assertEqual(app.root.scheduled[-1][0], 1200)      # then the per-part list
                self.assertTrue(any("generated 4 parts" in ln for ln in app._log_lines))
                # a file older than the start does not count
                old = parts / "zz_trucker_life_economy.scs"
                os.utime(old, (app._bundle_started - 100, app._bundle_started - 100))
                self.assertIn("economy", app._bundle_parts_done()[1])

    def test_an_unchanged_sky_is_done_without_a_new_file(self):
        # 0.74.23.25 (the maintainer: "13 / 14 parts - building: Storm skies" for minutes): the sky build wrote nothing (the
        # same sky as before), so no new file - its own "done" counts
        with tempfile.TemporaryDirectory() as tmp:
            parts, mods = Path(tmp) / "parts", Path(tmp) / "mod"
            parts.mkdir()
            mods.mkdir()
            sky = mods / "zz_trucker_life_sky.scs"
            sky.write_bytes(b"PK")
            app = _App()
            app._bundle_started = time.time() + 100                # the sky file is older than this Generate
            app._bundle_made = ["skies"]
            with mock.patch.object(mb, "parts_dir", return_value=parts), mock.patch.object(mb, "MODS", mods):
                self.assertEqual(app._bundle_parts_done(), ([], ["skies"]))
                app._bundle_done_ids = {"skies"}
                self.assertEqual(app._bundle_parts_done(), (["skies"], []))


if __name__ == "__main__":
    unittest.main()
