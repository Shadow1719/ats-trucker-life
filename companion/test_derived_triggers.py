import unittest

from companion.derived_triggers import DerivedTriggerDetector


def names(triggers):
    return [t.name for t in triggers]


class TimeTests(unittest.TestCase):
    def test_sleep_needs_jump_and_rest_timer_reset(self):
        d = DerivedTriggerDetector()
        out = d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1540, "rest.stop": 660})
        self.assertEqual(names(out), ["time_skip", "sleep"])
        self.assertEqual(out[1].extra, {"sleep.minutes": 540})
        self.assertEqual(out[1].evidence["status"], "EXPERIMENTAL")

    def test_rest_timer_not_reset_is_not_sleep(self):
        d = DerivedTriggerDetector()
        out = d.on_state({"game.time": 1000, "rest.stop": 600}, {"game.time": 1540, "rest.stop": 60})
        self.assertEqual(names(out), ["time_skip"])

    def test_small_jump_is_nothing(self):
        d = DerivedTriggerDetector()
        self.assertEqual(d.on_state({"game.time": 1000}, {"game.time": 1030}), [])

    def test_skip_below_sleep_threshold_is_not_sleep(self):
        d = DerivedTriggerDetector(time_skip_min_jump=60, sleep_min_jump=120)
        out = d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1090, "rest.stop": 660})
        self.assertEqual(names(out), ["time_skip"])

    def test_ferry_or_train_blocks_sleep(self):
        for ev in ("player.use.ferry", "player.use.train"):
            d = DerivedTriggerDetector()
            d.on_event(ev)
            out = d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1540, "rest.stop": 660})
            self.assertEqual(names(out), ["time_skip"])
            self.assertTrue(out[0].evidence["recent_ferry_or_train"])

    def test_travel_grace_expires(self):
        d = DerivedTriggerDetector(travel_grace=3)
        d.on_event("player.use.ferry")
        for _ in range(5):
            d.on_state({"game.time": 1}, {"game.time": 1})
        out = d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1540, "rest.stop": 660})
        self.assertIn("sleep", names(out))

    def test_world_reload_blocks_sleep_but_keeps_evidence(self):
        d = DerivedTriggerDetector()
        d.on_event("spf.world_reload")
        # the jump across the reload itself is ignored (new baseline)
        self.assertEqual(d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1540, "rest.stop": 660}), [])
        # a further jump right after it is flagged, never called sleep
        out = d.on_state({"game.time": 1540, "rest.stop": 60}, {"game.time": 2080, "rest.stop": 660})
        self.assertEqual(names(out), ["time_skip"])
        self.assertTrue(out[0].evidence["recent_world_reload"])

    def test_reconnect_first_state_is_only_a_baseline(self):
        d = DerivedTriggerDetector()
        d.on_event("spf.connected")
        # the pair spanning the telemetry gap is not trusted...
        self.assertEqual(d.on_state({"game.time": 1000, "rest.stop": 60}, {"game.time": 1540, "rest.stop": 660}), [])
        # ...but the next real jump is evaluated normally
        out = d.on_state({"game.time": 1540, "rest.stop": 60}, {"game.time": 2080, "rest.stop": 660})
        self.assertIn("sleep", names(out))

    def test_zeroed_world_ready_state_is_not_a_sleep_or_refuel(self):
        # Real ATS 1.60 sequence: world_ready with zeros, real values ~9 msgs later.
        d = DerivedTriggerDetector()
        d.on_event("spf.world_ready")
        zero = {"game.time": 0, "rest.stop": 0, "truck.fuel.amount": 0.0, "truck.speed": 0.0}
        for _ in range(9):
            self.assertEqual(d.on_state(zero, zero), [])
        loaded = {"game.time": 7623, "rest.stop": 719, "truck.fuel.amount": 438.26, "truck.speed": 0.0}
        out = d.on_state(zero, loaded)
        for _ in range(5):
            out += d.on_state(loaded, loaded)
        self.assertEqual(out, [])

    def test_zero_game_time_never_counts_even_without_lifecycle_event(self):
        d = DerivedTriggerDetector()
        out = d.on_state({"game.time": 0, "rest.stop": 0}, {"game.time": 7623, "rest.stop": 719})
        self.assertEqual(out, [])

    def test_four_hour_sleep_is_detected(self):
        d = DerivedTriggerDetector()  # real capture: 7733 -> 7973, rest 719 -> 840
        out = d.on_state({"game.time": 7733, "rest.stop": 719}, {"game.time": 7973, "rest.stop": 840})
        self.assertEqual(names(out), ["time_skip", "sleep"])

    def test_schema1_without_rest_timer_cannot_claim_sleep(self):
        d = DerivedTriggerDetector()
        out = d.on_state({"game.time": 1000}, {"game.time": 1540})
        self.assertEqual(names(out), ["time_skip"])


class RefuelTests(unittest.TestCase):
    def run_fuel(self, d, series, speeds=None):
        out = []
        prev = {"game.time": 10, "truck.fuel.amount": series[0], "truck.speed": 0.0}
        for i, fuel in enumerate(series[1:]):
            cur = {"game.time": 10, "truck.fuel.amount": fuel,
                   "truck.speed": (speeds[i] if speeds else 0.0)}
            out += d.on_state(prev, cur)
            prev = cur
        return out

    def test_one_trigger_per_episode(self):
        d = DerivedTriggerDetector()
        out = self.run_fuel(d, [100, 160, 220, 280, 340, 340, 340, 340, 340])
        self.assertEqual(names(out), ["refuel"])
        self.assertAlmostEqual(out[0].extra["refuel.liters"], 240)
        self.assertEqual(out[0].evidence["closed_by"], "idle")

    def test_movement_closes_episode(self):
        d = DerivedTriggerDetector()
        out = self.run_fuel(d, [100, 200, 300, 299], speeds=[0, 0, 5.0])
        self.assertEqual(names(out), ["refuel"])
        self.assertEqual(out[0].evidence["closed_by"], "movement")

    def test_fuel_rising_while_driving_is_ignored(self):
        d = DerivedTriggerDetector()
        out = self.run_fuel(d, [100, 150, 200, 200, 200, 200], speeds=[20, 20, 20, 20, 20])
        self.assertEqual(out, [])

    def test_tiny_top_up_is_ignored(self):
        d = DerivedTriggerDetector()
        out = self.run_fuel(d, [100, 103, 103, 103, 103, 103])
        self.assertEqual(out, [])

    def test_reconnect_drops_open_episode(self):
        d = DerivedTriggerDetector()
        self.run_fuel(d, [100, 200])
        d.on_event("spf.connected")
        out = self.run_fuel(d, [200, 200, 200, 200, 200])
        self.assertEqual(out, [])


if __name__ == "__main__":
    unittest.main()
