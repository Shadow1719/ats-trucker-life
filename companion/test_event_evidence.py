import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType

from companion import event_fixtures as fx
from companion.event_evidence import (
    MISSING,
    MISSING_MARKER,
    EvidenceWindow,
    build_evidence_record,
    classify_job_delivered,
    classify_player_fined,
    compute_state_deltas,
    detect_event_type,
    detect_fuel_change_candidate,
    detect_time_skip_candidate,
    detect_world_reload_candidate,
    export_evidence,
)
from companion.evidence_inspector import inspect_session, write_evidence


class DetectEventTypeTests(unittest.TestCase):
    def test_reads_declared_type_key(self) -> None:
        self.assertEqual(detect_event_type(fx.player_fined_event()), "player.fined")

    def test_missing_type_key_is_unknown(self) -> None:
        self.assertIsNone(detect_event_type({"amount": 1}))

    def test_empty_type_value_is_unknown(self) -> None:
        self.assertIsNone(detect_event_type({"_": ""}))

    def test_custom_type_key(self) -> None:
        self.assertEqual(
            detect_event_type({"type": "job.delivered"}, type_key="type"),
            "job.delivered",
        )


class EvidenceWindowFreezingTests(unittest.TestCase):
    def test_raw_payload_is_preserved_after_source_mutation(self) -> None:
        raw = {"_": "player.fined", "amount": 250.0, "nested": {"a": 1}}
        window = EvidenceWindow(event_type="player.fined", captured_at_utc="t0", raw_event=raw)

        raw["amount"] = 999.0
        raw["nested"]["a"] = 999

        self.assertEqual(window.raw_event["amount"], 250.0)
        self.assertEqual(window.raw_event["nested"]["a"], 1)

    def test_raw_payload_cannot_be_mutated_directly(self) -> None:
        window = EvidenceWindow(
            event_type="player.fined", captured_at_utc="t0", raw_event={"amount": 1}
        )
        self.assertIsInstance(window.raw_event, MappingProxyType)
        with self.assertRaises(TypeError):
            window.raw_event["amount"] = 2

    def test_window_itself_is_frozen(self) -> None:
        window = EvidenceWindow(event_type="player.fined", captured_at_utc="t0", raw_event={})
        with self.assertRaises(dataclasses.FrozenInstanceError):
            window.event_type = "job.delivered"  # type: ignore[misc]

    def test_nested_lists_are_frozen_to_tuples(self) -> None:
        window = EvidenceWindow(
            event_type="job.delivered",
            captured_at_utc="t0",
            raw_event={"items": [1, 2, {"x": 3}]},
        )
        self.assertEqual(window.raw_event["items"], (1, 2, MappingProxyType({"x": 3})))


class StateDeltaTests(unittest.TestCase):
    def test_no_deltas_without_both_snapshots(self) -> None:
        self.assertEqual(compute_state_deltas(None, {"a": 1}), ())
        self.assertEqual(compute_state_deltas({"a": 1}, None), ())
        self.assertEqual(compute_state_deltas(None, None), ())

    def test_unchanged_fields_produce_no_delta(self) -> None:
        deltas = compute_state_deltas({"a": 1, "b": 2}, {"a": 1, "b": 2})
        self.assertEqual(deltas, ())

    def test_changed_field_is_reported(self) -> None:
        deltas = compute_state_deltas({"fuel": 40.0}, {"fuel": 200.0})
        self.assertEqual(len(deltas), 1)
        self.assertEqual(deltas[0].key, "fuel")
        self.assertEqual(deltas[0].before, 40.0)
        self.assertEqual(deltas[0].after, 200.0)

    def test_field_missing_after_is_distinct_from_null(self) -> None:
        deltas = compute_state_deltas({"a": None}, {})
        self.assertEqual(len(deltas), 1)
        self.assertIsNone(deltas[0].before)
        self.assertIs(deltas[0].after, MISSING)

    def test_field_present_both_sides_as_null_has_no_delta(self) -> None:
        self.assertEqual(compute_state_deltas({"a": None}, {"a": None}), ())

    def test_window_computes_deltas_from_before_after(self) -> None:
        before, after = fx.fuel_increase_pair()
        window = EvidenceWindow(
            event_type="<unknown>",
            captured_at_utc="t0",
            raw_event={},
            before_telemetry=before,
            after_telemetry=after,
        )
        keys = {d.key for d in window.state_deltas}
        self.assertIn("truck.fuel", keys)
        self.assertIn("game.time", keys)


