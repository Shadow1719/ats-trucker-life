"""2026-11-04 (early_access.py, the Worker's /v1/patreon/*): Patreon members get the new addons early - an "early" token
our licence key signed for this PC; an addon with "early_until" loads before that date only with it."""
import json
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from companion import early_access as ea, feature_addons as fa, licences
from companion.test_licences import ADDON_PUB, MH, PUB, SEED, b64u, package
from companion import ed25519


def etoken(mh=MH, iat=None, exp=None, seed=SEED, kind="early", tier=None):
    now = int(time.time())
    c = {"v": 1, "kind": kind, "pid": "pid-7", "mh": mh, "iat": now if iat is None else iat,
         "exp": now + 14 * 86400 if exp is None else exp}
    if tier:
        c["tier"] = tier
    body = b64u(json.dumps(c).encode())
    return body + "." + b64u(ed25519.sign(seed, body.encode()))


class EarlyAccessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for obj, name, value in ((licences, "PUBLIC", PUB), (licences, "machine_hash", lambda: MH)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.calls, self.opened = [], []

    def worker(self, answers):
        def send(path, body):
            self.calls.append((path, body))
            a = answers[path]
            return a.pop(0) if isinstance(a, list) else a
        return send

    def connect(self, polls):
        send = self.worker({"/v1/patreon/begin": {"ok": True, "state": "s" * 32,
                                                  "url": "https://www.patreon.com/oauth2/authorize?x=1"},
                            "/v1/patreon/poll": polls})
        return ea.connect(self.data, open_url=self.opened.append, send=send, wait=lambda s: None)

    def test_connect_opens_patreon_and_keeps_the_token(self):
        r = self.connect([{"ok": False, "error": "pending"}, {"ok": True, "token": etoken(), "early": {"skies": "2099-01-01"}}])
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.opened, ["https://www.patreon.com/oauth2/authorize?x=1"])
        self.assertIsNotNone(ea.valid(self.data))
        self.assertEqual(ea.status(self.data)["early"], {"skies": "2099-01-01"})

    def test_not_a_member_or_a_foreign_token_keeps_nothing(self):
        self.assertEqual(self.connect([{"ok": False, "error": "not_member"}])["error"], "not_member")
        self.assertEqual(ea.load(self.data), {})
        self.assertEqual(self.connect([{"ok": True, "token": etoken(seed=bytes(32))}])["error"], "bad_token")
        self.assertEqual(self.connect([{"ok": True, "token": etoken(mh="another-pc-hash-000")}])["error"], "bad_token")
        self.assertEqual(ea.load(self.data), {})

    def test_only_a_patreon_link_is_opened(self):
        send = self.worker({"/v1/patreon/begin": {"ok": True, "state": "s", "url": "https://evil.example/"}})
        self.assertFalse(ea.connect(self.data, open_url=self.opened.append, send=send, wait=lambda s: None)["ok"])
        self.assertEqual(self.opened, [])

    def test_an_early_addon_waits_for_its_date_without_the_token(self):
        today = date(2026, 11, 4)
        self.assertTrue(ea.locked(self.data, "2026-12-01", today))
        self.assertFalse(ea.locked(self.data, "2026-11-04", today))            # its day: everybody's
        self.assertFalse(ea.locked(self.data, None, today))
        self.assertTrue(ea.locked(self.data, "soon", today))                   # unreadable: never early by mistake
        ea._save(self.data, {"token": etoken()})
        self.assertFalse(ea.locked(self.data, "2026-12-01", today))
        ea._save(self.data, {"token": etoken(exp=int(time.time()) - 5)})
        self.assertTrue(ea.locked(self.data, "2026-12-01", today))

    def test_the_loader_skips_an_early_addon_without_the_token(self):
        pkg = package(self.data / "e.tladdon")
        import zipfile
        from companion import addons
        with zipfile.ZipFile(pkg) as z:
            man = json.loads(z.read(addons.MANIFEST))
        man.update(licence=False, early_until="2099-01-01")
        raw = json.dumps(man).encode()
        out = self.data / "early.tladdon"
        with zipfile.ZipFile(pkg) as src, zipfile.ZipFile(out, "w") as z:
            for n in src.namelist():
                if n not in (addons.MANIFEST, addons.SIGNATURE):
                    z.writestr(n, src.read(n))
            z.writestr(addons.MANIFEST, raw)
            from companion.test_licences import ADDON_SEED
            z.writestr(addons.SIGNATURE, ed25519.sign(ADDON_SEED, raw).hex())
        addons.install(out, self.data, public=ADDON_PUB)
        notes = []
        self.assertNotIn("test_addon", fa.checked(self.data, public=ADDON_PUB, log=notes.append))
        self.assertTrue(any("early access for Patreon members" in n for n in notes))
        ea._save(self.data, {"token": etoken()})
        self.assertIn("test_addon", fa.checked(self.data, public=ADDON_PUB))

    def test_renewed_weekly_and_ended_when_the_membership_ends(self):
        now = time.time()
        ea._save(self.data, {"token": etoken(iat=int(now) - 2 * 86400), "tried": 0})
        self.assertFalse(ea.tick(self.data, send=self.worker({}), now=now))                 # 2 days old: not yet
        ea._save(self.data, {"token": etoken(iat=int(now) - 8 * 86400), "tried": 0})
        self.assertTrue(ea.tick(self.data, send=self.worker({"/v1/patreon/refresh": {"ok": False, "error": "offline"}}), now=now))
        self.assertIsNotNone(ea.valid(self.data))                                            # offline: it keeps working
        self.assertFalse(ea.tick(self.data, send=self.worker({}), now=now + 60))             # tried a minute ago
        ea.renew(self.data, send=self.worker({"/v1/patreon/refresh": {"ok": False, "error": "not_member"}}))
        self.assertIsNone(ea.valid(self.data))
        self.assertEqual(ea.load(self.data), {})


