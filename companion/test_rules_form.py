import json
import unittest
from pathlib import Path

from companion.expense_rules import RuleSet
from companion.rules_form import FormError, apply_values, describe, fields_for

EXAMPLE = json.loads((Path(__file__).resolve().parent / "rules.example.json").read_text(encoding="utf-8"))


class RulesFormTests(unittest.TestCase):
    def test_fields_cover_prices_chances_thresholds_and_cabs(self):
        fields = fields_for(EXAMPLE, current_truck="vehicle.volvo.vnl")
        kinds = {(f.kind, f.key) for f in fields}
        for expected in (("cab", "vehicle.volvo.vnl"), ("enabled", ""), ("threshold", "gte"),
                         ("charge", "amount"), ("charge", "min"), ("charge", "max"), ("charge", "chance"),
                         ("charge", "label")):
            self.assertIn(expected, kinds)

    def test_edits_round_trip_and_stay_valid(self):
        fields = fields_for(EXAMPLE, current_truck="vehicle.volvo.vnl")
        values = []
        for f in fields:
            if f.kind == "cab":
                values.append((f, "small_sleeper"))
            elif f.kind == "charge" and f.key == "amount" and f.rule == 0:
                values.append((f, "120,5"))          # comma decimals accepted
            elif f.kind == "charge" and f.key == "chance" and f.rule == 1:
                values.append((f, "25"))
            elif f.kind == "threshold":
                values.append((f, "600"))
            else:
                values.append((f, f.value))
        out = apply_values(EXAMPLE, values)
        self.assertEqual(out["rules"][0]["then"]["charge"]["amount"], 120.5)
        self.assertEqual(out["rules"][1]["then"]["charge"]["chance"], 0.25)
        self.assertEqual(out["rules"][3]["if"]["gte"], 600)   # refuel-meal: minutes since the last meal
        self.assertEqual(out["cabs"]["by_truck_id"], {"vehicle.volvo.vnl": "small_sleeper"})
        RuleSet.from_mapping(out)                     # still a valid rules file
        self.assertEqual(EXAMPLE["rules"][0]["then"]["charge"]["amount"], 89)   # input untouched

    def test_bad_values_name_the_field(self):
        fields = fields_for(EXAMPLE)
        amount = next(f for f in fields if f.key == "amount")
        chance = next(f for f in fields if f.key == "chance")
        with self.assertRaisesRegex(FormError, "Sleep"):
            apply_values(EXAMPLE, [(amount, "abc")])
        with self.assertRaisesRegex(FormError, "between 0 and 100"):
            apply_values(EXAMPLE, [(chance, "150")])
        with self.assertRaisesRegex(FormError, "negativ"):
            apply_values(EXAMPLE, [(amount, "-5")])

    def test_describe_is_readable(self):
        self.assertEqual(describe(EXAMPLE["rules"][0]["if"]), "cabin is Day cab (no bunk)")       # 0.64.2: English by default
        self.assertEqual(describe(None), "always")
        self.assertEqual(describe(None, "ro"), "mereu")                           # still there, hidden


if __name__ == "__main__":
    unittest.main()
