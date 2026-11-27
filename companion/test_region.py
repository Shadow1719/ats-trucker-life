import unittest

from companion.region import Whereabouts, region_of

CITIES = {"helena": {"name": "Helena", "country": "montana"}, "calgary": {"name": "Calgary", "country": "kalberta"},
          "3riviere": {"name": "Trois-Rivière", "country": "quebec"}, "el_paso": {"name": "El Paso", "country": "texas"},
          "sheridan": {"name": "Sheridan", "country": "wyoming"}}


class RegionTests(unittest.TestCase):
    def test_states_to_regions(self):
        self.assertEqual([region_of(s) for s in ("texas", "kalberta", "quebec", "montana", "ncarolina", "kalaska", "mars")],
                         ["texas", "canada", "canada", "rockies", "south", "alaska", None])

    def test_city_crossings_and_tags(self):
        w = Whereabouts(CITIES)
        w.update("Helena", now=0)
        self.assertEqual((w.state, w.region), ("montana", "rockies"))
        tags = w.tags({"world.city_dist": 900, "game.time": 2 * 1440 + 60}, now=1)
        self.assertEqual(tags, {"rockies", "in_city", "weekday"})          # no crossing on the first city
        w.update("Sheridan", now=10)                                        # Montana -> Wyoming
        self.assertIn("border_crossing", w.tags({}, now=20))
        self.assertNotIn("country_crossing", w.tags({}, now=20))
        w.update("Calgary", now=30)                                         # into Canada
        t = w.tags({"world.city_dist": 50000, "game.time": 5 * 1440}, now=40)
        self.assertTrue({"canada", "country_crossing", "border_crossing", "remote", "weekend"} <= t)
        self.assertNotIn("border_crossing", w.tags({}, now=400))            # a few minutes later
        w.update("Trois-Riviere", now=500)                                  # accents don't matter
        self.assertEqual(w.state, "quebec")
        w.update("Nowhere Town", now=600)                                   # unknown city: keep the last state
        self.assertEqual(w.state, "quebec")


if __name__ == "__main__":
    unittest.main()
