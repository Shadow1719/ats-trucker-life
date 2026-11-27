"""0.74.14: the monthly insurance premium (insurance.py,  section 5 - the worked examples)."""
import unittest

from companion.insurance import Policy, claim_weights, depreciated, monthly


class PremiumTests(unittest.TestCase):
    def test_req_089_examples(self):
        # established, $100k, 10,000 mi / 30 days, occupational accident on
        self.assertAlmostEqual(monthly(100000, 10000, False, 0, 0, occ=True), 1252.73, places=2)
        self.assertAlmostEqual(monthly(100000, 10000, False, 1, 0, occ=True), 1474.40, places=1)
        self.assertAlmostEqual(monthly(100000, 10000, False, 0, 1, occ=True), 1806.90, places=1)
        self.assertAlmostEqual(monthly(100000, 10000, False, 0, 0, relaxed=True, occ=True), 920.23, places=2)
        self.assertAlmostEqual(monthly(100000, 10000, True, 0, 0, occ=True), 1577.73, places=2)    # a new company

    def test_claims_age_out_and_value_depreciates(self):
        self.assertEqual(claim_weights([(990, 0), (600, 0), (300, 3_000_000), (-200, 0)], 1000), (1.5, 0.5))
        self.assertEqual(depreciated(200000, 0), 200000)
        self.assertEqual(depreciated(200000, 160934.4), 184000)                  # 100,000 mi: -8 %
        self.assertEqual(depreciated(200000, 10_000_000), 60000)                # never under 30 %

    def test_billing_every_30_days_once(self):
        p = Policy()
        q = lambda miles: 1000.0                                                 # noqa: E731
        self.assertIsNone(p.tick(100, 0, q))                                     # the policy starts
        self.assertIsNone(p.tick(129, 10000, q))
        pid, bill, days = p.tick(130, 16093, q)
        self.assertEqual((bill, days), (1000.0, 30))
        again = Policy.from_dict(p.to_dict())
        self.assertIsNone(again.tick(131, 17000, q))
        self.assertEqual(again.start_day, 130)


class AuditPolicyTests(unittest.TestCase):
    """0.74.23.41: a audit 2026-10-30 F01-F03 ( section 5.2)."""

    def test_f02_a_crash_never_reprices_the_days_already_gone(self):
        state = {"minor": 0}
        q = lambda miles: monthly(100000, 10000, False, state["minor"], 0)     # noqa: E731
        p = Policy()
        p.tick(100, 0, q, "T1")
        for day in range(101, 130):
            self.assertIsNone(p.tick(day, 0, q, "T1"))
        state["minor"] = 1                                                     # an incident on the last day
        pid, bill, days = p.tick(130, 0, q, "T1")
        self.assertEqual((bill, days), (1108.33, 30))                          # was $1,330 (the new price, backwards)
        self.assertAlmostEqual(p.rate, 1108.33, places=2)                      # the term's price holds ...
        for day in range(131, 461):
            p.tick(day, 0, q, "T1")
        self.assertGreater(p.rate, 1108.33)                                    # ... until the renewal

    def test_f03_days_switched_off_are_never_billed(self):
        q = lambda miles: 1000.0                                               # noqa: E731
        p = Policy()
        p.tick(100, 0, q, "T1")
        p.tick(110, 0, q, "T1")                                                # 10 covered days
        for day in range(111, 160):
            p.pause(day)                                                       # switched off
        got = None
        for day in range(160, 200):
            got = got or p.tick(day, 0, q, "T1")
        pid, bill, days = got
        self.assertLess(days, 60)
        self.assertEqual(bill, round(1000.0 * days / 30, 2))                   # was $2,000 for 60 days

    def test_new_truck_is_priced_from_that_day_on(self):
        rates = {"T1": 1000.0, "T2": 2000.0}
        cur = {"t": "T1"}
        q = lambda miles: rates[cur["t"]]                                      # noqa: E731
        p = Policy()
        p.tick(100, 0, q, "T1")
        p.tick(115, 0, q, "T1")
        cur["t"] = "T2"
        p.tick(116, 0, q, "T2")
        pid, bill, days = p.tick(130, 0, q, "T2")
        self.assertEqual(bill, round(1000.0 * 16 / 30 + 2000.0 * 14 / 30, 2))

    def test_f01_one_wreck_is_one_minor_incident(self):
        from companion.insurance import incidents
        self.assertEqual(incidents([(10, 14400.0), (10, 14405.0), (10, 14460.0), (12, 17300.0)]), [10, 12])
        self.assertEqual(claim_weights([(d, 0) for d in incidents([(10, None), (10, None)])], 20), (2.0, 0.0))
