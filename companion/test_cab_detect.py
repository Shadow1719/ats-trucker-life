import tempfile
import unittest
from pathlib import Path

from companion.cab_detect import classify_cabin, detect_from_save, find_matching_save, resolve_truck
from companion.expense_rules import RuleSet
from companion.rules_form import apply_values, fields_for
from companion.save_editor_functional.parser import Document
from companion.scs_container import derive_iv, encode


def save_text(player_fields: str, extra_units: str = "") -> str:
    return ("SiiNunit\r\n{\r\n player : player.1 {\r\n" + player_fields + " }\r\n" + extra_units + "}\r\n")


OWN = save_text("  my_truck: veh.1\r\n  assigned_truck: veh.1\r\n  current_job: null\r\n",
                " vehicle : veh.1 {\r\n  accessories: 2\r\n  accessories[0]: acc.0\r\n  accessories[1]: acc.1\r\n }\r\n"
                ' vehicle_accessory : acc.0 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/data.sii"\r\n }\r\n'
                ' vehicle_accessory : acc.1 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/cabin/standard.sii"\r\n }\r\n')
QUICK = save_text("  my_truck: null\r\n  assigned_truck: null\r\n  current_job: job.1\r\n",
                  " player_job : job.1 {\r\n  company_truck: westernstar_57x_s72\r\n }\r\n")


class ClassifyTests(unittest.TestCase):
    def test_unambiguous_names(self):
        for key, cab in (("preset:intnational_9900i_day", "daycab"), ("preset:kenworth_t680_2022_dc", "daycab"),
                         ("preset:volvo_vnl2018_300", "daycab"), ("mack.anthem:day", "daycab"),
                         ("preset:westernstar_49x_s48", "small_sleeper"), ("volvo.vnl:730", "small_sleeper"),
                         ("preset:westernstar_57x_s72", "big_sleeper"), ("preset:volvo_vnl2018_860", "big_sleeper"),
                         ("preset:freightliner_cascadia2024_72rr", "big_sleeper")):
            self.assertEqual(classify_cabin(key), cab, key)

    def test_ambiguous_names_stay_unknown(self):
        for key in ("preset:volvo_vnl_b", "preset:kenworth_w900_long", "foo.bar:standard", None):
            self.assertEqual(classify_cabin(key), "unknown", key)

    def test_game_catalog_knows_every_real_cabin(self):
        # names the old patterns could not classify (or got wrong), resolved from the game definitions
        for key, cab in (("volvo.vnl:standard", "small_sleeper"), ("volvo.vnl:exclusive", "small_sleeper"),
                         ("volvo.vnl2018:s860", "big_sleeper"), ("peterbilt.389:duty", "daycab"),
                         ("peterbilt.389:standard", "small_sleeper"), ("peterbilt.579:standard", "big_sleeper"),
                         ("kenworth.t680:standard", "small_sleeper"), ("intnational.lt:skyrise", "big_sleeper"),
                         ("mack.anthem:sleeper_70", "big_sleeper"), ("mack.anthem:sleeper_48", "small_sleeper"),
                         ("volvo.vnl2025:42m", "small_sleeper"), ("westernstar.49x:s72_sb", "big_sleeper")):
            self.assertEqual(classify_cabin(key), cab, key)


