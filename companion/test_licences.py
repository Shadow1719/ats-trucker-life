"""2026-11-03 (licences.py, services/licence-worker): a paid addon runs only with a token our licence key signed for it
and this PC; the key activates, the package installs, a refresh that says "revoked" ends it, moving to another PC frees
the slot."""
import base64
import hashlib
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import addons, ed25519, feature_addons as fa, licences

SEED = bytes(range(1, 33))
PUB = ed25519.public_key(SEED)
ADDON_SEED = bytes(range(32))
ADDON_PUB = ed25519.public_key(ADDON_SEED)
MH = "machine-hash-for-tests-0001"
REAL_HASH = licences.machine_hash.__wrapped__          # before setUp swaps it


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def token(addon="test_addon", mh=MH, kind="licence", exp=None, iat=None, seed=SEED) -> str:
    now = int(time.time())
    body = b64u(json.dumps({"v": 1, "kind": kind, "addon": addon, "mh": mh, "act": "act1", "lk": "lk1",
                            "iat": now if iat is None else iat, "exp": now + 86400 * 30 if exp is None else exp}).encode())
    return body + "." + b64u(ed25519.sign(seed, body.encode()))


def package(path: Path, addon="test_addon", licence=True) -> Path:
    code = b"LOADED = True\n"
    man = json.dumps({"format": 1, "id": addon, "name": "Licence test addon", "version": "1.0", "kind": "module",
                      "licence": licence, "files": {"companion/zz_paid_mod.py": hashlib.sha256(code).hexdigest()}}).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(addons.MANIFEST, man)
        z.writestr(addons.SIGNATURE, ed25519.sign(ADDON_SEED, man).hex())
        z.writestr("payload/companion/zz_paid_mod.py", code)
    return path


class LicenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for target, value in (("PUBLIC", PUB),):
            p = mock.patch.object(licences, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(licences, "machine_hash", lambda: MH)
        p.start()
        self.addCleanup(p.stop)
        self.calls = []

    def worker(self, answers):
        def send(path, body):
            self.calls.append((path, body))
            return answers[path] if not callable(answers[path]) else answers[path](body)
        return send

    def fetch_into(self, addon="test_addon"):
        def fetch(t, name, out):
            self.assertEqual(name, licences.PACKAGE)
            return package(out, addon)
        return fetch

    def install(self, pkg, data, log=lambda m: None):
        return addons.install(pkg, data, log=log, public=ADDON_PUB)

    def activate(self):
        send = self.worker({"/v1/activate": {"ok": True, "activation_id": "act1", "token": token(),
                                             "download_token": token(kind="download")}})
        return licences.activate(self.data, "test_addon", " TLTEST-KEY ", send=send, fetch=self.fetch_into(),
                                 install=self.install, public=PUB)

    def test_a_token_counts_only_from_our_key_for_this_addon_and_this_pc(self):
        self.assertIsNotNone(licences.claims(token(), "test_addon", MH))
        self.assertIsNone(licences.claims(token(seed=bytes(32)), "test_addon", MH))      # someone else's key
        self.assertIsNone(licences.claims(token(), "needs", MH))                          # another addon
        self.assertIsNone(licences.claims(token(), "test_addon", "another-pc-hash-000"))  # another PC
        self.assertIsNone(licences.claims(token(exp=int(time.time()) - 1), "test_addon", MH))
        self.assertIsNone(licences.claims(token(kind="download"), "test_addon", MH))
        body, sig = token().split(".")
        forged = b64u(json.dumps({"v": 1, "kind": "licence", "addon": "cb", "mh": MH, "exp": 2 ** 40}).encode())
        self.assertIsNone(licences.claims(forged + "." + sig, "cb", MH))
        self.assertIsNone(licences.claims("garbage", "test_addon", MH))

    def test_the_key_activates_downloads_and_installs(self):
        r = self.activate()
        self.assertTrue(r["ok"] and r["installed"], r)
        self.assertEqual(self.calls[0][1], {"key": "TLTEST-KEY", "addon_id": "test_addon", "machine_hash": MH})
        self.assertIsNotNone(licences.valid(self.data, "test_addon"))
        self.assertTrue((addons.addons_dir(self.data) / "test_addon" / "companion" / "zz_paid_mod.py").is_file())
        self.assertFalse(list((addons.addons_dir(self.data) / ".downloads").glob("*")))   # the package is not kept

    def test_an_error_says_what_to_do_and_keeps_nothing(self):
        send = self.worker({"/v1/activate": {"ok": False, "error": "activation_limit"}})
        r = licences.activate(self.data, "test_addon", "K", send=send, fetch=self.fetch_into(), install=self.install)
        self.assertFalse(r["ok"])
        self.assertIn("3 PCs", r["message"])
        self.assertEqual(licences.load(self.data), {})

    def test_an_answer_not_signed_by_us_is_refused(self):
        send = self.worker({"/v1/activate": {"ok": True, "activation_id": "a", "token": token(seed=bytes(32)),
                                             "download_token": "x"}})
        r = licences.activate(self.data, "test_addon", "K", send=send, fetch=self.fetch_into(), install=self.install,
                              public=PUB)
        self.assertEqual(r["error"], "bad_token")
        self.assertEqual(licences.load(self.data), {})

    def test_a_paid_folder_loads_only_with_its_licence(self):
        self.activate()
        self.assertIn("test_addon", fa.checked(self.data, public=ADDON_PUB))
        notes = []
        self.assertNotIn("test_addon", fa.checked(self.data, public=ADDON_PUB, log=notes.append, licensed=lambda i: False))
        self.assertIn("no licence", notes[0])
        d = licences.load(self.data)
        d["test_addon"]["token"] = token(mh="another-pc-hash-000")                      # copied from another PC
        licences._save(self.data, d)
        self.assertNotIn("test_addon", fa.checked(self.data, public=ADDON_PUB))

    def test_a_refresh_renews_and_a_revocation_ends_it(self):
        self.activate()
        old = licences.load(self.data)["test_addon"]["token"]
        new = token(iat=int(time.time()) + 5)
        licences.refresh(self.data, "test_addon", send=self.worker({"/v1/refresh": {"ok": True, "token": new}}), public=PUB)
        self.assertNotEqual(licences.load(self.data)["test_addon"]["token"], old)
        licences.refresh(self.data, "test_addon", send=self.worker({"/v1/refresh": {"ok": False, "error": "offline"}}))
        self.assertIsNotNone(licences.valid(self.data, "test_addon"))                    # offline: it keeps working
        licences.refresh(self.data, "test_addon", send=self.worker({"/v1/refresh": {"ok": False, "error": "revoked"}}))
        self.assertIsNone(licences.valid(self.data, "test_addon"))

    def test_the_tick_refreshes_day_old_tokens_and_waits_after_a_try(self):
        self.activate()
        sent = self.worker({"/v1/refresh": {"ok": False, "error": "offline"}})
        now = time.time()
        self.assertEqual(licences.tick(self.data, send=sent, now=now), [])               # just activated
        d = licences.load(self.data)
        d["test_addon"].update(token=token(iat=int(now) - 2 * 86400), tried=now - 7 * 3600)
        licences._save(self.data, d)
        self.assertEqual(licences.tick(self.data, send=sent, now=now), ["test_addon"])
        self.assertEqual(licences.tick(self.data, send=sent, now=now + 60), [])          # tried a minute ago

    def test_moving_to_another_pc_frees_the_slot_even_after_a_failed_try(self):
        self.activate()
        licences.deactivate(self.data, "test_addon", send=self.worker({"/v1/deactivate": {"ok": False, "error": "offline"}}))
        self.assertIsNone(licences.valid(self.data, "test_addon"))                       # off here at once
        d = licences.load(self.data)
        d["test_addon"]["tried"] = 0
        licences._save(self.data, d)
        licences.tick(self.data, send=self.worker({"/v1/deactivate": {"ok": True}}))
        self.assertEqual(licences.load(self.data), {})
        self.assertEqual(self.calls[-1][0], "/v1/deactivate")

    def test_the_machine_hash_is_a_salted_hash_not_the_guid(self):
        h = REAL_HASH()
        self.assertRegex(h, r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(h, REAL_HASH())                        # the same each start


class AddonsTabLicenceTests(unittest.TestCase):
    def tab(self, dev: bool):
        from companion.addons_ui import AddonsMixin
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        class Tab(AddonsMixin):
            data_dir = Path(tmp.name)
            def free_list(self):
                from companion import free_addons
                return [{"id": f[0], "name": f[1], "by": f[2], "description": f[3], "on": False, "status": ""}
                        for f in free_addons.FREE]
            def _log(self, m): pass
            def _addons_feed(self): pass
            def _run(self, work, done):                       # at once, on this thread
                try:
                    res, exc = work(), None
                except Exception as e:  # noqa: BLE001
                    res, exc = None, e
                done(res, exc)
        p = mock.patch("companion.edition.dev", lambda: dev)
        p.start()
        self.addCleanup(p.stop)
        return Tab()

    def test_the_sandbox_test_row_is_only_in_the_dev_app(self):
        self.assertIn("test_addon", [r["id"] for r in self.tab(True).catalog_list()])
        self.assertNotIn("test_addon", [r["id"] for r in self.tab(False).catalog_list()])
        paid = [r for r in self.tab(False).catalog_list() if r["kind"] == "paid"]
        # 0.78.4: the 4 paid addons on sale (Polar production)
        self.assertEqual(sorted(r["id"] for r in paid if r["ready"]), ["cb", "law", "mechanical", "needs"])

    def test_buy_falls_back_to_the_catalog_link_only_when_the_worker_cannot_sell_it(self):
        """2026-11-05: Buy asks the Worker for a checkout (licences.buy); an addon it cannot sell yet opens the
        catalog's link; an addon not for sale opens nothing."""
        t = self.tab(True)
        with mock.patch("webbrowser.open") as op,                 mock.patch.object(licences, "post", lambda path, body: {"ok": False, "error": "not_set_up"}):
            t.addon_cmd({"what": "buy", "id": "test_addon"})
            t.addon_cmd({"what": "buy", "id": "needs"})
            t.addon_cmd({"what": "buy", "id": "weather"})                               # not a paid addon: nothing
        # 0.76.1: only the dev app's licence test row still has a (sandbox) link; the paid addons have none
        self.assertEqual(len(op.call_args_list), 1)
        self.assertTrue(all(c[0][0].startswith("https://sandbox-api.polar.sh/") for c in op.call_args_list))


if __name__ == "__main__":
    unittest.main()
