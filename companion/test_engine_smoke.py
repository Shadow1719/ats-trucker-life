"""The engine smoke's fault model and MODGuard control (companion/engine_smoke.py)."""
import random
import tempfile
import unittest
from pathlib import Path

from companion import engine_smoke as es

MODDIR = "\r\n".join([
    "[Features]", "smoke=1", "",
    "[control]", "; Smoke style: real = realistic, classic = classic.", "smoke_model=real",
    "; Start showing smoke at this throttle level. 0.45 = 45%.", "smoke_throttle_threshold=0.45",
    "smoke_real_gain_pct=250", "smoke_real_bobtail_pct=50", "traffic_smoke_suppress=0",
    "conflict_list_url=https://example.invalid/list", "",
    "[resolver]", "target_unit_fragment=", ""])


class ModelTest(unittest.TestCase):
    def test_latch_after_sustain_then_repair(self):
        cfg = es.settings({"wear_on": 25, "wear_off": 20, "sustain_s": 3, "normal": False})
        m = es.Model(cfg, rng=random.Random(1))
        for _ in range(2):
            self.assertEqual(m.feed(0.4, 0.8, True, now=100.0)[3], 0.0)      # not yet
        self.assertIsNone(m.fault)
        rgba = m.feed(0.4, 0.8, True, now=103.0)
        self.assertIn(m.fault, es.COLOURS)
        self.assertEqual(m.since, 103.0)
        self.assertGreater(rgba[3], 0.0)
        self.assertEqual(rgba[:3], es.COLOURS[m.fault])
        fault = m.fault
        for _ in range(10):
            m.feed(0.5, 0.8, True)
        self.assertEqual(m.fault, fault)                                    # never re-rolled
        self.assertEqual(m.feed(0.22, 0.8, True)[3] >= 0, True)             # between off and on: stays
        self.assertEqual(m.fault, fault)
        self.assertEqual(m.feed(0.1, 0.8, True)[3], 0.0)                    # repaired
        self.assertIsNone(m.fault)

    def test_engine_off_and_no_telemetry(self):
        cfg = es.settings({"fault": "fuel", "sustain_s": 1})
        m = es.Model(cfg)
        m.feed(0.9, 1.0, True)
        self.assertEqual(m.fault, "fuel")
        self.assertEqual(m.feed(0.9, 1.0, False)[3], 0.0)
        self.assertEqual(m.feed(None, 1.0, True)[3], 0.0)
        self.assertEqual(m.fault, "fuel")

    def test_fuel_needs_demand_oil_shows_at_idle(self):
        fuel = es.Model(es.settings({"fault": "fuel", "sustain_s": 1}))
        oil = es.Model(es.settings({"fault": "oil", "sustain_s": 1}))
        for _ in range(8):
            f = fuel.feed(0.6, 0.0, True)
            o = oil.feed(0.6, 0.0, True)
        self.assertLess(f[3], 0.02)
        self.assertGreater(o[3], 0.05)
        for _ in range(8):
            f = fuel.feed(0.6, 1.0, True)
        self.assertGreater(f[3], 0.2)
        self.assertEqual(f[:3], es.COLOURS["fuel"])

    def test_severity_grows_with_wear(self):
        m = es.Model(es.settings({"fault": "coolant", "sustain_s": 1}))
        for _ in range(6):
            lo = m.feed(0.3, 1.0, True)
        hi = m.feed(0.95, 1.0, True)
        self.assertGreater(hi[3], lo[3])
        self.assertLessEqual(hi[3], es.OPACITY["coolant"] + 1e-6)

    def test_state_round_trip_and_settings(self):
        m = es.Model(es.settings({"fault": "oil", "sustain_s": 1}))
        m.feed(0.5, 0.5, True, now=7.0)
        st = m.state()
        self.assertEqual(st, {"fault": "oil", "since": 7.0})
        m2 = es.Model(es.settings(None), st)
        self.assertEqual(m2.fault, "oil")
        s = es.settings({"wear_on": 30, "wear_off": 40, "mg_model": "x", "fault": "y", "mg_gain": "900"})
        self.assertEqual((s["wear_on"], s["wear_off"], s["mg_model"], s["fault"], s["mg_gain"]), (30, 25, "real", "auto", 500))
        self.assertEqual(es.draw_fault(random.Random(3)) in es.COLOURS, True)


