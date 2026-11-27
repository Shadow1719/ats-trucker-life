import unittest
from datetime import date, timedelta

from companion import credit
from companion import economy_mod as em
from companion.ledger import Entry, Ledger, RecordEvent

TODAY = date(2026, 6, 30)


def ledger(loads, pay=1000_00, fines_per_load=0, fine=400_00, fuel=150_00):
    lg = Ledger("p")
    for i in range(loads):
        d = (TODAY - timedelta(days=loads - i)).isoformat()
        lg.entries.append(Entry(f"j{i}", "job_pay", pay, day=d))
        lg.entries.append(Entry(f"f{i}", "fuel", fuel, day=d))
        for k in range(fines_per_load):
            lg.entries.append(Entry(f"x{i}{k}", "fines", fine, day=d))
    return lg


class AuditCreditTests(unittest.TestCase):
    """0.74.23.41: a audit 2026-10-30 X01 (savings) and F04 (debt, overdraft)."""

    def test_x01_a_loyalty_saving_is_not_a_cost(self):
        lg = Ledger("p")
        d = (TODAY - timedelta(days=1)).isoformat()
        lg.entries += [Entry("j", "job_pay", 1000_00, day=d), Entry("f", "food", 800_00, day=d),
                       Entry("l", "loyalty", 200_00, day=d)]
        self.assertEqual(credit.assess(lg, TODAY)["net30"], 200_00)             # was $0: the saving taken twice

    def test_f04_overdraft_means_no_new_credit(self):
        a = credit.assess(ledger(260, pay=3000_00), TODAY, bank_state={"overdraft": True})
        self.assertEqual(a["tier"], 0)
        self.assertEqual(a["missing"], [("overdraft",)])

    def test_f04_loans_must_be_covered(self):
        lg = ledger(260, pay=3000_00)
        big = {"original_amount": 2_000_000, "duration": 52, "amount": 1_900_000, "interest_rate": 0.09}
        a = credit.assess(lg, TODAY, bank_state={"loan_units": [big]})
        self.assertEqual(a["tier"], 1)                                          # ~$198k / 30 days of payments
        self.assertEqual(a["missing"][0][0], "dscr")
        small = {"original_amount": 5000, "duration": 26, "amount": 4000, "interest_rate": 0.18}
        self.assertEqual(credit.assess(lg, TODAY, bank_state={"loan_units": [small]})["tier"], 4)
        unknown = credit.assess(lg, TODAY, bank_state={"loan_units": [{"amount": 4000}]})
        self.assertEqual((unknown["tier"], unknown["missing"]), (2, [("debt_unknown",)]))


class CreditTests(unittest.TestCase):
    def test_the_players_example_a_load_minus_three_fines_is_no_credit(self):
        a = credit.assess(ledger(25, fines_per_load=3), TODAY)      # $1,000 pay, 3 x $400 fines, fuel: in the red
        self.assertLess(a["net30"], 0)
        self.assertEqual(a["tier"], 0)
        self.assertIn("profit", [m[0] for m in a["missing"]])

    def test_tiers_follow_deliveries_profit_and_fines(self):
        self.assertEqual(credit.assess(ledger(10), TODAY)["tier"], 0)              # too few loads
        self.assertEqual(credit.assess(ledger(25), TODAY)["tier"], 1)              # starter
        self.assertEqual(credit.assess(ledger(40, pay=2000_00), TODAY)["tier"], 2)  # $55k net in 30 days
        lg = ledger(40, pay=2000_00)
        lg.entries += [Entry(f"z{k}", "fines", 100_00, day=TODAY.isoformat()) for k in range(3)]
        self.assertEqual(credit.assess(lg, TODAY)["tier"], 1)                      # 3 recent fines: not established

    def test_a_crash_keeps_the_top_tier_away(self):
        lg = ledger(260, pay=3000_00)
        self.assertEqual(credit.assess(lg, TODAY)["tier"], 4)
        lg.record.append(RecordEvent("c", "CRASH", "crash", TODAY.isoformat(), None, None, "1"))
        self.assertEqual(credit.assess(lg, TODAY)["tier"], 3)

    def test_the_game_gets_the_lower_of_trust_and_level(self):
        se = "special_event_data: .se_data\n{\n\tjobs_before_first_loan: 2\n\tlevel_for_credit_raise[]: 0\n\tcredit_limit[]: 130000\n}\n"
        c = em.bank_cfg(None)
        c.update(trust_on=1, trust_limit=0)
        t, _n = em.credit_tiers(se, c)
        self.assertIn("jobs_before_first_loan: 9999", t.replace("\t", " ").replace("  ", " "))
        c.update(trust_limit=75000)
        t, _n = em.credit_tiers(se, c)
        limits = [int(x.split(":")[1]) for x in t.splitlines() if "credit_limit" in x]
        self.assertEqual(limits, [25000, 75000, 75000, 75000])


if __name__ == "__main__":
    unittest.main()
