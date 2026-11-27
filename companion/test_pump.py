"""0.73.62: the pump card terminal - what the app sends after a refuel and what the clicks do."""
import unittest
from unittest import mock

from companion import loyalty, probe_dashboard, pump_ui


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k)


class App(pump_ui.PumpMixin):
    def __init__(self):
        self.settings = S(pump_sounds=False)
        self.loyalty = loyalty.Loyalty([])
        self.loyalty_path = None
        self.loyalty.save = lambda p: None
        self.logs, self.toasts, self.sent = [], [], []
        self._loy_time = 10_000
        self.data_dir = "."

    def t(self, key, **kw):
        return key + ("(" + ",".join(f"{k}={v}" for k, v in sorted(kw.items())) + ")" if kw else "")

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a, **k):
        self.toasts.append(a)


class PumpTests(unittest.TestCase):
    def setUp(self):
        self.app = App()
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.app.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)

    def fields(self):
        line = [c for c in self.app.sent if c.startswith("PUMP show ")][-1]
        return line[len("PUMP show "):].split("\t")

    def test_card_refuel_sends_the_terminal(self):
        self.app.loyalty.join("Gallon Oil", 0)
        ev = self.app.loyalty.on_refuel(400.0, "Gallon Oil", 10_000)
        self.assertTrue(self.app.pump_show("Gallon Oil", ev, 105.7))
        f = self.fields()
        self.assertEqual(len(f), 20)
        self.assertEqual((f[1], f[2], f[12]), ("Gallon Oil", "bronze", "card"))
        self.assertEqual(int(f[4]), ev["points"])
        self.assertTrue(f[7].startswith("pump_next("))            # gallons to Silver
        self.assertIn("receipt:", f[9])
        self.assertEqual(len(f[10].split("|")), 7)                 # the receipt lines
        self.assertEqual([o.split(":")[0] for o in f[9].split("|")], ["receipt", "t_pts", "done"])

    def test_middle_key_keeps_points_out_of_the_store(self):
        lo = self.app.loyalty
        lo.join("Gallon Oil", 0)
        ev = lo.on_refuel(400.0, "Gallon Oil", 10_000)
        self.app.pump_show("Gallon Oil", ev, 105.7)
        self.app._pump_pick("t_pts")
        self.assertFalse(lo.cards["Gallon Oil"].use_points)
        self.assertEqual(self.app.sent[-1], "PUMP opt t_pts	pump_pts_off")
        pts = lo.cards["Gallon Oil"].points
        self.assertEqual(lo.cover("food", 900, "Gallon Oil", 10_000), 0)      # nothing paid, points kept
        self.assertEqual(lo.cards["Gallon Oil"].points, pts)
        self.app._pump_pick("t_pts")
        self.assertGreater(lo.cover("food", 900, "Gallon Oil", 10_000), 0)

    def test_no_card_offers_to_join_and_join_makes_one(self):
        self.assertTrue(self.app.pump_show("Chemron", None))
        f = self.fields()
        self.assertEqual(f[12], "join")
        self.app._pump_pick("join")
        self.assertIn("Chemron", self.app.loyalty.cards)

    def test_perks_sticker_lists_the_program(self):
        self.app.pump_show("Hearts", None)
        perks = self.fields()[19].split("|")
        self.assertTrue(perks[0].startswith("pp_title("))
        self.assertTrue(any(x.startswith("pp_disc(") for x in perks))           # Hearts: 10 % off food
        self.assertFalse(any(x.startswith("pp_shower(") for x in perks))        # and no showers
        self.app.settings.d["pump_perks"] = False
        self.app.pump_show("Hearts", None)
        self.assertEqual(self.fields()[19], "")

    def test_off_sends_nothing(self):
        self.app.settings.d["pump_on"] = False
        self.assertFalse(self.app.pump_show("Chemron", None))
        self.assertEqual(self.app.sent, [])

    def test_member_number_is_stable_and_masked(self):
        self.assertEqual(pump_ui.member_number("GP"), pump_ui.member_number("GP"))
        self.assertTrue(pump_ui.member_number("GP").startswith("**** "))
        self.assertEqual(pump_ui.card_png("Nobody", "gold"), "-") if not pump_ui.CARDS.exists() else None


if __name__ == "__main__":
    unittest.main()