class NormalSmokeTest(unittest.TestCase):
    """0.74.23.18: the healthy engine's smoke (the maintainer's "a": ours does all of it)."""

    def test_start_vapour_fades_then_puffs_on_throttle(self):
        m = es.Model(es.settings({}), rng=random.Random(3))
        start = m.feed(0.05, 0.0, True, now=0.0)
        self.assertGreater(start[3], 0.1)
        self.assertGreater(start[0], 0.8)                          # white
        quiet = m.feed(0.05, 0.0, True, now=1000.0)
        self.assertLess(quiet[3], 0.02)                            # vapour gone, idle
        puff = m.feed(0.05, 1.0, True, now=1001.0)
        self.assertGreater(puff[3], 0.05)
        self.assertLess(puff[0], 0.5)                              # grey
        for i in range(6):
            later = m.feed(0.05, 1.0, True, now=1002.0 + i)
        self.assertLess(later[3], puff[3])                         # the puff decays to the haze under load

    def test_engine_off_no_smoke_and_a_new_start_is_drawn_again(self):
        m = es.Model(es.settings({}), rng=random.Random(4))
        a = m.feed(0.05, 0.0, True, now=0.0)[3]
        self.assertEqual(m.feed(0.05, 0.0, False, now=10.0)[3], 0.0)
        b = m.feed(0.05, 0.0, True, now=20.0)[3]
        self.assertGreater(b, 0.1)
        self.assertNotEqual(a, b)                                  # ranges, not a fixed amount

    def test_worn_engine_hazes_more(self):
        lo, hi = es.Model(es.settings({}), rng=random.Random(5)), es.Model(es.settings({}), rng=random.Random(5))
        for i in range(400):
            a = lo.feed(0.02, 0.7, True, now=float(i))
            b = hi.feed(0.22, 0.7, True, now=float(i))
        self.assertGreater(b[3], a[3])

class ModguardTest(unittest.TestCase):
    def test_plan_only_touches_what_differs_and_keeps_the_rest(self):
        cfg = es.settings({"mg_smoke": False, "mg_model": "classic", "mg_threshold": 30, "mg_gain": 250, "mg_offline": True})
        new, changed = es.mg_plan(MODDIR, cfg)
        self.assertEqual(changed, ["smoke", "smoke_model", "smoke_throttle_threshold", "conflict_list_url"])
        self.assertIn("\r\nsmoke=0\r\n", new)                                 # found under [Features], edited there
        self.assertIn("\r\nsmoke_model=classic\r\n", new)
        self.assertIn("\r\nsmoke_throttle_threshold=0.30\r\n", new)
        self.assertIn("\r\nconflict_list_url=\r\n", new)
        self.assertIn("; Start showing smoke at this throttle level. 0.45 = 45%.", new)
        self.assertEqual(len(new.splitlines()), len(MODDIR.splitlines()))
        again, changed2 = es.mg_plan(new, cfg)
        self.assertEqual((again, changed2), (new, []))
        keep = es.settings({"mg_offline": False})
        self.assertNotIn("conflict_list_url", es.mg_plan(MODDIR, keep)[1])    # a URL is never put back by us

    def test_write_and_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins, mods, pack = root / "plugins", root / "mod", root / "pack"
            for d in (plugins, mods, pack):
                d.mkdir()
            self.assertEqual(es.modguard(plugins), {"dll": None, "ini": None})
            (pack / es.MG_DLL).write_bytes(b"MZ")
            (pack / es.PM389).write_bytes(b"PK")
            r = es.install(pack, plugins, mods)
            self.assertEqual((r["dll"], r["mod"], r["missing"]), ("installed", "installed", []))
            self.assertTrue((plugins / es.MG_DLL).is_file() and (mods / es.PM389).is_file())
            self.assertEqual(es.install(pack, plugins, mods)["dll"], "present")
            ini = plugins / es.MG_INI
            ini.write_bytes(MODDIR.encode())
            self.assertEqual(es.modguard(plugins)["ini"], ini)
            changed = es.mg_write(ini, es.settings({"mg_threshold": 60, "mg_offline": True}))
            self.assertEqual(changed, ["smoke_throttle_threshold", "conflict_list_url"])
            self.assertTrue(ini.with_name(es.MG_INI + ".tl-backup").is_file())
            self.assertEqual(es.mg_write(ini, es.settings({"mg_threshold": 60, "mg_offline": True})), [])
            self.assertEqual(es.settings(None)["mg_offline"], False)        # its conflict list stays ITS safety net
            # MODGuard out of the way: renamed, its file put back as it was
            r = es.mg_off(plugins)
            self.assertEqual(r, {"dll": "off", "ini": "restored"})
            self.assertFalse((plugins / es.MG_DLL).exists())
            self.assertTrue((plugins / (es.MG_DLL + ".off")).is_file())
            self.assertEqual(ini.read_bytes(), MODDIR.encode())
            self.assertEqual(es.mg_off(plugins)["dll"], "already off")
            self.assertTrue(es.mg_on(plugins))
            self.assertTrue((plugins / es.MG_DLL).is_file())

    def test_install_skips_modguard_next_to_zeemods(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins, mods, pack = root / "plugins", root / "mod", root / "pack"
            for d in (plugins, mods, pack):
                d.mkdir()
            (plugins / "ZeemodsAudioFramework_retail_x64.dll").write_bytes(b"MZ")
            (pack / es.MG_DLL).write_bytes(b"MZ")
            (pack / es.PM389).write_bytes(b"PK")
            self.assertEqual(es.zeemods(plugins).name, "ZeemodsAudioFramework_retail_x64.dll")
            r = es.install(pack, plugins, mods)
            self.assertEqual((r["dll"], r["mod"]), ("skipped_zeemods", "installed"))
            self.assertFalse((plugins / es.MG_DLL).exists())
            self.assertIsNone(es.zeemods(root / "nowhere"))


if __name__ == "__main__":
    unittest.main()