class ResolveTests(unittest.TestCase):
    def test_own_truck_cabin_accessory(self):
        r = resolve_truck(Document.parse(OWN))
        self.assertEqual((r["source"], r["key"], r["cab"]), ("my_truck", "volvo.vnl:standard", "small_sleeper"))
        self.assertEqual((r["cab_name"], r["sleeper_inches"], r["cab_basis"]), ("730", 61, "game_cabin"))

    def test_interior_identifies_cab_when_cabin_accessory_is_missing(self):
        doc = save_text("  my_truck: veh.1\r\n  current_job: null\r\n",
                        " vehicle : veh.1 {\r\n  accessories: 1\r\n  accessories[0]: acc.0\r\n }\r\n"
                        ' vehicle_accessory : acc.0 {\r\n  data_path: "/def/vehicle/truck/kenworth.t680_2022/interior/s76hb_gr_v.sii"\r\n }\r\n')
        r = resolve_truck(Document.parse(doc))
        self.assertEqual((r["key"], r["cab"], r["cab_basis"]), (None, "big_sleeper", "game_accessories"))

    def test_quick_job_preset(self):
        r = resolve_truck(Document.parse(QUICK))
        self.assertEqual((r["source"], r["key"], r["cab"]), ("quick_job", "preset:westernstar_57x_s72", "big_sleeper"))

    def test_quick_job_fingerprint_from_real_player_job_layout(self):
        # field layout of a real ATS 1.60 player_job (save "4", Volvo VNL quick job)
        doc = save_text("  my_truck: null\r\n  assigned_truck: null\r\n  current_job: _nameless.c8a5.daa8\r\n",
                        " player_job : _nameless.c8a5.daa8 {\r\n  company_truck: _nameless.c50e.fad8\r\n"
                        "  company_trailer: _nameless.cb30.77d8\r\n  cargo: cargo.transformer\r\n"
                        "  source_company: company.volatile.re_train.butte\r\n"
                        "  target_company: company.volatile.cm_min_str.wa09\r\n  start_time: 6008\r\n"
                        "  planned_distance_km: 819\r\n }\r\n"
                        " vehicle : _nameless.c50e.fad8 {\r\n  accessories: 1\r\n  accessories[0]: acc.1\r\n }\r\n"
                        ' vehicle_accessory : acc.1 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/cabin/exclusive.sii"\r\n }\r\n'
                        " trailer : _nameless.cb30.77d8 {\r\n  cargo_mass: 1\r\n }\r\n")
        r = resolve_truck(Document.parse(doc))
        self.assertEqual((r["source"], r["key"], r["job_start"]), ("quick_job", "volvo.vnl:exclusive", 6008))
        self.assertEqual(r["job_key"], "source_company=company.volatile.re_train.butte|"
                                       "target_company=company.volatile.cm_min_str.wa09|cargo=cargo.transformer|"
                                       "start_time=6008|planned_distance_km=819")

    def test_nothing_to_resolve(self):
        r = resolve_truck(Document.parse(save_text("  my_truck: null\r\n  current_job: null\r\n")))
        self.assertEqual(r["source"], "none")

    def test_matching_save_is_newest_within_window_and_encrypted_saves_work(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            def slot(name, t, body, mtime):
                d = root / "profiles" / "p" / "save" / name; d.mkdir(parents=True)
                info = f'SiiNunit\r\n{{\r\n save_container : x.1 {{\r\n  name: "{name}"\r\n  time: {t}\r\n  info_money_account: 1\r\n }}\r\n}}\r\n'
                (d / "info.sii").write_bytes(encode(info.encode(), hmac=bytes(32), iv=derive_iv(name)))
                (d / "game.sii").write_bytes(encode(body.encode(), hmac=bytes(32), iv=derive_iv(name + "g")))
                import os; os.utime(d / "game.sii", (mtime, mtime))
            slot("old", 100, OWN, 1000)
            slot("autosave_drive", 9000, QUICK, 2000)
            slot("future", 9999, OWN, 3000)                   # after "now": ignored
            found = find_matching_save(root, 9100)
            self.assertEqual(found.parent.name, "autosave_drive")
            self.assertEqual(detect_from_save(found)["key"], "preset:westernstar_57x_s72")
            self.assertIsNone(find_matching_save(root, 50000))


class RulesIntegrationTests(unittest.TestCase):
    def test_user_choice_beats_auto_and_form_round_trip(self):
        rules = {"schema": 1, "cabs": {"by_cabin_key": {"volvo.vnl:standard": "small_sleeper"}}, "rules": []}
        rs = RuleSet.from_mapping(rules)
        self.assertEqual(rs.build_context({"truck.cabin_key": "volvo.vnl:standard"})["truck.cab"], "small_sleeper")
        self.assertEqual(rs.build_context({"truck.cabin_key": "x", "truck.cab_auto": "daycab"})["truck.cab"], "daycab")
        f = [x for x in fields_for(rules, cabin_key="preset:volvo_vnl_b") if x.kind == "cabkey"]
        out = apply_values(rules, [(x, "big_sleeper" if x.key == "preset:volvo_vnl_b" else x.value) for x in f])
        self.assertEqual(out["cabs"]["by_cabin_key"]["preset:volvo_vnl_b"], "big_sleeper")
        RuleSet.from_mapping(out)


if __name__ == "__main__":
    unittest.main()


class QuickJobVehicleTests(unittest.TestCase):
    def test_company_truck_referencing_a_vehicle_unit(self):
        doc = Document.parse("SiiNunit\r\n{\r\n player : p.1 {\r\n  my_truck: null\r\n  assigned_truck: null\r\n  current_job: job.1\r\n }\r\n"
                             " player_job : job.1 {\r\n  company_truck: _nameless.d8d1.7338\r\n }\r\n"
                             " vehicle : _nameless.d8d1.7338 {\r\n  accessories: 2\r\n  accessories[0]: a.0\r\n  accessories[1]: a.1\r\n }\r\n"
                             ' vehicle_accessory : a.0 {\r\n  data_path: "/def/vehicle/truck/peterbilt.579/data.sii"\r\n }\r\n'
                             ' vehicle_accessory : a.1 {\r\n  data_path: "/def/vehicle/truck/peterbilt.579/cabin/sleeper_72.sii"\r\n }\r\n}\r\n')
        r = resolve_truck(doc)
        self.assertEqual((r["source"], r["model"], r["key"]), ("quick_job", "peterbilt.579", "peterbilt.579:sleeper_72"))
        self.assertIsNone(r["job_key"])              # no job details in this minimal save

    def test_job_identity_from_job_and_job_info(self):
        doc = Document.parse("SiiNunit\r\n{\r\n player : p.1 {\r\n  my_truck: null\r\n  current_job: job.1\r\n }\r\n"
                             " player_job : job.1 {\r\n  company_truck: v.1\r\n  job_info: ji.1\r\n }\r\n"
                             " job_info : ji.1 {\r\n  cargo: cargo.scrap\r\n  source_company: company.houma\r\n"
                             "  target_company: company.fourchon\r\n  start_time: 8123\r\n }\r\n"
                             " vehicle : v.1 {\r\n  accessories: 0\r\n }\r\n}\r\n")
        r = resolve_truck(doc)
        self.assertEqual(r["job_key"], "source_company=company.houma|target_company=company.fourchon|cargo=cargo.scrap|start_time=8123")
        self.assertEqual(r["job_start"], 8123)
