"""0.78.3: an addon update downloaded while the app runs goes in at the next start; a data pack whose folder is gone
comes again; the skies without pictures; the core's walk eye on every drawn frame."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import addons
from companion.test_addons import FILES, PUBLIC, package
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parent


class StagedAddonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_running_app_keeps_its_files_until_the_next_start(self):
        addons.install(package(self.root / "a.tladdon", FILES), self.data, public=PUBLIC)
        addons.install(package(self.root / "b.tladdon", {**FILES, "runtime/pythonw.exe": b"MZ2"}, {"version": "1.2.4"}),
                       self.data, public=PUBLIC, defer=True)
        exe = self.data / "addons" / "dev" / "runtime" / "pythonw.exe"
        self.assertEqual(exe.read_bytes(), b"MZ")                       # the loaded one untouched
        self.assertEqual(addons.installed(self.data, public=PUBLIC)[0]["version"], "1.2.3")
        self.assertEqual(addons.apply_staged(self.data), ["dev"])       # the next start
        self.assertEqual(exe.read_bytes(), b"MZ2")
        self.assertEqual(addons.installed(self.data, public=PUBLIC)[0]["version"], "1.2.4")
        self.assertEqual(addons.apply_staged(self.data), [])

    def test_a_first_install_is_not_staged(self):
        addons.install(package(self.root / "a.tladdon", FILES), self.data, public=PUBLIC, defer=True)
        self.assertEqual(addons.installed(self.data, public=PUBLIC)[0]["version"], "1.2.3")


class PackAgainTests(unittest.TestCase):
    def test_a_pack_marked_done_but_gone_comes_again(self):
        from companion import updater
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("sky_pairs/sky_storm_a.dds", b"DDS")
            raw = buf.getvalue()
            (data / "datapacks.json").write_text(json.dumps(["sky_pairs.datapack.zip"]), encoding="utf-8")
            u = updater.Updater.__new__(updater.Updater)
            u.data_dir = data
            u.refused = []
            u.fetch = lambda url, token, accept: raw
            u.unsigned_ok = lambda: True
            got = u.install_packs([{"name": "sky_pairs.datapack.zip", "url": "x"}], None)
            self.assertEqual(got, ["sky_pairs.datapack.zip"])
            self.assertTrue((data / "sky_pairs" / "sky_storm_a.dds").is_file())
            self.assertEqual(u.install_packs([{"name": "sky_pairs.datapack.zip", "url": "x"}], None), [])   # there now


class CoreWalkTests(unittest.TestCase):
    def test_the_eye_on_every_drawn_frame(self):
        src = core_source()
        self.assertIn("out->OnUpdate = OnUpdateFrame;", src)
        self.assertIn("void OnUpdateFrame() {", src)
        self.assertIn('"smooth: "', src)


if __name__ == "__main__":
    unittest.main()
