import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from companion import apply_expenses
from companion.expense_engine import ExpenseCategory, ExpenseTransaction
from companion.expense_rules import RuleSet
from companion.expense_store import ExpenseStore
from companion.test_scs_saves import game_plain, info_plain, scsc
from companion.ui_api import UiApi

HERE = Path(__file__).resolve().parent
PORT = 8765


def headers(token, origin=None, host=f"127.0.0.1:{PORT}"):
    h = {"Host": host, "X-ADE-Token": token}
    if origin:
        h["Origin"] = origin
    return h


class UiApiTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self.rules_path = root / "rules.json"
        shutil.copyfile(HERE / "rules.example.json", self.rules_path)
        self.ats = root / "ATS"
        slot = self.ats / "profiles" / "p" / "save" / "7"
        slot.mkdir(parents=True)
        (slot / "game.sii").write_bytes(scsc(game_plain(2868)))
        (slot / "info.sii").write_bytes(scsc(info_plain("ADE test 2", 2868)))
        self.save = slot / "game.sii"
        store = ExpenseStore(root / "expenses.json")
        store.add(ExpenseTransaction("food:1:-:r", ExpenseCategory.FOOD, 1859, 1, "Meal (rule r)"))
        self.session = SimpleNamespace(store=store, rules=RuleSet.from_file(self.rules_path))
        self.api = UiApi(rules_path=self.rules_path, ats_dir=self.ats, port=PORT, get_session=lambda: self.session)

    def tearDown(self):
        self._td.cleanup()

    def post(self, path, obj, hdrs=None):
        return self.api.dispatch("POST", path, hdrs or headers(self.api.token), json.dumps(obj).encode())

    def test_posts_need_token_host_and_origin(self):
        body = {"save": str(self.save), "dry_run": False}
        for bad in (headers("wrong"), headers(self.api.token, host="evil.example"),
                    headers(self.api.token, origin="https://evil.example")):
            status, out = self.post("/api/apply", body, bad)
            self.assertEqual(status, 403, out)
        self.assertEqual(apply_expenses.read_money(self.save), 2868)

    def test_config_and_saves_from_info_only(self):
        status, cfg = self.api.dispatch("GET", "/api/config", {}, b"")
        self.assertEqual((status, cfg["token"]), (200, self.api.token))
        status, out = self.api.dispatch("GET", "/api/saves", {}, b"")
        self.assertEqual(status, 200)
        self.assertEqual([(s["name"], s["menu_money"]) for s in out["saves"]], [("ADE test 2", 2868)])

    def test_rules_edit_validates_writes_and_hot_reloads(self):
        _, rules = self.api.dispatch("GET", "/api/rules", {}, b"")
        rules["rules"][0]["then"]["charge"]["amount"] = 120
        rules["cabs"]["by_truck_id"]["vehicle.volvo.vnl"] = "small_sleeper"
        status, out = self.post("/api/rules", {"rules": rules})
        self.assertEqual(status, 200, out)
        self.assertEqual(json.loads(self.rules_path.read_text())["rules"][0]["then"]["charge"]["amount"], 120)
        self.assertEqual(self.session.rules.cabs.by_truck_id["vehicle.volvo.vnl"], "small_sleeper")
        rules["rules"][0]["then"]["charge"]["category"] = "fuel"     # refused: ATS charges fuel itself
        before = self.rules_path.read_text()
        status, out = self.post("/api/rules", {"rules": rules})
        self.assertEqual(status, 400)
        self.assertIn("natively", out["error"])
        self.assertEqual(self.rules_path.read_text(), before)

    def test_pending_simulate_and_apply(self):
        status, p = self.api.dispatch("GET", "/api/pending", {}, b"")
        self.assertEqual((p["count"], p["total_dollars"]), (1, 19))
        status, out = self.post("/api/apply", {"save": str(self.save), "dry_run": True})
        self.assertEqual((status, out["status"], out["money_after"]), (200, "dry_run", 2849))
        with mock.patch.object(apply_expenses, "running_game_processes", return_value=[]):
            status, out = self.post("/api/apply", {"save": str(self.save), "dry_run": False})
        self.assertEqual((status, out["status"], out["money_after"]), (200, "charged", 2849))
        self.assertEqual(apply_expenses.read_money(self.save), 2849)

    def test_apply_refuses_paths_outside_the_save_list(self):
        status, out = self.post("/api/apply", {"save": str(self.rules_path), "dry_run": True})
        self.assertEqual(status, 400)
        self.assertIn("Unknown save", out["error"])

    def test_running_game_is_a_clean_error(self):
        with mock.patch.object(apply_expenses, "running_game_processes", return_value=["amtrucks.exe"]):
            status, out = self.post("/api/apply", {"save": str(self.save), "dry_run": False})
        self.assertEqual(status, 400)
        self.assertIn("Close the game", out["error"])


if __name__ == "__main__":
    unittest.main()
