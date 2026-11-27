"""0.74.26 (docs/ADDONS.md): signed addon packages - installed only when every byte is ours, switched on / off, the Dev
addon's hand-over (addons.py, ed25519.py)."""
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import addons, ed25519

SECRET = bytes(range(32))
PUBLIC = ed25519.public_key(SECRET)


def package(path: Path, files: dict, manifest_extra=None, sign_with=SECRET, extra_entries=None, tamper=None):
    m = {"format": 1, "id": "dev", "name": "Dev (testing)", "version": "1.2.3", "kind": "app",
         "run": {"exe": "runtime/pythonw.exe", "args": ["-m", "companion.ade", "desktop"], "cwd": "app"},
         "files": {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}}
    m.update(manifest_extra or {})
    raw = json.dumps(m).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(addons.MANIFEST, raw)
        z.writestr(addons.SIGNATURE, ed25519.sign(sign_with, raw).hex())
        for rel, data in files.items():
            z.writestr(addons.PAYLOAD + rel, tamper.get(rel, data) if tamper else data)
        for name, data in (extra_entries or {}).items():
            z.writestr(name, data)
    return path


FILES = {"runtime/pythonw.exe": b"MZ", "app/companion/ade.py": b"VERSION = '1.2.3'"}


class AddonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, pkg):
        return addons.install(pkg, self.data, public=PUBLIC)

    def test_a_signed_package_installs_and_hands_over_when_on(self):
        m = self.install(package(self.root / "a.tladdon", FILES))
        self.assertEqual(m["id"], "dev")
        self.assertEqual((self.data / "addons" / "dev" / "runtime" / "pythonw.exe").read_bytes(), b"MZ")
        got = addons.installed(self.data, public=PUBLIC)
        self.assertEqual([(a["id"], a["on"]) for a in got], [("dev", False)])
        self.assertIsNone(addons.handover(self.data, public=PUBLIC))           # off: Base runs
        addons.set_enabled(self.data, "dev", True)
        argv, cwd = addons.handover(self.data, public=PUBLIC)
        self.assertTrue(argv[0].endswith("pythonw.exe"))
        self.assertEqual(argv[1:], ["-m", "companion.ade", "desktop"])
        self.assertEqual(cwd.name, "app")

    def test_another_key_is_refused(self):
        with self.assertRaises(addons.AddonError):
            self.install(package(self.root / "a.tladdon", FILES, sign_with=bytes(32)))
        self.assertFalse((self.data / "addons" / "dev").exists())

    def test_a_changed_file_is_refused_and_nothing_stays(self):
        with self.assertRaises(addons.AddonError):
            self.install(package(self.root / "a.tladdon", FILES, tamper={"app/companion/ade.py": b"evil"}))
        self.assertFalse((self.data / "addons" / "dev").exists())
        self.assertFalse(list((self.data / "addons").glob(".dev.*")))

    def test_files_outside_the_manifest_are_refused(self):
        with self.assertRaises(addons.AddonError):
            self.install(package(self.root / "a.tladdon", FILES, extra_entries={"payload/app/extra.py": b"x"}))
        with self.assertRaises(addons.AddonError):
            self.install(package(self.root / "b.tladdon", {"../evil.py": b"x"}))

    def test_a_changed_manifest_after_install_is_not_listed(self):
        self.install(package(self.root / "a.tladdon", FILES))
        mf = self.data / "addons" / "dev" / addons.MANIFEST
        mf.write_bytes(mf.read_bytes().replace(b"pythonw.exe", b"evil00w.exe"))
        self.assertEqual(addons.installed(self.data, public=PUBLIC), [])
        addons.set_enabled(self.data, "dev", True)
        self.assertIsNone(addons.handover(self.data, public=PUBLIC))

    def test_a_program_outside_its_folder_is_never_started(self):
        self.install(package(self.root / "a.tladdon", FILES, {"run": {"exe": "../../cmd.exe", "cwd": "app"}}))
        addons.set_enabled(self.data, "dev", True)
        self.assertIsNone(addons.handover(self.data, public=PUBLIC))

    def test_a_new_version_replaces_the_old(self):
        self.install(package(self.root / "a.tladdon", FILES))
        self.install(package(self.root / "b.tladdon", {**FILES, "runtime/pythonw.exe": b"MZ2"}, {"version": "1.2.4"}))
        self.assertEqual((self.data / "addons" / "dev" / "runtime" / "pythonw.exe").read_bytes(), b"MZ2")
        self.assertEqual(addons.installed(self.data, public=PUBLIC)[0]["version"], "1.2.4")

    def test_ed25519_is_rfc_8032(self):
        sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(ed25519.public_key(sk).hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        self.assertEqual(ed25519.sign(sk, b"").hex()[:32], "e5564300c360ac729086e2cc806e828a")


class HandoverTests(unittest.TestCase):
    def test_base_hands_over_with_where_it_is(self):
        from unittest import mock

        from companion import base_main
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            with mock.patch.object(addons, "handover", return_value=(["x.exe", "-m", "companion.ade"], data)), \
                    mock.patch("subprocess.Popen") as pop:
                self.assertTrue(base_main.handover(data))
            env = pop.call_args.kwargs["env"]
            self.assertEqual(env["TL_BASE_DATA"], str(data))
            self.assertIn("TL_BASE_EXE", env)
            with mock.patch.object(addons, "handover", return_value=None):
                self.assertFalse(base_main.handover(data))

    def test_the_dev_app_from_the_addon_switches_back_and_starts_with_ats_through_base(self):
        import os
        from unittest import mock

        from companion import addons_ui, autostart
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "TruckerLifeBase.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(addons_ui.cards(), [])                         # a normal app: no card
            with mock.patch.dict(os.environ, {"TL_BASE_EXE": str(exe), "TL_BASE_DATA": tmp}):
                self.assertEqual([f.id for _o, f in addons_ui.cards()], ["dev_addon"])
                self.assertEqual(autostart.probe_target(), exe)
                core = Path(tmp) / "core"
                core.mkdir()
                (core / "autostart.txt").write_text("C:/ade-git/run.bat")
                self.assertTrue(autostart.refresh_autostart(core))
                self.assertEqual((core / "autostart.txt").read_text(), str(exe))
                self.assertFalse(autostart.refresh_autostart(core))

    def test_base_reaches_the_addon_parts_it_needs_and_nothing_of_dev(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "deploy"))
        import base_build
        short = {m.split(".")[-1] for m in base_build.modules()}
        self.assertTrue({"addons", "addons_ui", "ed25519", "addon_keys"} <= short)


if __name__ == "__main__":
    unittest.main()
