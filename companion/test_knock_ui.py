"""0.73.22: the window knock wired to the game (knock_ui)."""
import types
import unittest
from unittest import mock

from companion import knock_ui
from companion.app_settings import DEFAULTS


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


class Park:
    def __init__(self, dist):
        self.spots, self.dist = [{"type": "truck_stop"}], dist

    def nearest(self, x, z, types=None):
        return self.spots[0], self.dist


class App(knock_ui.KnockMixin):
    def __init__(self, dist=5000.0, road=True, **kw):
        self.settings = S(**kw)
        self.parking = Park(dist)
        self.surfaces = types.SimpleNamespace(at=lambda x, z: ("asphalt", "asph_gen") if road else None)
        self.said, self.expenses, self.logs, self.toasts = [], [], [], []

    def t(self, k, **kw):
        return k

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a, **k):
        self.toasts.append(a)

    def scene_say_lines(self, name, role, lines):
        self.said.append((name, role, lines))

    def _ow_expense(self, cat, cents, reason, gt):
        self.expenses.append((cat, cents, reason))


def tel(**kw):
    d = {"truck.world.placement": [100.0, 0.0, 200.0], "truck.speed": 0.0, "truck.brake.parking": True,
         "game.time": 600, "game.paused": False, "job.on": False}
    d.update(kw)
    return d


