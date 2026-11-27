import unittest

from companion.cb_library import presence_share


class PresenceTests(unittest.TestCase):
    def test_share_by_region(self):
        p = "midwest:0.3|central_plains:0.2|texas_gulf:0.2|pacific:0.3"
        self.assertAlmostEqual(presence_share(p, "midwest"), 0.3)
        self.assertAlmostEqual(presence_share(p, "plains"), 0.2)
        self.assertAlmostEqual(presence_share(p, "south"), 0.1)                 # half of the Gulf
        self.assertAlmostEqual(presence_share(p, "pacific_northwest"), 0.15)    # old "pacific" covers it in part
        self.assertEqual(presence_share(p, "canada"), 0.0)                      # passing through only

    def test_no_data_means_no_weighting(self):
        self.assertIsNone(presence_share("", "texas"))
        self.assertIsNone(presence_share("midwest:0.5", None))
        self.assertIsNone(presence_share("midwest:0.5", "atlantis"))


if __name__ == "__main__":
    unittest.main()
