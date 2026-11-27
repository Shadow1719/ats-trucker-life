"""0.74.25.56: the knock before the talk (knock_visit.py) - by how the driver is."""
import random
import unittest

from companion.knock_visit import INSISTENT, SHORT, Visit, outcome


def run(v, where_at, until=80):
    ev = []
    for i in range(until):
        ev += [(i,) + a for a in v.tick(float(i), where_at(i))]
    return ev


class VisitTests(unittest.TestCase):
    def test_at_the_wheel_a_knock_or_two_then_he_talks(self):
        for seed in range(20):
            ev = run(Visit("seat", 0.0, random.Random(seed)), lambda i: "seat")
            knocks = [e for e in ev if e[1] == "knock"]
            self.assertIn(len(knocks), (1, 2))
            self.assertTrue(all(e[2] in SHORT for e in knocks))
            self.assertEqual(ev[-1][1:], ("talk", False))
            self.assertLess(ev[-1][0], 6)                            # right after his knocks

    def test_standing_more_knocks_and_he_leaves_if_you_never_come(self):
        for seed in range(20):
            ev = run(Visit("cab", 0.0, random.Random(seed)), lambda i: "cab")
            self.assertGreaterEqual(len([e for e in ev if e[1] == "knock"]), 3)
            self.assertEqual(ev[-1][1:], ("left",))

    def test_standing_and_you_come_to_the_seat_he_talks_you_answered(self):
        ev = run(Visit("cab", 0.0, random.Random(1)), lambda i: "seat" if i >= 7 else "cab")
        self.assertEqual(ev[-1], (7, "talk", True))

    def test_asleep_insistent_and_sometimes_he_gives_up(self):
        ends = set()
        for seed in range(60):
            ev = run(Visit("sleep", 0.0, random.Random(seed)), lambda i: "cab")
            self.assertTrue(all(e[2] in INSISTENT for e in ev if e[1] == "knock"))
            self.assertGreaterEqual(len([e for e in ev if e[1] == "knock"]), 3)
            ends.add(ev[-1][1])
        self.assertEqual(ends, {"gave_up", "left"})                 # both happen

    def test_outcome_a_guard_never_tickets(self):
        rng = random.Random(0)
        self.assertNotIn("ticket", {outcome(rng, False, "road", 100) for _ in range(200)})
        self.assertIn("ticket", {outcome(rng, True, "road", 100) for _ in range(50)})
        self.assertEqual({outcome(rng, True, "company_lot", 100) for _ in range(200)}, {"warning", "none"})


if __name__ == "__main__":
    unittest.main()