class KnockUiTests(unittest.TestCase):
    def test_a_truck_stop_is_legal_nobody_comes(self):
        app = App(dist=40.0, road=False, knock_road=100)
        self.assertEqual(app._knock_place(tel()), "legal")
        self.assertFalse(app.knock_now(tel(), sleeping=True))
        self.assertEqual(app.said, [])

    def test_the_ramp_next_to_a_full_truck_stop_is_the_road(self):
        """0.74.17: right by the lot but on a road centre line = a ramp / shoulder, not the lot."""
        app = App(dist=40.0, road=True)
        self.assertEqual(app.where_parked(tel())["place"], "road")
        self.assertEqual(app._knock_place(tel()), "road")

    def test_past_a_rest_area_limit_a_trooper_or_dot_may_come(self):
        app = App(dist=40.0, road=False, knock_rest_over=100)
        app.parking.spots = [{"type": "rest_area"}]
        self.assertEqual(app._knock_place(tel()), "legal")
        with mock.patch("random.Random.random", return_value=0.0):
            self.assertTrue(app.knock_now(tel(), sleeping=True, place="rest_area"))   # the sleep stops
            self.assertEqual(app.said, [])                           # 0.74.25.56: he knocks first
            app._knock_visit_tick(tel())                             # woken in the seat: knocking, no talk yet
            self.assertEqual(app.said, [])
            self.assertTrue(app.knock_answer_open())
            app.knock_answer_press()                                 # [F] Answer the window: he talks
            app._knock_visit_tick(tel())
        self.assertTrue(app.said)
        self.assertEqual(app.expenses, [])                           # no ticket at a rest area

    def test_on_the_road_police_come_and_a_ticket_costs_money_and_ends_the_sleep(self):
        app = App(knock_road=100, knock_ticket=100)
        self.assertEqual(app._knock_place(tel()), "road")
        with mock.patch("random.Random.random", return_value=0.0):
            moved = app.knock_now(tel(), sleeping=True)
            app.knock_answer_press()                                 # woken in the seat: [F] Answer
            app._knock_visit_tick(tel())
        self.assertTrue(app.said)
        self.assertTrue(moved)
        self.assertEqual(len(app.expenses), 1)                      # a trooper first (random 0), a ticket (100 %)
        self.assertEqual(app.expenses[0][0], "fines")
        self.assertTrue(100 * 100 <= app.expenses[0][1] <= 300 * 100)

    def test_nobody_comes_while_you_wait_out_a_tornado(self):
        """2026-11-03 (the maintainer's parking ticket under a tornado): a severe warning or our storm sky = no knock."""
        import time
        for hold in ({"_tornado_until": time.monotonic() + 600}, {"_tstorm_until": time.monotonic() + 600},
                     {"_dbg_sky": "b"}):
            app = App(knock_road=100, knock_ticket=100)
            app.__dict__.update(hold)
            with mock.patch("random.Random.random", return_value=0.0):
                self.assertFalse(app.knock_now(tel(), sleeping=True))
            self.assertEqual((app.said, app.expenses), ([], []))
            self.assertIn("severe weather", app.logs[-1])
        app = App(knock_road=100, knock_ticket=100)
        app._tornado_until = time.monotonic() - 1                   # the warning is over: they come again
        with mock.patch("random.Random.random", return_value=0.0):
            self.assertTrue(app.knock_now(tel(), sleeping=True))

    def test_standing_in_the_cab_and_never_at_the_wheel_no_talk(self):
        """0.74.25.56 (the maintainer): not in the seat - no talk; a ticket, a warning or nothing, and he leaves."""
        app = App(knock_road=100, knock_ticket=100)
        app._mc_standing = True
        with mock.patch("random.Random.random", return_value=0.5):
            self.assertFalse(app.knock_now(tel(), sleeping=False))
        self.assertEqual(app._kvisit["visit"].where, "cab")
        self.assertTrue(app.knock_seat_answers())                    # by the seat: Answer instead of Sit
        self.assertTrue(app.knock_answer_open())                     # 2026-11-09: [F] / the dialogue's button anywhere
        with mock.patch("time.monotonic", return_value=1e9):          # long after his last knock
            app._knock_visit_tick(tel())
        self.assertEqual(app.said, [])
        self.assertIsNone(app._kvisit)
        self.assertTrue(app.toasts)                                  # what he left (or that he left)

    def test_standing_answer_at_the_seat_sits_you_down_and_he_talks(self):
        app = App(knock_road=100, knock_ticket=0)
        app._mc_standing = True
        with mock.patch("random.Random.random", return_value=0.5):
            app.knock_now(tel(), sleeping=False)
        app._knock_visit_tick(tel())
        self.assertEqual(app.said, [])
        app._mc_standing = False                                     # sat down WITHOUT answering: still no talk
        app._knock_visit_tick(tel())
        self.assertEqual(app.said, [])
        app.knock_answer_press()                                     # the seat point's Answer
        app._knock_visit_tick(tel())
        self.assertTrue(app.said)

    def test_on_the_couch_the_answer_button_takes_you_to_the_seat_and_he_talks(self):
        """2026-11-09 (the maintainer: a knock while on the couch - "nu am avut dialog, optiuni de raspuns, nimic")."""
        from companion import probe_dashboard
        sent = []
        app = App(knock_road=100, knock_ticket=0)
        app._mc_standing = True
        with mock.patch.object(probe_dashboard, "send_command", lambda line: sent.append(line) or True):
            with mock.patch("random.Random.random", return_value=0.5):
                app.knock_now(tel(), sleeping=False)
            self.assertTrue([s for s in sent if s.startswith("DIALOG show") and "knock_answer" in s])
            app._mc_standing = False
            app._cab_pose = "couch"
            app.knock_answer_press()
            self.assertIn("CABPOSE back 1.40", sent)
            app._knock_visit_tick(tel())
        self.assertTrue(app.said)

    def test_no_knock_in_a_stop_made_for_a_flat_tyre(self):
        """2026-11-09 (the maintainer: stopped for a flat, changed it, then a parking ticket - "not fair")."""
        app = App(knock_road=100, knock_ticket=100, knock_on=True)
        app._stop_excused = True
        d = tel(**{"game.time": 600})
        app._knock_tick(d)
        app._knock_tick(tel(**{"game.time": 600 + 24 * 60}))
        self.assertIsNone(getattr(app, "_kvisit", None))
        self.assertTrue(any("flat tyre" in m for m in app.logs))

    def test_switched_off_and_no_fine_switch(self):
        self.assertFalse(App(knock_on=False).knock_now(tel(), sleeping=True))
        app = App(knock_road=100, knock_ticket=100, knock_fines=False)
        with mock.patch("random.Random.random", return_value=0.0):
            app.knock_now(tel(), sleeping=False)
        self.assertEqual(app.expenses, [])

    def test_a_long_stop_knocks_once_after_its_limit(self):
        app = App(knock_road=100, knock_stand_min=20, knock_stand_max=20)
        with mock.patch.object(App, "knock_now", return_value=False) as k:
            app._knock_tick(tel(**{"game.time": 600}))
            app._knock_tick(tel(**{"game.time": 615}))
            self.assertEqual(k.call_count, 0)
            app._knock_tick(tel(**{"game.time": 621}))
            app._knock_tick(tel(**{"game.time": 700}))
            self.assertEqual(k.call_count, 1)                       # once per stop
            app._knock_tick(tel(**{"truck.speed": 10.0}))           # rolling: a new stop next time
            app._knock_tick(tel(**{"game.time": 800}))
            app._knock_tick(tel(**{"game.time": 821}))
            self.assertEqual(k.call_count, 2)


if __name__ == "__main__":
    unittest.main()
