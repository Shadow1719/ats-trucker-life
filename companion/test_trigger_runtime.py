import unittest

from companion.trigger_runtime import TriggerRuntime


class TriggerRuntimeTests(unittest.TestCase):
    def test_real_trucktel_fine_event(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append)
        rt.ingest_event({
            "_": "player.fined",
            "fine.offence": "red_signal",
            "fine.amount": 450,
        })
        self.assertEqual(seen[0].trigger_id, "event.player.fined")
        self.assertEqual(seen[0].action, "record_fine")
        self.assertEqual(seen[0].capability, "PROVEN")
        self.assertEqual(seen[0].evidence["fine.amount"], 450)

    def test_real_trucktel_job_delivery(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append)
        rt.ingest_event({
            "_": "job.delivered",
            "revenue": 12345,
            "earned.xp": 804,
            "cargo.damage": 0.02,
        })
        self.assertEqual(seen[0].trigger_id, "event.job.delivered")
        self.assertEqual(seen[0].action, "record_job_delivery")

    def test_real_flat_fuel_delta_is_candidate_only(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append, config={"refuel_cooldown_s": 0})
        rt.ingest_telemetry({
            "truck.id": "vehicle.1",
            "truck.fuel.amount": 100.0,
            "truck.local.velocity.linear": [0.0, 0.0, 0.0],
        })
        rt.ingest_telemetry({
            "truck.fuel.amount": 130.0,
            "truck.local.velocity.linear": [0.0, 0.0, 0.0],
        })
        refuels = [x for x in seen if x.action == "confirm_refuel_payment"]
        self.assertEqual(len(refuels), 1)
        self.assertEqual(refuels[0].evidence["gain_l"], 30.0)
        self.assertEqual(refuels[0].capability, "EXPERIMENTAL")

    def test_fuel_increase_while_driving_not_candidate(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append, config={"refuel_cooldown_s": 0})
        rt.ingest_telemetry({
            "truck.id": "vehicle.1",
            "truck.fuel.amount": 100.0,
            "truck.local.velocity.linear": [10.0, 0.0, 0.0],
        })
        rt.ingest_telemetry({
            "truck.fuel.amount": 130.0,
            "truck.local.velocity.linear": [10.0, 0.0, 0.0],
        })
        self.assertFalse(any(x.action == "confirm_refuel_payment" for x in seen))

    def test_time_jump(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append)
        rt.ingest_telemetry({"game.time": 100})
        rt.ingest_telemetry({"game.time": 460})
        self.assertTrue(any(x.action == "classify_time_skip" for x in seen))

    def test_time_rollback(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append)
        rt.ingest_telemetry({"game.time": 500})
        rt.ingest_telemetry({"game.time": 100})
        self.assertTrue(any(x.action == "reset_session_state" for x in seen))

    def test_ordinary_driving_is_quiet(self):
        seen = []
        rt = TriggerRuntime(on_trigger=seen.append)
        rt.ingest_telemetry({
            "truck.id": "vehicle.1",
            "truck.fuel.amount": 100.0,
            "game.time": 500,
            "truck.local.velocity.linear": [12.0, 0.0, 0.0],
        })
        for t in range(501, 511):
            rt.ingest_telemetry({
                "game.time": t,
                "truck.fuel.amount": 99.9,
                "truck.local.velocity.linear": [12.0, 0.0, 0.0],
            })
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