class PlayerFinedClassificationTests(unittest.TestCase):
    def _window(self, raw_event: dict) -> EvidenceWindow:
        event_type = detect_event_type(raw_event)
        return EvidenceWindow(event_type=event_type, captured_at_utc="t0", raw_event=raw_event)

    def test_amount_and_reason_are_surfaced_when_present(self) -> None:
        window = self._window(fx.player_fined_event(amount=250.0, reason="speeding"))
        result = classify_player_fined(window)
        self.assertIsNotNone(result)
        self.assertEqual(result.label, "player_fined")
        self.assertFalse(result.is_candidate)
        self.assertEqual(result.evidence["fine.amount"], 250.0)
        self.assertTrue(result.evidence["fine.amount_present"])
        self.assertEqual(result.evidence["fine.offence"], "speeding")
        self.assertTrue(result.evidence["fine.offence_present"])

    def test_missing_amount_is_not_defaulted(self) -> None:
        window = self._window(fx.player_fined_event_missing_amount())
        result = classify_player_fined(window)
        self.assertIsNotNone(result)
        self.assertEqual(result.evidence["fine.amount"], MISSING_MARKER)
        self.assertFalse(result.evidence["fine.amount_present"])
        # amount must never be silently treated as 0 or any other guess
        self.assertNotEqual(result.evidence["fine.amount"], 0)

    def test_missing_amount_and_reason_are_both_unset(self) -> None:
        window = self._window(fx.player_fined_event_missing_all_fields())
        result = classify_player_fined(window)
        self.assertFalse(result.evidence["fine.amount_present"])
        self.assertFalse(result.evidence["fine.offence_present"])

    def test_other_event_types_are_not_classified_as_fined(self) -> None:
        window = self._window(fx.job_delivered_event())
        self.assertIsNone(classify_player_fined(window))

    def test_unrelated_event_is_not_classified(self) -> None:
        window = self._window(fx.unrelated_event())
        self.assertIsNone(classify_player_fined(window))
        self.assertIsNone(classify_job_delivered(window))


class JobDeliveredClassificationTests(unittest.TestCase):
    def _window(self, raw_event: dict) -> EvidenceWindow:
        event_type = detect_event_type(raw_event)
        return EvidenceWindow(event_type=event_type, captured_at_utc="t0", raw_event=raw_event)

    def test_income_is_surfaced_when_present(self) -> None:
        window = self._window(fx.job_delivered_event(job_id="job-9", income=1500.0))
        result = classify_job_delivered(window)
        self.assertIsNotNone(result)
        self.assertEqual(result.evidence["revenue"], 1500.0)
        self.assertTrue(result.evidence["revenue_present"])

    def test_missing_income_is_not_defaulted(self) -> None:
        window = self._window(fx.job_delivered_event_missing_income(job_id="job-9"))
        result = classify_job_delivered(window)
        self.assertFalse(result.evidence["revenue_present"])
        self.assertEqual(result.evidence["revenue"], MISSING_MARKER)


class FuelChangeCandidateTests(unittest.TestCase):
    def _window(self, before: dict, after: dict) -> EvidenceWindow:
        return EvidenceWindow(
            event_type="<unknown>",
            captured_at_utc="t0",
            raw_event={},
            before_telemetry=before,
            after_telemetry=after,
        )

    def test_increase_is_a_candidate_not_a_confirmed_refuel(self) -> None:
        before, after = fx.fuel_increase_pair(before_fuel=40.0, after_fuel=200.0)
        result = detect_fuel_change_candidate(self._window(before, after), fuel_field="truck.fuel")
        self.assertIsNotNone(result)
        self.assertTrue(result.is_candidate)
        self.assertEqual(result.label, "fuel_change_candidate")
        self.assertEqual(result.evidence["direction"], "increase")
        self.assertEqual(result.evidence["change"], 160.0)

    def test_decrease_is_labelled_decrease(self) -> None:
        before, after = fx.fuel_decrease_pair(before_fuel=200.0, after_fuel=150.0)
        result = detect_fuel_change_candidate(self._window(before, after), fuel_field="truck.fuel")
        self.assertEqual(result.evidence["direction"], "decrease")
        self.assertEqual(result.evidence["change"], -50.0)

    def test_no_change_yields_no_candidate(self) -> None:
        before, after = fx.normal_driving_pair(fuel=100.0)
        result = detect_fuel_change_candidate(self._window(before, after), fuel_field="truck.fuel")
        self.assertIsNone(result)

    def test_missing_snapshot_yields_no_fabricated_candidate(self) -> None:
        window = EvidenceWindow(
            event_type="<unknown>", captured_at_utc="t0", raw_event={}, before_telemetry=None,
            after_telemetry={"truck.fuel": 200.0},
        )
        self.assertIsNone(detect_fuel_change_candidate(window, fuel_field="truck.fuel"))

    def test_unknown_field_yields_no_candidate(self) -> None:
        before, after = fx.fuel_increase_pair()
        result = detect_fuel_change_candidate(self._window(before, after), fuel_field="does.not.exist")
        self.assertIsNone(result)


class TimeSkipCandidateTests(unittest.TestCase):
    def _window(self, before: dict, after: dict) -> EvidenceWindow:
        return EvidenceWindow(
            event_type="<unknown>",
            captured_at_utc="t0",
            raw_event={},
            before_telemetry=before,
            after_telemetry=after,
        )

    def test_large_jump_is_a_candidate(self) -> None:
        before, after = fx.time_skip_pair()
        result = detect_time_skip_candidate(
            self._window(before, after), game_time_field="game.time", min_jump=3_600
        )
        self.assertIsNotNone(result)
        self.assertTrue(result.is_candidate)
        self.assertEqual(result.evidence["jump"], 8 * 3_600)

    def test_small_jump_is_not_a_candidate(self) -> None:
        before, after = fx.normal_driving_pair(before_time=1_000.0, after_time=1_010.0)
        result = detect_time_skip_candidate(
            self._window(before, after), game_time_field="game.time", min_jump=3_600
        )
        self.assertIsNone(result)


