"""0.74.23.41: GPT's full audit of 2026-10-30 (from_gpt/AUDIT_COMPLET_CLAUDE_2026-10-30) - one test per finding fixed
here that has no home in a module's own tests. Insurance F01-F03 (test_insurance), bank X01 / F04 (test_credit),
service book D01-D03 (test_maintenance) and physics / seat M01 (test_physics_mod) live with their modules."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from companion import economy_mod as em


class F05ModulesTests(unittest.TestCase):
    def test_every_path_builds_the_same_modules(self):
        empty = em.selected_modules([])
        self.assertNotIn("fleet_pay", empty)                    # opt-in stays off on an empty list ...
        self.assertNotIn("insurance", empty)
        self.assertEqual(empty, em.selected_modules(None))      # ... the same for "never saved"
        self.assertIn("own_sleep", empty)
        self.assertNotIn("own_sleep", em.selected_modules([], sleep_menu=False))
        self.assertIn("insurance", em.selected_modules(["revenue", "insurance"]))
        self.assertNotIn("own_sleep", em.selected_modules(["revenue", "own_sleep"], sleep_menu=False))


class M02SmokeTickTests(unittest.TestCase):
    def test_every_bundle_tick_survives_a_restart(self):
        from companion import app_settings, our_mods
        for _id, _file, tick, _card in our_mods.PARTS:
            self.assertIn(tick, app_settings.DEFAULTS, tick)
        d = Path(tempfile.mkdtemp())
        (d / "settings.json").write_text(json.dumps({"mod_smoke": True}), encoding="utf-8")
        self.assertTrue(app_settings.Settings(d / "settings.json").get("mod_smoke"))     # was None


class M10ManifestTests(unittest.TestCase):
    def test_only_categories_the_game_accepts(self):
        import re
        root = Path(__file__).resolve().parent
        ok = {"truck", "trailer", "interior", "tuning_parts", "ai_traffic", "sound", "paint_job", "cargo", "map", "ui",
              "weather_setup", "physics", "graphics", "models", "movers", "other"}
        for f in ("mod_bundle.py", "economy_mod.py", "light_mod.py", "sky_mod.py", "physics_mod.py", "seat_mod.py",
                  "daylight_mod.py", "lights_mod.py", "parking_mod.py", "smoke_mod.py"):
            for cat in re.findall(r'category\[\]: "(\w+)"', (root / f).read_text(encoding="utf-8")):
                self.assertIn(cat, ok, f"{f}: {cat}")


class T01NarrowRoadTests(unittest.TestCase):
    SPAWN = """traffic_rule_data : traffic_rule.s_car_h
{
\trule: "density"
\tstr_params[]: "car"
\tnum_params[]: 7.0
\tnum_params[]: 0.4
\tnum_params[]: 30
\tnum_params[]: 0.0
\tnum_params[]: 0.0
\tnum_params[]: 0
}

traffic_rule_data : traffic_rule.s_truck_r
{
\trule: "density"
\tstr_params[]: "truck_custom rural"
\tnum_params[]: 6.0
\tnum_params[]: 0.08
\tnum_params[]: 1
}

traffic_rule_data : traffic_rule.s_cust_r
{
\trule: "density"
\tadditional_rules[]: traffic_rule.s_truck_r
}

