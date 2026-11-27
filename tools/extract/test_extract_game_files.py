"""The gaming-PC extractor copies only the allowed text files and reports the rest (run: python -m pytest tools/extract)."""
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("ex", Path(__file__).with_name("extract_game_files.py"))
ex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ex)


def make_zip(path: Path, files: dict):
    with zipfile.ZipFile(path, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)


class ExtractTests(unittest.TestCase):
    def test_only_allowed_paths(self):
        ok = ("def/world/semaphore_profile.sii", "def/world/semaphore_profile.dlc_tx.sii", "def/world/traffic_rules.sii",
              "def/vehicle/physics_interior_camera.sii", "def/world/trigger_action.sii", "def/env_data.sii",
              "def/climate/default/nice.sii")
        no = ("def/world/traffic_rules_spawn.sui", "def/vehicle/truck/x.sii", "def/world/city.sii", "map/usa.mbd",
              "model/truck.pmg", "def/climate/default/sky.tobj", "def/world/semaphore_profile.sui")
        self.assertTrue(all(ex.match(p) for p in ok), [p for p in ok if not ex.match(p)])
        self.assertFalse([p for p in no if ex.match(p)])

    def test_run_copies_reports_and_never_touches_the_rest(self):
        root = Path(tempfile.mkdtemp())
        ats = root / "steamapps" / "common" / "ATS"
        ats.mkdir(parents=True)
        make_zip(ats / "def.scs", {"def/world/semaphore_profile.sii": "SiiNunit {}", "def/world/city.sii": "x",
                                   "def/world/trigger_action.sii": "trigger_action : trig_action.weigh {}"})
        (ats / "dlc_broken.scs").write_bytes(b"XXXXnot an archive")
        ws = root / "steamapps" / "workshop" / "content" / "270880" / "2164516577"
        ws.mkdir(parents=True)
        make_zip(ws / "universal.scs", {"def/world/semaphore_profile.sii": "mod lights"})
        mods = root / "mod"
        mods.mkdir()
        make_zip(mods / "coast_to_coast_v2.scs", {"def/world/traffic_rules.sii": "rules"})
        make_zip(mods / "some_truck_mod.scs", {"def/world/traffic_rules.sii": "not a map mod"})
        log = root / "game.log.txt"
        log.write_text("[mods] Active local mod coast_to_coast_v2 (x)\n[mods] Active local mod some_truck_mod (y)\n")
        out = root / "out"
        before = sorted(p.as_posix() for p in ats.rglob("*"))
        rep = ex.run(ats, mods, log, out, ["2164516577", "3032249211"], list_only=False)
        self.assertEqual(sorted(p.as_posix() for p in ats.rglob("*")), before)          # the game folder untouched
        got = sorted(f"{c['archive']}/{c['file']}" for c in rep["copied"])
        self.assertEqual(got, ["def.scs/def/world/semaphore_profile.sii", "def.scs/def/world/trigger_action.sii",
                               "mod_coast_to_coast_v2.scs/def/world/traffic_rules.sii",
                               "ws_2164516577/universal.scs/def/world/semaphore_profile.sii"])
        self.assertTrue((out / "def.scs" / "def/world/semaphore_profile.sii").is_file())
        self.assertFalse((out / "def.scs" / "def/world/city.sii").exists())
        broken = [a for a in rep["archives"] if a["archive"] == "dlc_broken.scs"][0]
        self.assertTrue(broken["status"].startswith("unreadable"))
        self.assertTrue(any("3032249211" in n for n in rep["notes"]))                       # missing Workshop item
        self.assertIn("daylight", rep["missing_topics"])
        self.assertIn("Nothing found for", (out / "REPORT.md").read_text())

    def test_list_mode_writes_nothing(self):
        root = Path(tempfile.mkdtemp())
        ats = root / "ATS"
        ats.mkdir()
        make_zip(ats / "def.scs", {"def/world/traffic_rules.sii": "r"})
        out = root / "out"
        rep = ex.run(ats, root / "nomods", root / "nolog.txt", out, [], list_only=True)
        self.assertEqual([c["file"] for c in rep["copied"]], ["def/world/traffic_rules.sii"])
        self.assertFalse(out.exists())
        self.assertTrue(any("map mods skipped" in n for n in rep["notes"]))

    def test_workshop_round_reads_unpacked_folders_text_only(self):
        """Round 2: only the Workshop items; loose files listed by name, plain-text SII copied, binary SII skipped."""
        root = Path(tempfile.mkdtemp())
        ats = root / "steamapps" / "common" / "ATS"
        ats.mkdir(parents=True)
        make_zip(ats / "def.scs", {"def/world/traffic_rules.sii": "SiiNunit {}"})
        ws = root / "steamapps" / "workshop" / "content" / "270880"
        stop = ws / "3032249211"
        (stop / "universal" / "def" / "world").mkdir(parents=True)
        (stop / "universal" / "def" / "world" / "traffic_rules.cstop.sii").write_text("SiiNunit { a }")
        (stop / "universal" / "def" / "world" / "semaphore_profile.sii").write_bytes(b"ScsC\x01\x02encrypted")
        (stop / "universal" / "def" / "world" / "deep").mkdir()
        (stop / "universal" / "def" / "world" / "deep" / "x.sii").write_text("SiiNunit { deep }")
        (stop / "universal" / "map").mkdir()
        (stop / "universal" / "map" / "usa.mbd").write_bytes(b"\x00\x01")
        (stop / "manifest.sii").write_text("SiiNunit { mod_package : .package_name {} }")
        (stop / "preview.jpg").write_bytes(b"\xff\xd8")
        dn = ws / "1247532088"
        dn.mkdir(parents=True)
        make_zip(dn / "daynight.scs", {"def/env_data.sii": "SiiNunit { env }", "manifest.sii": "SiiNunit {}"})
        out = root / "out"
        before = sorted(p.as_posix() for p in ws.rglob("*"))
        listed = ex.run(ats, root / "nomods", root / "nolog.txt", out, ["3032249211", "1247532088"], list_only=True,
                        workshop_only=True)
        self.assertFalse(out.exists())
        rep = ex.run(ats, root / "nomods", root / "nolog.txt", out, ["3032249211", "1247532088"], list_only=False,
                     workshop_only=True)
        self.assertEqual(sorted(p.as_posix() for p in ws.rglob("*")), before)           # Workshop untouched
        got = sorted(f"{c['archive']}/{c['file']}" for c in rep["copied"])
        self.assertEqual(got, ["ws_1247532088/daynight.scs/def/env_data.sii", "ws_1247532088/daynight.scs/manifest.sii",
                               "ws_3032249211/files/manifest.sii",
                               "ws_3032249211/files/universal/def/world/traffic_rules.cstop.sii"])
        self.assertEqual(len(listed["copied"]), 5)                     # the binary one is listed, then skipped
        self.assertTrue(any("not plain-text" in s["why"] for s in rep["skipped"]))
        self.assertNotIn("def.scs", [a["archive"] for a in rep["archives"]])
        inv = {f["file"] for f in rep["inventory"]["3032249211"]}
        self.assertIn("universal/map/usa.mbd", inv)
        self.assertIn("preview.jpg", inv)
        self.assertFalse((out / "ws_3032249211/files/universal/map/usa.mbd").exists())
        self.assertIn("every loose file", (out / "REPORT.md").read_text())


if __name__ == "__main__":
    unittest.main()
