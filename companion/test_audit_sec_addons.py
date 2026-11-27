"""Security audit 2026-11 (SEC-03, SEC-07, SEC-08, SEC-10): an addon folder serves only what its signed manifest lists,
checked at each start (the Dev addon's hand-over too); no downgrade unless asked; the higher version wins."""
import hashlib
import importlib
import importlib.machinery
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import addons, ed25519, feature_addons as fa

SK = bytes(range(32))
PUB = ed25519.public_key(SK)


def signed_folder(root: Path, addon_id: str, files: dict, version="1.0", kind="module", extra=None) -> Path:
    folder = addons.addons_dir(root) / addon_id
    for rel, data in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(data)
    m = {"format": 1, "id": addon_id, "name": addon_id, "version": version, "kind": kind,
         "files": {rel: hashlib.sha256(d).hexdigest() for rel, d in files.items()}, **(extra or {})}
    raw = json.dumps(m).encode()
    (folder / addons.MANIFEST).write_bytes(raw)
    (folder / addons.SIGNATURE).write_text(ed25519.sign(SK, raw).hex(), "ascii")
    return folder


class FinderBase(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data = Path(t.name) / "data"
        self.bundled = Path(t.name) / "app"
        self.finder = fa.AddonFinder()
        sys.meta_path.append(self.finder)
        self.addCleanup(sys.meta_path.remove, self.finder)
        self.names = []
        self.addCleanup(lambda: [sys.modules.pop(f"companion.{n}", None) for n in self.names])

    def load(self, root=None, extra=()):
        for c in fa.checked(root or self.data, extra, public=PUB).values():
            self.finder.add(c["folder"], c["files"])

    def imp(self, short):
        self.names.append(short)
        importlib.invalidate_caches()
        return importlib.import_module(f"companion.{short}")


class Sec03FinderTests(FinderBase):
    def test_an_unlisted_py_next_to_a_signed_folder_is_refused(self):
        folder = signed_folder(self.data, "weather", {"companion/zzsec_listed.py": b"V = 1\n"})
        (folder / "companion" / "zzsec_unlisted.py").write_text("V = 'planted'\n")
        self.assertEqual(fa.checked(self.data, public=PUB), {})                    # the whole folder refused
        self.load()
        with self.assertRaises(ImportError):
            self.imp("zzsec_unlisted")

    def test_only_listed_modules_are_served(self):
        signed_folder(self.data, "weather", {"companion/zzsec_listed2.py": b"V = 1\n", "companion/data.json": b"{}"})
        self.load()
        self.assertEqual(self.imp("zzsec_listed2").V, 1)
        self.assertEqual(set(self.finder.modules), {"zzsec_listed2"})

    def test_an_unlisted_extension_never_shadows_the_listed_py(self):
        folder = signed_folder(self.data, "weather", {"companion/zzsec_ext.py": b"V = 'listed'\n"})
        self.load()                                                                 # checked, then the plant
        (folder / "companion" / ("zzsec_ext" + importlib.machinery.EXTENSION_SUFFIXES[0])).write_bytes(b"not a module")
        self.assertEqual(self.imp("zzsec_ext").V, "listed")


class Sec08Tests(FinderBase):
    def test_a_file_changed_after_the_check_is_not_run(self):
        folder = signed_folder(self.data, "weather", {"companion/zzsec_toctou.py": b"V = 1\n"})
        self.load()
        (folder / "companion" / "zzsec_toctou.py").write_text("V = 'changed'\n")
        with self.assertRaises(ImportError):
            self.imp("zzsec_toctou")

    def test_the_hash_list_comes_from_the_checked_manifest(self):
        folder = signed_folder(self.data, "weather", {"companion/zzsec_m.py": b"V = 1\n"})
        got = addons.installed(self.data, public=PUB)
        self.assertEqual(got[0]["files"], {"companion/zzsec_m.py": hashlib.sha256(b"V = 1\n").hexdigest()})
        self.assertTrue(folder.is_dir())

    def test_pinned_zips_are_opened_from_the_checked_bytes(self):
        import io
        from unittest import mock
        from companion import free_addons, spf_components
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("a", b"x")
        raw = raw.getvalue()
        with tempfile.TemporaryDirectory() as td:
            pins = {k: dict(v, sha256=hashlib.sha256(raw).hexdigest()) for k, v in spf_components.COMPONENTS.items()}
            with mock.patch.dict(spf_components.COMPONENTS, pins):
                c = spf_components.Components(Path(td), Path(td), lambda: False, fetch=lambda u: raw)
                z = c._zip("spf")
                self.assertIsInstance(z.fp, io.BytesIO)
            fpins = {k: dict(v, sha256=hashlib.sha256(raw).hexdigest()) for k, v in free_addons.PLUGINS.items()}
            with mock.patch.dict(free_addons.PLUGINS, fpins):
                z = free_addons.FreePlugins(Path(td), Path(td), lambda: False, fetch=lambda u: raw)._zip("tire_wear")
                self.assertIsInstance(z.fp, io.BytesIO)


class Sec10VersionTests(FinderBase):
    def test_the_higher_version_wins_between_bundled_and_user(self):
        signed_folder(self.bundled, "weather", {"companion/zzsec_v.py": b"V = 'bundled 2.0'\n"}, version="2.0")
        signed_folder(self.data, "weather", {"companion/zzsec_v.py": b"V = 'user 1.0'\n"}, version="1.0")
        got = fa.checked(self.data, (addons.addons_dir(self.bundled).parent,), public=PUB)
        self.assertEqual(got["weather"]["version"], "2.0")
        signed_folder(self.data, "weather", {"companion/zzsec_v.py": b"V = 'user 3.0'\n"}, version="3.0")
        got = fa.checked(self.data, (addons.addons_dir(self.bundled).parent,), public=PUB)
        self.assertEqual(got["weather"]["version"], "3.0")

    def test_an_older_package_is_refused_unless_asked(self):
        from companion.test_addons import FILES, package
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            addons.install(package(td / "new.tladdon", FILES, {"version": "1.0"}, sign_with=SK), self.data, public=PUB)
            with self.assertRaises(addons.AddonError):
                addons.install(package(td / "old.tladdon", FILES, {"version": "0.1"}, sign_with=SK), self.data, public=PUB)
            self.assertEqual(addons.installed(self.data, public=PUB)[0]["version"], "1.0")
            addons.install(package(td / "old2.tladdon", FILES, {"version": "0.1"}, sign_with=SK), self.data, public=PUB,
                           allow_older=True)
            self.assertEqual(addons.installed(self.data, public=PUB)[0]["version"], "0.1")


class Sec07HandoverTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data = Path(t.name)
        self.folder = signed_folder(self.data, "dev", {"runtime/run.exe": b"MZ good", "app/x.py": b"x"}, kind="app",
                                    extra={"run": {"exe": "runtime/run.exe", "cwd": "app"}})
        addons.set_enabled(self.data, "dev", True)

    def test_hands_over_while_it_checks_out(self):
        self.assertIsNotNone(addons.handover(self.data, public=PUB))

    def test_a_replaced_exe_is_never_started(self):
        (self.folder / "runtime" / "run.exe").write_bytes(b"MZ attacker")
        self.assertIsNone(addons.handover(self.data, public=PUB))

    def test_an_unlisted_program_in_the_folder_is_refused(self):
        (self.folder / "runtime" / "evil.dll").write_bytes(b"MZ")
        self.assertIsNone(addons.handover(self.data, public=PUB))

    def test_a_signed_mutable_folder_may_update_itself_but_never_the_program(self):
        folder = signed_folder(self.data, "dev", {"runtime/run.exe": b"MZ good", "app/x.py": b"x"}, kind="app",
                               extra={"run": {"exe": "runtime/run.exe", "cwd": "app"}, "mutable": ["app/"]})
        (folder / "app" / "x.py").write_bytes(b"x updated by the dev app itself")
        (folder / "app" / "new.py").write_bytes(b"new")
        self.assertIsNotNone(addons.handover(self.data, public=PUB))
        (folder / "runtime" / "run.exe").write_bytes(b"MZ attacker")
        self.assertIsNone(addons.handover(self.data, public=PUB))
        signed_folder(self.data, "dev", {"runtime/run.exe": b"MZ good"}, kind="app",
                      extra={"run": {"exe": "runtime/run.exe"}, "mutable": ["runtime/"]})
        self.assertIsNone(addons.handover(self.data, public=PUB))              # the program itself is never mutable
        self.assertEqual(addons.mutable_of({"kind": "module", "mutable": ["companion/"]}), ())


if __name__ == "__main__":
    unittest.main()