class FollowerTierTests(EarlyAccessTests):
    def test_a_free_follower_connects_as_follower(self):
        now = int(time.time())
        body = b64u(json.dumps({"v": 1, "kind": "early", "tier": "follower", "pid": "pid-7", "mh": MH, "iat": now,
                                "exp": now + 14 * 86400}).encode())
        tok = body + "." + b64u(ed25519.sign(SEED, body.encode()))
        r = self.connect([{"ok": True, "tier": "follower", "token": tok}])
        self.assertEqual(r, {"ok": True, "tier": "follower"})
        self.assertEqual(ea.status(self.data)["tier"], "follower")
        ea._save(self.data, {"token": etoken()})                                    # an older token: no tier
        self.assertEqual(ea.status(self.data)["tier"], "member")


class SupportersNameTests(EarlyAccessTests):
    def test_a_member_shows_their_patreon_name_on_off(self):
        """2026-11-04 (the maintainer): the name is the Patreon one, only a switch - nothing typed is ever sent."""
        self.assertEqual(ea.show_name(self.data, True)["error"], "token")           # not connected: nothing sent
        self.assertEqual(self.calls, [])
        tok = etoken()
        ea._save(self.data, {"token": tok})
        r = ea.show_name(self.data, True, send=self.worker({"/v1/patreon/name": {"ok": True, "name": "Bob T"}}))
        self.assertTrue(r["ok"])
        self.assertEqual(ea.status(self.data)["name"], "Bob T")
        self.assertEqual(self.calls[-1][1], {"token": tok, "show": True})
        ea.show_name(self.data, False, send=self.worker({"/v1/patreon/name": {"ok": True, "name": ""}}))
        self.assertEqual(ea.status(self.data)["name"], "")


class PaidTierTests(EarlyAccessTests):
    """2026-11-05 (the maintainer: "a clear difference - the one who pays must get something concrete"): follower = nothing
    early; $3 member = early + LAB; $5 plus = LAB + 25% off; dev = all."""
    def test_what_each_tier_gets(self):
        today = date(2026, 11, 5)
        want = {"follower": (False, False, True), "member": (True, False, False), "plus": (True, True, False),
                "dev": (True, True, False)}
        for t, (lab, disc, locked) in want.items():
            ea._save(self.data, {"token": etoken(tier=t)})
            self.assertEqual(ea.tier(self.data), t)
            self.assertEqual(ea.lab(self.data), lab, t)
            self.assertEqual(ea.discount(self.data), disc, t)
            self.assertEqual(ea.locked(self.data, "2026-12-01", today), locked, t)     # an early addon
            st = ea.status(self.data)
            self.assertEqual((st["lab"], st["discount"]), (lab, disc), t)
        ea._save(self.data, {})
        self.assertEqual((ea.tier(self.data), ea.lab(self.data), ea.discount(self.data)), (None, False, False))

    def test_the_lab_is_gated_in_a_base_build_only(self):
        from companion import release_scope as rs
        with mock.patch.object(rs, "_base", lambda: True), mock.patch.object(rs, "LAB_OK", False):
            self.assertFalse(rs.lab_shown({"scope_lab": True}))
        with mock.patch.object(rs, "_base", lambda: True), mock.patch.object(rs, "LAB_OK", True):
            self.assertTrue(rs.lab_shown({"scope_lab": True}))
            self.assertFalse(rs.lab_shown({"scope_lab": False}))
        with mock.patch.object(rs, "_base", lambda: False), mock.patch.object(rs, "LAB_OK", False):
            self.assertTrue(rs.lab_shown({"scope_lab": True}))                          # the dev edition


if __name__ == "__main__":
    unittest.main()
