import json
import tempfile
import unittest
from pathlib import Path

from companion.expense_rules import RuleSet
from companion.expense_store import ExpenseStore
from companion.spf_session import SpfSession, new_session_dir, replay_file

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "spf_probe_schema2_fake_host.ndjson"


def example_rules(cab: str | None = "daycab") -> RuleSet:
    data = json.loads((HERE / "rules.example.json").read_text(encoding="utf-8"))
    if cab:
        data["cabs"]["by_truck_id"] = {"peterbilt.579": cab}
    return RuleSet.from_mapping(data)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def replay(self, rules, record=True):
        store = ExpenseStore(self.root / "expenses.json")
        session_dir = new_session_dir(self.root / "sessions") if record else None
        session = SpfSession(rules=rules, store=store, session_dir=session_dir)
        return replay_file(FIXTURE, session), store, session_dir

    def test_probe_capture_drives_rules_end_to_end(self):
        summary, store, session_dir = self.replay(example_rules("daycab"))
        counts = summary["counts"]
        self.assertEqual(counts["derived_sleep"], 1)
        self.assertEqual(counts["derived_time_skip"], 2)   # sleep + post-ferry skip
        self.assertEqual(counts["derived_refuel"], 1)
        self.assertEqual(summary["events"]["player.fined"], 1)
        ids = sorted(store.transactions())
        self.assertEqual(ids, [
            "commodities:1000:-:supply-washer_fluid:refuel:then:0",   # 0.26: washer fluid every couple of days
            "food:1000:-:refuel-meal:refuel:then:0",   # meals only at the gas station, never at delivery
            "motel:1540:-:sleep-daycab-motel:sleep:then:0",     # daycab slept
        ])
        self.assertEqual(store.transactions()["motel:1540:-:sleep-daycab-motel:sleep:then:0"]["amount_cents"], 8900)
        for name in ("raw.ndjson", "events.ndjson", "triggers.ndjson", "rules.ndjson",
                     "session.json", "summary.json", "evidence_ledger.json"):
            self.assertTrue((session_dir / name).exists(), name)
        # The existing evidence path saw the fine with its amount now.
        evidence = json.loads((session_dir / "evidence_ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["category"], "fines")

    def test_sleeper_cab_gets_no_motel(self):
        _, store, _ = self.replay(example_rules("big_sleeper"), record=False)
        self.assertFalse(any(k.startswith("motel:") for k in store.transactions()))

    def test_replaying_twice_does_not_double_book(self):
        self.replay(example_rules(), record=False)
        summary, store, _ = self.replay(example_rules(), record=False)
        self.assertEqual(summary["counts"].get("intents_added", 0), 0)
        self.assertEqual(len(store.transactions()), 3)

    def test_recorded_session_replays_identically(self):
        _, _, session_dir = self.replay(example_rules())
        store2 = ExpenseStore(self.root / "second.json")
        replay_file(session_dir / "raw.ndjson", SpfSession(rules=example_rules(), store=store2))
        self.assertEqual(sorted(store2.transactions()), sorted(ExpenseStore(self.root / "expenses.json").transactions()))

    def test_observe_only_without_rules(self):
        summary, store, _ = self.replay(None, record=False)
        self.assertEqual(store.transactions(), {})
        self.assertEqual(summary["counts"]["derived_sleep"], 1)

    def test_bad_lines_do_not_stop_the_session(self):
        session = SpfSession(rules=example_rules(), store=ExpenseStore(self.root / "e.json"))
        session.handle_line(b"{broken")
        session.handle_line(b"")
        session.handle_payload(["not", "an", "object"])
        session.handle_line(FIXTURE.read_bytes().splitlines()[0])
        summary = session.close()
        self.assertEqual(summary["counts"]["messages"], 2)
        self.assertTrue(any(k.startswith("bad_json") for k in summary["warnings"]))

    def test_schema1_probe_still_works(self):
        # Exact dev-branch probe payload shape: events without attributes.
        base = {"game_time": 100, "truck": {"id": "peterbilt.579", "brand": "Peterbilt", "name": "579"},
                "fuel": {"amount": 50.0, "capacity": 568.0}, "odometer": 1.0,
                "position": {"x": 1.0, "y": 2.0, "z": 3.0}, "cabin": "UNKNOWN",
                "chassis": "UNKNOWN", "source": "spf_framework"}
        store = ExpenseStore(self.root / "s1.json")
        session = SpfSession(rules=example_rules(), store=store)
        session.handle_payload(dict(base, event="heartbeat"))
        session.handle_payload(dict(base, event="job.delivered"))
        session.handle_payload(dict(base, game_time=700, event="heartbeat"))
        summary = session.close()
        # delivery.time unknown -> condition false -> ELSE branch (snack): fail closed on the condition
        self.assertEqual(list(store.transactions()), [])   # a delivery alone never costs living expenses
        # no rest.stop in schema 1 -> a clock jump is never called "sleep"
        self.assertEqual(summary["counts"].get("derived_sleep", 0), 0)
        self.assertEqual(summary["counts"]["derived_time_skip"], 1)


if __name__ == "__main__":
    unittest.main()


class RealAts160Tests(unittest.TestCase):
    """Excerpt of two real ATS 1.60 sessions (2026-09-30): a save load
    (world_ready with zeroed telemetry), a 4 h sleep with the rest timer reset,
    one refuel stop, and a job delivery with SPF attributes."""

    FIXTURE = HERE / "fixtures" / "ats160_real_sessions_excerpt.ndjson"

    def test_real_sessions(self):
        with tempfile.TemporaryDirectory() as td:
            store = ExpenseStore(Path(td) / "e.json")
            summary = replay_file(self.FIXTURE, SpfSession(rules=example_rules("big_sleeper"), store=store))
        c = summary["counts"]
        self.assertEqual(c.get("derived_sleep", 0), 1)    # the real sleep only, not the save load
        self.assertEqual(c.get("derived_refuel", 0), 1)   # one stop, not one per heartbeat
        self.assertEqual(summary["events"]["job.delivered"], 1)
        self.assertEqual(sorted(store.transactions()), [
            "commodities:7975:-:refuel-commodities:refuel:else:0",
            "commodities:7975:-:supply-washer_fluid:refuel:then:0",
            "food:7975:-:refuel-meal:refuel:then:0",   # the meal comes with the real refuel stop
        ])