traffic_rule_data : traffic_rule.s_police
{
\trule: "density"
\tstr_params[]: "police highway"
\tnum_params[]: 0.0
\tnum_params[]: 0.02
\tnum_params[]: 2
}
"""

    def test_narrow_paths_police_and_zero_keep_the_games_values(self):
        from companion.traffic_mod import scale_spawn
        out, changed = scale_spawn(self.SPAWN, 250, 50)
        self.assertEqual(changed, ["traffic_rule.s_car_h"])
        self.assertIn("num_params[]: 150", out)                 # an ordinary rule grows x5
        self.assertIn("\tnum_params[]: 1\n}", out)              # s_truck_r: still ONE vehicle on a field road
        self.assertIn("num_params[]: 0.0\n\tnum_params[]: 0\n}", out)   # none at night stays none


class T02TrafficResetTests(unittest.TestCase):
    def test_both_controllers_resend_after_off_on(self):
        from companion.desktop_ui import DesktopApp
        from companion.traffic import RealTraffic, TrafficSchedule

        class App:
            pass
        app = App()
        app.traffic, app._real_traffic = TrafficSchedule(), RealTraffic()
        self.assertEqual(app._real_traffic.due(0.77, now=0), 0.77)
        self.assertIsNone(app._real_traffic.due(0.77, now=100))    # sent already: quiet
        DesktopApp._traffic_reset(app)                              # off / on, a reconnect
        self.assertEqual(app._real_traffic.due(0.77, now=101), 0.77)


class T04GameDriversTests(unittest.TestCase):
    DATA = "SiiNunit\n{\ntraffic_data : traffic.data\n{\n\tmax_vehicle_count: 50\n}\n}\n"
    SPAWN = T01NarrowRoadTests.SPAWN

    def test_fifty_fifty_writes_none_of_our_driver_keys(self):
        from companion import traffic_mod as tm
        files, rep = tm.build(200, ("def.scs", self.DATA), ("def.scs", self.SPAWN), reckless=50, spread=50)
        self.assertEqual(rep["drivers"], {})
        self.assertNotIn("ai_safety_modifier", files[tm.DATA])
        files, rep = tm.build(200, ("def.scs", self.DATA), ("def.scs", self.SPAWN), reckless=80, spread=50)
        self.assertIn("ai_safety_modifier", files[tm.DATA])


class M06GripPauseTests(unittest.TestCase):
    def test_no_steering_pulse_while_paused(self):
        from companion import grip_ui

        sent = []

        class App(grip_ui.GripMixin):
            settings = None

            def _grip_cfg(self):
                from companion.road_grip import GripConfig
                return GripConfig()

            def t(self, key, **kw):
                return key

            def _toast(self, *a, **k):
                pass

        app = App()
        d = {"game.paused": True, "game.time": 600.0, "world.temperature": -3.0, "world.rain": 1.0,
             "truck.speed": 25.0}
        with patch.object(grip_ui.probe_dashboard, "send_command", side_effect=lambda line: sent.append(line) or True):
            for _ in range(5):
                app._grip_at = 0.0
                app._grip_tick(d)
        self.assertEqual([s for s in sent if s.startswith("FX")], [])


class M08RainCapTests(unittest.TestCase):
    def test_drops_never_past_the_trial_caps(self):
        from companion.weather_mod import glass
        out, _n = glass("drop_count_per_meter: 10\nmaximal_lifetime: 10\nmaximal_fadeout: 2.2\n", 400)
        self.assertIn("maximal_lifetime: 10\n", out)              # was 12.5
        self.assertIn("maximal_fadeout: 2.2\n", out)              # was 2.42


class U01PaintLibraryTests(unittest.TestCase):
    def test_paint_of_bought_trucks_stays_when_skins_are_off(self):
        from companion import used_truck_mod as mod
        from companion.test_used_truck_mod import fixture
        data = fixture()
        parts = {}
        for path, p in data["parts"].items():
            p = dict(p)
            if p["truck"] == "test.truck":
                p["truck"] = "volvo.vnl2018"
                path = path.replace("/test.truck/", "/volvo.vnl2018/")
                p["path"] = path
                p["unit"] = "s860.volvo.vnl2018.cabin" if p["category"] == "cabin" else \
                    p["unit"].replace(".test.", ".volvo.vnl2018.")
            parts[path] = p
        data = dict(data, parts=parts, dealer_templates=[{"truck": "volvo.vnl2018", "brand": "volvo"}],
                    summary={"trucks": ["volvo.vnl2018"]})
        files, report = mod.build(data, {"skins": False, "per_model": 4})
        self.assertIn("def/vehicle/truck/volvo.vnl2018/paint_job/tluf_ghost.sii", files)   # the legacy paint
        self.assertTrue(any(f.startswith("def/vehicle/truck/volvo.vnl2018/paint_job/w") for f in files))
        self.assertEqual(set(report["counts"]["styles"]), {"clean"})                        # new offers: clean


class X02RestRuleTests(unittest.TestCase):
    def test_the_conditions_one_number_lost_are_shown(self):
        from companion.sleep_place import summary
        ne = summary("rest_area", "big_sleeper", "nebraska")
        self.assertEqual((ne["overnight"], ne["level"]), (False, 1))
        self.assertIn("no overnight", ne["line"])
        self.assertIn("two weeks", summary("rest_area", "big_sleeper", "nevada")["line"])
        self.assertIn("16 h", summary("rest_area", "big_sleeper", "idaho")["line"])
        self.assertEqual(summary("truck_stop", "big_sleeper", "nebraska")["level"], 0)


if __name__ == "__main__":
    unittest.main()
