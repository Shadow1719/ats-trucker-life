import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from companion import ade
from companion.expense_engine import ExpenseCategory, ExpenseTransaction
from companion.expense_store import ExpenseStore

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "spf_probe_schema2_fake_host.ndjson"


def run(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = ade.main(list(argv))
    text = buf.getvalue()
    start = text.find("{")
    return code, (json.loads(text[start:]) if start >= 0 else None), text


def save_bytes(money):
    return ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n  company_check_hash: 1\r\n }\r\n"
            f" bank : bank.1 {{\r\n  money_account: {money}\r\n }}\r\n"
            " player : player.1 {\r\n  current_job: null\r\n }\r\n}\r\n").encode()


class CliTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.data = self.root / "data"

    def tearDown(self):
        self._td.cleanup()

    def test_validate_example_rules(self):
        code, out, _ = run("validate-rules", str(HERE / "rules.example.json"))
        self.assertEqual(code, 0)
        self.assertIn("sleep-daycab-motel", out["rules"])

    def test_invalid_rules_exit_2(self):
        bad = self.root / "bad.json"
        bad.write_text('{"schema": 1, "rules": [{"id": "x", "on": "nope"}]}', encoding="utf-8")
        code, out, _ = run("validate-rules", str(bad))
        self.assertEqual(code, 2)
        self.assertFalse(out["ok"])

    def test_pending_apply_flow(self):
        save = self.root / "game.sii"
        save.write_bytes(save_bytes(1000))
        store = ExpenseStore(self.data / "expenses.json")
        store.add(ExpenseTransaction("motel:1:-:r", ExpenseCategory.MOTEL, 8900, 1, "Motel"))

        code, out, _ = run("--data-dir", str(self.data), "pending")
        self.assertEqual((code, out["pending_count"], out["pending_total_dollars_rounded"]), (0, 1, 89))

        code, out, _ = run("--data-dir", str(self.data), "apply", "--save", str(save), "--dry-run")
        self.assertEqual((code, out["status"], out["money_after"]), (0, "dry_run", 911))

        code, out, _ = run("--data-dir", str(self.data), "apply", "--save", str(save), "--assume-game-closed")
        self.assertEqual((code, out["status"], out["money_after"]), (0, "charged", 911))

        code, out, _ = run("read-money", str(save))
        self.assertEqual(out["money"], 911)

    def test_apply_missing_save_is_clean_error(self):
        code, out, _ = run("--data-dir", str(self.data), "apply", "--save", str(self.root / "nope" / "game.sii"))
        self.assertEqual(code, 2)
        self.assertIn("Save not found", out["error"])

    def test_diagnose_writes_report(self):
        save = self.root / "game.sii"
        save.write_bytes(save_bytes(77))
        report = self.root / "report.json"
        code, _, _ = run("diagnose", str(save), "--out", str(report))
        self.assertEqual(code, 0)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["game_sii"]["verdict"], "ok")

    def test_replay_uses_temporary_store_by_default(self):
        code, out, _ = run("--data-dir", str(self.data), "replay", str(FIXTURE))
        self.assertEqual(code, 0)
        self.assertEqual(out["store"], "(temporary)")
        self.assertEqual(out["counts"]["derived_sleep"], 1)
        self.assertFalse((self.data / "expenses.json").exists())

    def test_self_check_from_source_tree(self):
        code, out, _ = run("--data-dir", str(self.data), "self-check")
        self.assertEqual(code, 0)
        self.assertTrue(out["checks"]["dashboard_ui"])
        self.assertTrue(out["checks"]["example_rules_valid"])
        self.assertFalse(out["rules_exists"])

    def test_cleanup_moves_only_test_slots(self):
        from companion.test_scs_saves import game_plain, info_plain, scsc
        sv = self.root / "ATS" / "profiles" / "p" / "save"
        for slot, name in (("7", "ADE test 2"), ("8", "ADE control TXT"), ("9", "ADE test ENC"), ("12", "Drum spre Dallas")):
            d = sv / slot
            d.mkdir(parents=True)
            (d / "game.sii").write_bytes(scsc(game_plain(1)))
            (d / "info.sii").write_bytes(scsc(info_plain(name, 1)))
        code, out, _ = run("--data-dir", str(self.data), "cleanup-test-slots",
                           "--ats-dir", str(self.root / "ATS"), "--assume-game-closed")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(m["name"] for m in out["moved"]), ["ADE control TXT", "ADE test ENC"])
        self.assertEqual(sorted(p.name for p in sv.iterdir()), ["12", "7"])

    def test_list_saves_covers_steam_profiles(self):
        ats = self.root / "ATS"
        a = ats / "profiles" / "p1" / "save" / "1" / "game.sii"
        b = ats / "steam_profiles" / "p2" / "save" / "autosave" / "game.sii"
        for p, raw in ((a, save_bytes(5)), (b, b"ScsC\x00binary")):
            p.parent.mkdir(parents=True)
            p.write_bytes(raw)
        code, out, _ = run("list-saves", "--ats-dir", str(ats))
        self.assertEqual(code, 0)
        rows = {Path(r["path"]).parts[-5]: r for r in out["saves"]}
        self.assertEqual(rows["profiles"]["money"], 5)
        self.assertEqual(rows["steam_profiles"]["format"], "encrypted_scsc")
        self.assertTrue(rows["steam_profiles"]["cloud"])


if __name__ == "__main__":
    unittest.main()
