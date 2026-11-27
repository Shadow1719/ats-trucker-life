import re
import unittest

from companion import economy_mod as em

TRIGGERS = """SiiNunit
{
trigger_action : trig_action.toll
{
	name: "toll"
	num_params[]: 0.25
}

trigger_action : trig_action.weigh
{
	name: "weigh"
	num_params[]: 0.6
	str_params[]: "x"
}

trigger_action : trig_action.after
{
	num_params[]: 0.7
}
}
"""


class Src:
    name = "def.scs"

    def __init__(self, files):
        self.files = files

    def list(self, folder):
        return []

    def walk(self, folder):
        return iter(())

    def read(self, path):
        return self.files.get(path)


def weigh(text):
    return re.search(r"trig_action\.weigh\s*\{[^}]*?num_params\[\]\s*:\s*([\d.]+)", text).group(1)


class ActiveModsTests(unittest.TestCase):
    def test_every_active_mod_line_counts_not_only_the_last(self):
        import tempfile
        from pathlib import Path
        log = Path(tempfile.mkdtemp()) / "game.log.txt"
        log.write_text("00:00:01.000 : [mods] Active local mod coast_to_coast_v2 (Coast to Coast)\n"
                       "00:00:01.001 : [mods] Active workshop mod 2164516577 (Lights)\n"
                       "00:00:01.002 : [mods] Active local mod Eastern_Canada_Expansion (ECE)\n", encoding="utf-8")
        self.assertEqual(em.active_mods(log), {"coast_to_coast_v2", "2164516577", "eastern_canada_expansion"})
        log.write_text("no mods here\n", encoding="utf-8")
        self.assertIsNone(em.active_mods(log))
        self.assertIsNone(em.active_mods(log.with_name("missing.txt")))

    def test_names_with_spaces_and_workshop_ids(self):
        """The 1.60 log (a Code, 2026-10-14): '<name> (name: ...)', Workshop items as 'id <number>'."""
        import tempfile
        from pathlib import Path
        log = Path(tempfile.mkdtemp()) / "game.log.txt"
        log.write_text("00:00:01.000 : [mods] Active local mod More American Cities (v1.0b) (name: MAC, version: 1)\n"
                       "00:00:01.001 : [mods] Active workshop mod id 1247532088 (name: Actual Day-/Night times)\n",
                       encoding="utf-8")
        self.assertEqual(em.active_mods(log), {"more american cities (v1.0b)", "id 1247532088", "1247532088"})


class WeighModuleTests(unittest.TestCase):
    def build(self, pct=None, files=None):
        market = None if pct is None else {"weigh": pct}
        srcs = [Src({"def/world/trigger_action.sii": TRIGGERS} if files is None else files)]
        return em.build("real", ["weigh"], srcs=srcs, fuel_override={}, market=market)

    def test_default_is_real_10_percent(self):
        self.assertEqual(em.MARKET_CFG["weigh"], 10)
        self.assertEqual(dict(em.WEIGH_PRESETS), {"real": 10, "easy": 5, "relaxed": 2})
        files, rep = self.build()
        self.assertEqual(weigh(files["def/world/trigger_action.sii"]), "0.1")
        self.assertEqual(rep["changed"]["weigh"], 1)

    def test_slider_value_over_100_and_only_the_weigh_unit(self):
        for pct, want in ((10, "0.1"), (5, "0.05"), (2, "0.02"), (60, "0.6"), (0, "0"), (100, "1")):
            text = self.build(pct)[0]["def/world/trigger_action.sii"]
            self.assertEqual(weigh(text), want, pct)
            self.assertIn("num_params[]: 0.25", text)            # the other triggers stay as they are
            self.assertIn("num_params[]: 0.7", text)
            self.assertIn('str_params[]: "x"', text)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(weigh(self.build(250)[0]["def/world/trigger_action.sii"]), "1")
        self.assertEqual(weigh(self.build(-5)[0]["def/world/trigger_action.sii"]), "0")

    def test_no_trigger_file_or_no_weigh_unit_writes_nothing(self):
        files, rep = self.build(files={})
        self.assertNotIn("def/world/trigger_action.sii", files)
        self.assertNotIn("weigh", rep["changed"])
        files, rep = self.build(files={"def/world/trigger_action.sii": TRIGGERS.replace("trig_action.weigh", "trig_action.x")})
        self.assertNotIn("def/world/trigger_action.sii", files)

    def test_module_off_keeps_the_game_value(self):
        files, _ = em.build("real", ["market"], srcs=[Src({"def/world/trigger_action.sii": TRIGGERS})],
                            fuel_override={}, market={"weigh": 10})
        self.assertNotIn("def/world/trigger_action.sii", files)


class WearModuleTests(unittest.TestCase):
    """0.64.5: realistic wear in def/damage_data.sii."""
    DMG = ("SiiNunit\n{\nvehicle_damage_data : .damage_data\n{\n\tengine_wear:\t\t2e-6\n\twheel_wear_unfixable:\t\t2e-5\n"
           "\ttrailer_wheel_wear_unfixable:\t\t2e-5\n\tcabin_wear:\t\t0.0\n}\n}\n")

    def test_service_lives_and_speed(self):
        files, _ = em.build("real", ["wear"], srcs=[Src({"def/damage_data.sii": self.DMG})], fuel_override={})
        t = files["def/damage_data.sii"]
        self.assertRegex(t, r"\twheel_wear_unfixable:\s*3.13e-06")      # tires ~320,000 km, not 50,000
        self.assertRegex(t, r"\ttrailer_wheel_wear_unfixable:\s*3.13e-06")
        self.assertRegex(t, r"\tcabin_wear:\s*1e-06")                    # the cab ages too
        files, _ = em.build("real", ["wear"], srcs=[Src({"def/damage_data.sii": self.DMG})], fuel_override={},
                            market={"wear": 200})
        self.assertRegex(files["def/damage_data.sii"], r"\tengine_wear:\s*5e-06")


