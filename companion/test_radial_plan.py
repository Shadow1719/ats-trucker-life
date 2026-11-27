"""0.74.8: the X ring - adaptive, two levels, organic favorites (radial_plan.py;  approved by the maintainer)."""
import unittest

from companion.radial_plan import CATS, FOOT, Usage, plan, state_of


def rows(*ids):
    return [(i, i.upper(), "", True) for i in ids]


ALL = rows("cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather", "weigh", "shop", "sleep",
           "pretrip", "noloads", "radio", "radio_next", "radio_prev", "mc_seat", "rw_out", "rw_rest")


def top(ring):
    return [r[0] for r in ring if not r[4]]


class PlanTests(unittest.TestCase):
    def test_states(self):
        self.assertEqual(state_of(True, False, False), "driving")
        self.assertEqual(state_of(False, False, False), "driving")       # a red light: still driving
        self.assertEqual(state_of(False, True, False), "parked")
        self.assertEqual(state_of(False, True, True), "foot")

    def test_driving_cb_and_radio_in_categories(self):
        ring = plan(ALL, "driving")
        self.assertEqual(top(ring), ["cat:cb", "cat:radio"])
        self.assertEqual([r[0] for r in ring if r[4] == "cat:cb"], list(CATS["cb"]))
        self.assertNotIn("weigh", [r[0] for r in ring])                 # no services while driving
        self.assertTrue(all(r[5] == "c" for r in ring if r[0].startswith("cat:")))

    def test_parked_services_radio_cabin_no_cb(self):
        ring = plan(ALL, "parked")
        self.assertEqual(top(ring), ["cat:services", "cat:radio", "mc_seat"])   # the cabin: one item
        self.assertNotIn("cb_police", [r[0] for r in ring])

    def test_on_foot_flat_and_no_radio(self):
        ring = plan(ALL, "foot")
        self.assertEqual(top(ring), list(FOOT))
        self.assertFalse(any(r[0].startswith("radio") for r in ring))

    def test_one_usable_item_shows_directly_and_short_rings_are_flat(self):
        few = rows("cb_police", "radio")                                   # the player ticked only these two
        self.assertEqual(top(plan(few, "driving")), ["cb_police", "radio"])
        ring = plan(rows("cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather", "radio"),
                    "driving")
        self.assertEqual(top(ring), ["cat:cb", "radio"])                  # radio alone: no category for it

    def test_favorites_are_extra_wedges_and_stay_in_their_category(self):
        ring = plan(ALL, "driving", favorites=["cb_police"], new_fav="cb_police")
        self.assertEqual(top(ring), ["cat:cb", "cat:radio", "cb_police"])
        self.assertEqual([r[5] for r in ring if r[0] == "cb_police" and not r[4]], ["fn"])
        self.assertIn("cb_police", [r[0] for r in ring if r[4] == "cat:cb"])


class UsageTests(unittest.TestCase):
    def test_grows_from_use_and_stays_put(self):
        u = Usage()
        for _ in range(2):
            u.record("driving", "cb_police")
        self.assertEqual(u.favorites("driving"), [])                      # not yet
        u.record("driving", "cb_police")
        self.assertEqual(u.favorites("driving"), ["cb_police"])
        self.assertEqual(u.seen("driving"), "cb_police")                  # marked new once
        self.assertIsNone(u.seen("driving"))
        for _ in range(3):
            u.record("driving", "radio")
        self.assertEqual(u.favorites("driving"), ["cb_police", "radio"])  # the first keeps its slot
        self.assertEqual(u.favorites("parked"), [])                       # each state its own

    def test_a_newcomer_must_clearly_beat_a_favorite(self):
        u = Usage()
        for a in ("cb_police", "radio"):
            for _ in range(4):
                u.record("driving", a)
        for _ in range(4):
            u.record("driving", "cb_traffic")
        self.assertEqual(sorted(u.favorites("driving")), ["cb_police", "radio"])   # not clearly better yet
        for _ in range(8):
            u.record("driving", "cb_traffic")
        favs = u.favorites("driving")
        self.assertIn("cb_traffic", favs)
        self.assertEqual(len(favs), 2)

    def test_round_trip(self):
        u = Usage()
        for _ in range(3):
            u.record("parked", "weigh")
        again = Usage(u.to_dict())
        self.assertEqual(again.favorites("parked"), ["weigh"])
        self.assertEqual(Usage(None).favorites("parked"), [])


if __name__ == "__main__":
    unittest.main()