class WorldReloadCandidateTests(unittest.TestCase):
    def _window(self, before: dict, after: dict) -> EvidenceWindow:
        return EvidenceWindow(
            event_type="<unknown>",
            captured_at_utc="t0",
            raw_event={},
            before_telemetry=before,
            after_telemetry=after,
        )

    def test_time_going_backwards_is_a_candidate(self) -> None:
        before, after = fx.world_reload_pair(before_time=5_000.0, after_time=120.0)
        result = detect_world_reload_candidate(self._window(before, after), game_time_field="game.time")
        self.assertIsNotNone(result)
        self.assertTrue(result.is_candidate)
        self.assertEqual(result.evidence["before"], 5_000.0)
        self.assertEqual(result.evidence["after"], 120.0)

    def test_forward_time_is_not_a_candidate(self) -> None:
        before, after = fx.normal_driving_pair()
        result = detect_world_reload_candidate(self._window(before, after), game_time_field="game.time")
        self.assertIsNone(result)


class BuildEvidenceRecordTests(unittest.TestCase):
    def test_direct_event_with_no_telemetry_config(self) -> None:
        record = build_evidence_record(fx.player_fined_event(), captured_at_utc="t0")
        self.assertEqual(len(record.classifications), 1)
        self.assertEqual(record.classifications[0].label, "player_fined")

    def test_combines_direct_event_and_delta_candidates(self) -> None:
        before, after = fx.fuel_increase_pair()
        record = build_evidence_record(
            fx.job_delivered_event(),
            captured_at_utc="t0",
            before_telemetry=before,
            after_telemetry=after,
            fuel_field="truck.fuel",
            game_time_field="game.time",
            time_skip_min_jump=3_600,
        )
        labels = {c.label for c in record.classifications}
        self.assertIn("job_delivered", labels)
        self.assertIn("fuel_change_candidate", labels)
        self.assertNotIn("time_skip_candidate", labels)
        self.assertNotIn("world_reload_candidate", labels)

    def test_unrelated_event_with_no_telemetry_yields_no_classifications(self) -> None:
        record = build_evidence_record(fx.unrelated_event(), captured_at_utc="t0")
        self.assertEqual(record.classifications, ())


class ExportDeterminismTests(unittest.TestCase):
    def test_export_is_repeatable(self) -> None:
        before, after = fx.fuel_increase_pair()
        window = EvidenceWindow(
            event_type="player.fined",
            captured_at_utc="2026-01-01T00:00:00+00:00",
            raw_event=fx.player_fined_event(),
            before_telemetry=before,
            after_telemetry=after,
        )
        first = export_evidence(window)
        second = export_evidence(window)
        self.assertEqual(first, second)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_export_never_calls_the_clock(self) -> None:
        window = EvidenceWindow(
            event_type="player.fined", captured_at_utc="fixed-token", raw_event={}
        )
        exported = export_evidence(window)
        self.assertEqual(exported["captured_at_utc"], "fixed-token")


class EvidenceInspectorTests(unittest.TestCase):
    def _write_ndjson(self, path: Path, records: list[dict]) -> None:
        with path.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record))
                handle.write("\n")

    def test_matches_nearest_before_and_after_telemetry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            self._write_ndjson(
                session / "telemetry.ndjson",
                [
                    {"ts": "t0", "data": {"truck.fuel": 40.0, "game.time": 1_000.0}},
                    {"ts": "t2", "data": {"truck.fuel": 200.0, "game.time": 1_001.0}},
                ],
            )
            self._write_ndjson(
                session / "events.ndjson",
                [{"ts": "t1", "event": fx.job_delivered_event()}],
            )

            records = inspect_session(
                session, fuel_field="truck.fuel", game_time_field="game.time"
            )

            self.assertEqual(len(records), 1)
            window = records[0]["window"]
            self.assertEqual(window["before_telemetry"]["truck.fuel"], 40.0)
            self.assertEqual(window["after_telemetry"]["truck.fuel"], 200.0)
            labels = {c["label"] for c in records[0]["classifications"]}
            self.assertIn("job_delivered", labels)
            self.assertIn("fuel_change_candidate", labels)

    def test_write_evidence_is_byte_identical_across_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            self._write_ndjson(
                session / "telemetry.ndjson",
                [{"ts": "t0", "data": {"truck.fuel": 100.0, "game.time": 1_000.0}}],
            )
            self._write_ndjson(
                session / "events.ndjson",
                [{"ts": "t1", "event": fx.player_fined_event()}],
            )

            records = inspect_session(session)
            out_a = session / "evidence_a.ndjson"
            out_b = session / "evidence_b.ndjson"
            write_evidence(records, out_a)
            write_evidence(records, out_b)

            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())


if __name__ == "__main__":
    unittest.main()