class MarketFill(unittest.TestCase):
    """0.73.84: a bad day must not collapse the cargo fill to near-zero (empty cities)."""

    def test_normal_day_is_base_fill(self):
        # factor 1.0 (normal weekday) -> no_cargo_prob = 1 - base_fill
        self.assertAlmostEqual(em.no_cargo_for("real", 1.0), round(1 - em.MARKET_CFG["fill_real"] / 100, 4))

    def test_bad_day_is_floored_not_collapsed(self):
        # weekend (0.45) x slow (0.5) = 0.225; floored to FILL_FACTOR_FLOOR (0.5), so fill = base * 0.5, never base * 0.225
        base = em.MARKET_CFG["fill_real"] / 100
        floored = em.no_cargo_for("real", 0.45 * 0.5)
        self.assertAlmostEqual(floored, round(1 - base * em.FILL_FACTOR_FLOOR, 4))
        # no_cargo_for returns the NO-cargo probability, so a bad day is HIGHER than a normal day...
        self.assertGreater(floored, em.no_cargo_for("real", 1.0))       # fewer loads than normal
        self.assertLess(floored, round(1 - base * 0.225, 4))            # ...but NOT the old ~0.9 % collapse
        self.assertAlmostEqual(1 - floored, base * em.FILL_FACTOR_FLOOR)  # bad-day fill = half the base, not ~a fifth

    def test_good_day_above_base(self):
        self.assertGreater(1 - em.no_cargo_for("real", 1.5), em.MARKET_CFG["fill_real"] / 100)

    def test_never_below_one_percent(self):
        self.assertLessEqual(em.no_cargo_for("real", 0.0), 0.99)        # absolute 1 % floor holds even at factor 0


if __name__ == "__main__":
    unittest.main()


class BankTermsTests(unittest.TestCase):
    """0.74.13: annual rates kept, real-length terms, Relaxed looser, insurance as a deductible (opt-in)."""

    BANK = """SiiNunit
{
bank_data : bank.data.storage
{
	overdraft_duration:	5	# days
	insurance_data: .insurance
}
insurance_data : .insurance
{
	coinsurance_fixed_base : 1000
	coinsurance_ratio_base : 0.1
}
bank_loan_data: bank.data.loan1
{
	amount: 10000
	interest_rate: 0.23	# 23 %
	duration: 4		# in weeks
}
bank_loan_data: bank.data.loan4
{
	amount: 400000
	interest_rate: 0.12	# 10 %
	duration: 10		# in weeks
}
}
"""

    def build(self, preset="real", modules=("bank",), bank=None):
        from companion import economy_mod as em
        files, _ = em.build(preset, list(modules), srcs=[Src({"def/bank_data.sii": self.BANK})], bank=bank)
        return files.get("def/bank_data.sii", "")

    def test_real_terms_by_default(self):
        from companion import economy_mod as em
        t = self.build()
        self.assertIn("duration: 26", t)
        self.assertIn("duration: 260", t)
        self.assertIn("interest_rate: 0.18", t)
        self.assertIn("overdraft_duration:\t5", t)
        self.assertNotIn("coinsurance_fixed_base : 2500", t)                  # insurance is opt-in
        self.assertIn("duration: 8", self.build(bank={"compressed": 1}))
        self.assertEqual(em.OLD_WEEKS, (8, 12, 16, 26))

    def test_relaxed_and_insurance(self):
        t = self.build("relaxed", ("bank", "insurance"))
        self.assertIn("overdraft_duration:\t10", t)
        self.assertIn("interest_rate: 0.16", t)
        self.assertIn("coinsurance_fixed_base : 1000", t)
        self.assertIn("coinsurance_ratio_base : 0", t)
        only_ins = self.build("real", ("insurance",))
        self.assertIn("coinsurance_fixed_base : 2500", only_ins)
        self.assertIn("duration: 4", only_ins)                                 # loans untouched without "bank"


class OwnSleepTests(unittest.TestCase):
    """0.74.16 (the maintainer: "block the map's sleep trigger, use only ours"): trucks off the game's sleep trigger."""

    TRIG = """SiiNunit
{
trigger_action : trig_action.hud_parking
{
	name: "Parking - Large vehicles"
	command: "hud_activate"
	num_params[]: 3
	str_params[]: "truck"
	str_params[]: "bus"
}
trigger_action : trig_action.weigh
{
	name: "weigh"
	num_params[]: 0.6
}
}
"""

    def test_trucks_taken_off_the_sleep_trigger(self):
        files, rep = em.build("real", ["own_sleep"], srcs=[Src({"def/world/trigger_action.sii": self.TRIG})])
        t = files["def/world/trigger_action.sii"]
        self.assertNotIn('"truck"', t)
        self.assertIn('"bus"', t)
        self.assertIn("num_params[]: 0.6", t)                      # weigh untouched without its module
        self.assertNotIn("def/world/trigger_action.sii", em.build("real", ["fines"], srcs=[Src({"def/world/trigger_action.sii": self.TRIG})])[0])
