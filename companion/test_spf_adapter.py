import json
import unittest
from pathlib import Path

from companion.spf_adapter import adapt

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spf_probe_schema2_fake_host.ndjson"

# Exact shape the dev-branch probe (wire schema 1) sends.
SCHEMA1 = {
    "game_time": 812,
    "truck": {"id": "peterbilt.579", "brand": "Peterbilt", "name": "579"},
    "fuel": {"amount": 310.5, "capacity": 568.0},
    "odometer": 1234.5,
    "position": {"x": -45123.4, "y": 12.5, "z": 30100.2},
    "cabin": "UNKNOWN",
    "chassis": "UNKNOWN",
    "source": "spf_framework",
    "event": "heartbeat",
}


class SchemaOneTests(unittest.TestCase):
    def test_nested_fields_become_scs_channel_keys(self):
        msg = adapt(SCHEMA1)
        t = msg.telemetry
        self.assertEqual(msg.schema, 1)
        self.assertEqual(t["game.time"], 812)
        self.assertEqual(t["truck.fuel.amount"], 310.5)
        self.assertEqual(t["truck.fuel.capacity"], 568.0)
        self.assertEqual(t["truck.id"], "peterbilt.579")
        self.assertEqual(t["truck.world.placement"], [-45123.4, 12.5, 30100.2])
        self.assertIsNone(msg.event)

    def test_schema1_never_sets_schema2_channels(self):
        t = adapt(SCHEMA1).telemetry
        for key in ("rest.stop", "truck.speed", "truck.brake.parking", "game.paused"):
            self.assertNotIn(key, t)

    def test_event_string_becomes_trucktel_shaped_event(self):
        msg = adapt(dict(SCHEMA1, event="player.fined"))
        self.assertEqual(msg.event, {"_": "player.fined"})  # schema 1 has no attributes

    def test_nulls_mean_unavailable(self):
        payload = dict(SCHEMA1, game_time=None, fuel={"amount": None, "capacity": None},
                       position={"x": None, "y": None, "z": None})
        t = adapt(payload).telemetry
        self.assertIsNone(t["game.time"])
        self.assertIsNone(t["truck.fuel.amount"])
        self.assertIsNone(t["truck.world.placement"])

    def test_empty_truck_strings_are_unavailable(self):
        t = adapt(dict(SCHEMA1, truck={"id": "", "brand": "", "name": ""})).telemetry
        self.assertIsNone(t["truck.id"])

    def test_booleans_are_not_numbers(self):
        self.assertIsNone(adapt(dict(SCHEMA1, game_time=True)).telemetry["game.time"])

    def test_rejects_non_object(self):
        with self.assertRaises(TypeError):
            adapt(["not", "an", "object"])


class SchemaTwoTests(unittest.TestCase):
    def test_fined_attributes_use_scs_attribute_ids(self):
        msg = adapt(dict(SCHEMA1, schema=2, event="player.fined",
                         event_data={"fine_amount": 250, "fine_offence": "speeding"}))
        self.assertEqual(msg.event, {"_": "player.fined", "fine.amount": 250, "fine.offence": "speeding"})

    def test_delivered_attributes(self):
        data = {"revenue": 12345, "earned_xp": 400, "cargo_damage": 0.02, "distance_km": 512.5,
                "delivery_time": 600, "auto_park_used": False, "auto_load_used": True}
        ev = adapt(dict(SCHEMA1, schema=2, event="job.delivered", event_data=data)).event
        self.assertEqual(ev["revenue"], 12345)
        self.assertEqual(ev["delivery.time"], 600)
        self.assertEqual(ev["auto.load.used"], True)
        self.assertEqual(ev["earned.xp"], 400)

    def test_schema2_channels(self):
        t = adapt(dict(SCHEMA1, schema=2, rest_stop=120, speed=-2.5, parking_brake=True,
                       engine_enabled=False, electric_enabled=True, paused=False)).telemetry
        self.assertEqual(t["rest.stop"], 120)
        self.assertEqual(t["truck.speed"], -2.5)
        self.assertIs(t["truck.brake.parking"], True)
        self.assertIs(t["truck.engine.enabled"], False)
        self.assertIs(t["game.paused"], False)

    def test_bank_finder_payload(self):
        bank = {"status": "found", "scan_ms": 29, "scanned_mb": 10, "filter": "vt=31",
                "offsets": {"money_account": 64}, "candidates": [{"addr": "0x7f", "money": 2868}, {"addr": "0x8", "money": True}]}
        t = adapt(dict(SCHEMA1, schema=2, bank=bank)).telemetry
        self.assertEqual(t["bank.status"], "found")
        self.assertEqual(t["bank.candidates"], [{"addr": "0x7f", "money": 2868}])
        self.assertIn("money_account=64", t["bank.diag"])
        self.assertEqual(t["bank.count"], 1)
        self.assertNotIn("bank.status", adapt(SCHEMA1).telemetry)

    def test_trailer_damage(self):
        t = adapt(dict(SCHEMA1, schema=2, trailer={"body": 0.27, "chassis": 0.1, "wheels": 0.02, "cargo": 0.03})).telemetry
        self.assertEqual((t["trailer.wear.body"], t["trailer.cargo.damage"]), (0.27, 0.03))
        self.assertIsNone(adapt(dict(SCHEMA1, schema=2, trailer=None)).telemetry["trailer.wear.body"])

    def test_lifecycle_events_are_prefixed(self):
        for reason in ("world_reload", "world_unloaded", "world_ready", "connected"):
            self.assertEqual(adapt(dict(SCHEMA1, event=reason)).event, {"_": f"spf.{reason}"})

    def test_unknown_event_and_keys_warn(self):
        self.assertTrue(adapt(dict(SCHEMA1, event="mystery")).warnings)
        msg = adapt(dict(SCHEMA1, event="player.fined", event_data={"weird": 1}))
        self.assertTrue(any("weird" in w for w in msg.warnings))

    def test_real_probe_output_fixture_adapts_cleanly(self):
        lines = FIXTURE.read_bytes().splitlines()
        self.assertGreater(len(lines), 10)
        seen = {}
        for line in lines:
            msg = adapt(json.loads(line))
            self.assertEqual(msg.schema, 2)
            self.assertEqual(msg.warnings, ())
            if msg.event:
                seen[msg.event["_"]] = msg.event
        self.assertEqual(seen["player.fined"]["fine.amount"], 250)
        self.assertEqual(seen["player.use.ferry"]["source.name"], 'Port "Alpha" \\ Ünïcødé\ttab')
        self.assertIn("spf.world_unloaded", seen)
        self.assertIn("spf.world_ready", seen)

class OverlayEventTests(unittest.TestCase):
    def test_the_probe_overlay_events_reach_the_app(self):
        # 0.73.72: these were dropped as "unrecognised" - the radial / pump / inventory never heard a click
        from companion import spf_adapter
        for reason in ("radial", "pump", "inv", "inspect", "hold"):
            out = spf_adapter.adapt({"schema": 2, "event": reason, "event_data": {"seq": 3, "pick": "water"}})
            self.assertEqual(out.event["_"], "spf." + reason)
            self.assertEqual(out.event["seq"], 3)
            self.assertFalse([w for w in out.warnings if "unrecognised" in w])


if __name__ == "__main__":
    unittest.main()
