import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion.desktop_ui import export_diagnostics


class ExportDiagnosticsTests(unittest.TestCase):
    def test_bundle_contains_logs_sessions_and_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "companion.log").write_text("app log")
            (root / "rules.json").write_text("{}")
            (root / "expenses.json").write_text("{}")
            probe_log = root / "SPFProbe.log"; probe_log.write_text("[bank] scan found")
            for name in ("spf-1", "spf-2", "spf-3"):
                d = root / "sessions" / name; d.mkdir(parents=True); (d / "raw.ndjson").write_text(name)
            state = {"connected": True, "data": {"bank.log": str(probe_log), "bank.status": "confirmed"}}
            out = export_diagnostics({"log": root / "companion.log", "rules": root / "rules.json",
                                      "store": root / "expenses.json", "sessions": root / "sessions"},
                                     state, root / "out")
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
                summary = json.loads(z.read("summary.json"))
        self.assertTrue({"summary.json", "companion.log", "rules.json", "expenses.json", "SPFProbe.log"} <= names)
        self.assertEqual(len({n.split("/")[1] for n in names if n.startswith("sessions/")}), 2)   # last two only
        self.assertEqual(summary["state"]["data"]["bank.status"], "confirmed")

    def test_settings_go_in_without_secrets_and_the_mods_list(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "settings.json").write_text(json.dumps({"phone_web_token": "abc", "inv_key": "i"}))
            (root / "needs.json").write_text("{}")
            out = export_diagnostics({"data": root}, {}, root / "out")
            with zipfile.ZipFile(out) as z:
                st = json.loads(z.read("settings.json"))
                names = set(z.namelist())
        self.assertEqual(st["phone_web_token"], "<hidden>")
        self.assertEqual(st["inv_key"], "i")
        self.assertTrue({"needs.json", "mods.json"} <= names)

    def test_look_log_and_ini_go_in(self):            # 2026-11-10 (Visual feel): Look's files sit in its folder, no logs/
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spf = root / "plugins" / "spfPlugins"
            (spf / "TruckerLifeCore").mkdir(parents=True)
            look = spf / "TruckerLifeLook"; look.mkdir()
            (look / "TruckerLifeLook.log").write_text("look log")
            (look / "look.ini").write_text("[look]")
            with mock.patch("companion.autostart.find_probe_dir", return_value=str(spf / "TruckerLifeCore")):
                out = export_diagnostics({"data": root}, {}, root / "out")
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
        self.assertTrue({"spf_logs/TruckerLifeLook_TruckerLifeLook.log", "spf_logs/TruckerLifeLook_look.ini"} <= names)


if __name__ == "__main__":
    unittest.main()
