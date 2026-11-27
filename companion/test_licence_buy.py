"""2026-11-05 (the maintainer: "can the app validate the licence by itself after you paid?"): licences.buy - the Worker's
checkout opened, the payment waited for, the key activated as if typed."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import licences

MH = "machine-hash-0001"


class BuyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        p = mock.patch.object(licences, "machine_hash", lambda: MH)
        p.start()
        self.addCleanup(p.stop)
        self.calls, self.opened, self.activated = [], [], []

    def send(self, answers):
        def send(path, body):
            self.calls.append((path, body))
            a = answers[path]
            return a.pop(0) if isinstance(a, list) else a
        return send

    def activate(self, data, addon, key, send=None, log=None):
        self.activated.append((addon, key))
        return {"ok": True, "installed": True, "message": "installed"}

    def buy(self, answers, token=None, poll_for=60.0):
        return licences.buy(self.data, "needs", token, open_url=self.opened.append, send=self.send(answers),
                            wait=lambda s: None, poll_for=poll_for, activate_fn=self.activate)

    def test_paid_then_the_key_is_activated_by_itself(self):
        r = self.buy({"/v1/buy/begin": {"ok": True, "state": "s" * 32, "url": "https://polar.sh/co/1"},
                      "/v1/buy/poll": [{"ok": False, "error": "pending"}, {"ok": False, "error": "paying"},
                                       {"ok": False, "error": "paid_no_key"}, {"ok": True, "addon": "needs", "key": "K-1"}]})
        self.assertTrue(r["ok"]); self.assertTrue(r["bought"]); self.assertTrue(r["installed"])
        self.assertEqual(self.opened, ["https://polar.sh/co/1"])
        self.assertEqual(self.activated, [("needs", "K-1")])
        self.assertEqual(self.calls[0], ("/v1/buy/begin", {"addon": "needs", "machine_hash": MH}))
        self.assertEqual(self.calls[1], ("/v1/buy/poll", {"state": "s" * 32, "machine_hash": MH}))

    def test_the_early_token_goes_along_for_the_discount(self):
        self.buy({"/v1/buy/begin": {"ok": True, "state": "s" * 32, "url": "https://polar.sh/co/1", "discount": True},
                  "/v1/buy/poll": {"ok": True, "key": "K"}}, token="tok")
        self.assertEqual(self.calls[0][1]["token"], "tok")

    def test_not_set_up_expired_and_timeout(self):
        r = self.buy({"/v1/buy/begin": {"ok": False, "error": "not_set_up"}})
        self.assertEqual(r["error"], "not_set_up"); self.assertEqual(self.opened, [])
        r = self.buy({"/v1/buy/begin": {"ok": True, "state": "s" * 32, "url": "http://not-https"}})
        self.assertFalse(r["ok"]); self.assertEqual(self.opened, [])                  # never a non-https page
        r = self.buy({"/v1/buy/begin": {"ok": True, "state": "s" * 32, "url": "https://polar.sh/co/2"},
                      "/v1/buy/poll": {"ok": False, "error": "expired"}})
        self.assertEqual(r["error"], "expired")
        r = self.buy({"/v1/buy/begin": {"ok": True, "state": "s" * 32, "url": "https://polar.sh/co/3"},
                      "/v1/buy/poll": {"ok": False, "error": "pending"}}, poll_for=10.0)
        self.assertEqual(r["error"], "buy_timeout")
        self.assertIn("e-mail", r["message"])
        self.assertEqual(self.activated, [])


if __name__ == "__main__":
    unittest.main()
