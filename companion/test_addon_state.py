"""2026-11-05 (the maintainer: "active ones coloured differently from inactive ones, and one that waits for a restart"):
addons_ui.addon_state - the one state each addon row shows."""
import unittest

from companion.addons_ui import AddonsMixin

S = AddonsMixin.addon_state


class AddonStateTests(unittest.TestCase):
    def test_framework_modules(self):
        self.assertEqual(S({"module": True, "ready": True, "on": True, "status": ""}), "active")
        self.assertEqual(S({"module": True, "ready": True, "on": False, "status": ""}), "off")
        self.assertEqual(S({"module": True, "ready": True, "on": True, "status": "applied at the next start"}), "pending")
        self.assertEqual(S({"module": True, "ready": True, "on": False, "status": "applied at the next start"}), "pending")
        self.assertEqual(S({"module": True, "ready": False, "on": False, "status": ""}), "soon")

    def test_plugins_and_blocked(self):
        self.assertEqual(S({"kind": "free", "ready": True, "on": True, "status": "v1.2.0 in the game"}), "active")
        self.assertEqual(S({"kind": "free", "ready": True, "on": True, "status": "waiting for ATS to close"}), "pending")
        self.assertEqual(S({"kind": "free", "ready": True, "on": False, "status": ""}), "off")
        self.assertEqual(S({"kind": "free", "ready": False, "blocked": "Needs Physics"}), "blocked")

    def test_paid(self):
        self.assertEqual(S({"kind": "paid", "ready": False}), "soon")
        self.assertEqual(S({"kind": "paid", "ready": True}), "buy")
        self.assertEqual(S({"kind": "paid", "ready": True, "busy": True}), "pending")
        self.assertEqual(S({"kind": "paid", "ready": True, "licensed": True, "installed": False}), "pending")
        self.assertEqual(S({"kind": "paid", "ready": True, "licensed": True, "installed": True}, True), "active")
        self.assertEqual(S({"kind": "paid", "ready": True, "installed": True}, False), "pending")   # restart to load
        self.assertEqual(S({"kind": "paid", "ready": True, "installed": True}, None), "active")     # dev app: all in


if __name__ == "__main__":
    unittest.main()
