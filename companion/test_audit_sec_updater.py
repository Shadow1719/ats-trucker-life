"""Security audit 2026-11 (SEC-01, SEC-02, SEC-05, SEC-12, OSS-09): an update installs only what the signed
release.json names with its SHA-256. Signed with a throwaway key (Updater(public=...))."""
import hashlib
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import compiled_update as cu, core_fetch, ed25519, updater

SK = bytes(range(32))
PUB = ed25519.public_key(SK)
CORE = b"MZ the signed core"
EVIL = b"MZ attacker dll"


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, v in files.items():
            z.writestr(n, v)
    return buf.getvalue()


GOOD_PACK = _zip({"driver_voices/elevenlabs/need_1.wav": b"w", "sleep_spots.json": b"{}"})
EVIL_PACK = _zip({"addons/weather/companion/zz_pack_planted.py": b"print('x')",
                  "components/MotionCab.parked/MotionCab.dll": b"MZ", "addons/state.json": b"{}",
                  "settings.json": b"{}", "driver_voices/x/run.exe": b"MZ", "github_token.txt": b"t"})
COMPILED = _zip({"TruckerLifeBase.exe": b"exe", "tl_version.txt": b"0.74.30"})


def release(version="0.74.30", core=True, packs=True, extra=(), sign=True):
    man = {"format": 1, "version": version,
           "compiled": {"zip": "compiled.zip", "sha256": hashlib.sha256(COMPILED).hexdigest(), "assets": "same"}}
    if core:
        man["core"] = {"dll": f"TruckerLifeCore-{version}.dll", "sha256": hashlib.sha256(CORE).hexdigest()}
    if packs:
        man["packs"] = [{"name": "voice-v2.datapack.zip", "sha256": hashlib.sha256(GOOD_PACK).hexdigest()}]
    raw = json.dumps(man).encode()
    files = {"RJ": raw, "RS": ed25519.sign(SK if sign else bytes(32), raw).hex().encode(), "CZ": COMPILED,
             "CORE": CORE, "PACK": GOOD_PACK, "EVILDLL": EVIL, "EVILPACK": EVIL_PACK}
    assets = [{"name": "release.json", "url": "RJ"}, {"name": "release.sig", "url": "RS"},
              {"name": "compiled.zip", "url": "CZ"}, {"name": f"TruckerLifeCore-{version}.dll", "url": "CORE"},
              {"name": "voice-v2.datapack.zip", "url": "PACK"}, *extra]
    return {"tag_name": f"v{version}", "zipball_url": "ZIP", "body": "", "assets": assets}, files


EXTRA = ({"name": "TruckerLifeCore.dll", "url": "EVILDLL"}, {"name": "SPFProbe.dll", "url": "EVILDLL"},
         {"name": "evil.datapack.zip", "url": "EVILPACK"})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.app = self.tmp / "inst" / "src" / "app"
        (self.app / "companion").mkdir(parents=True)
        (self.app / "companion" / "ade.py").write_text('VERSION = "0.74.26"\n')
        self.probe = self.tmp / "plugins" / "spfPlugins" / "TruckerLifeCore"
        self.probe.mkdir(parents=True)
        (self.probe / "TruckerLifeCore.dll").write_bytes(b"old")
        self.backup = self.tmp / "plugin-backup"
        self.backup.mkdir()
        bp = mock.patch("companion.plugin_housekeeping.backup_dir", lambda: self.backup)
        bp.start()
        self.addCleanup(bp.stop)
        self.rel, self.files = release(extra=EXTRA)

    def fetch(self, url, token, accept):
        if "api.github.com" in url:
            if "per_page" in url:
                return json.dumps([self.rel]).encode()
            return json.dumps(self.rel).encode()
        if url == "ZIP":
            return _zip({"x/companion/ade.py": 'VERSION = "0.74.30"\n'})
        return self.files[url]

    def up(self, edition="base", **kw):
        return updater.Updater(self.app, self.data, "0.74.26", "o/r", fetch=self.fetch, game_running=lambda: False,
                               probe_dir=lambda: self.probe, edition=edition, public=PUB, **kw)

    def compiled(self, on=True):
        p = mock.patch.object(cu, "is_compiled", lambda: on)
        p.start()
        self.addCleanup(p.stop)


class Sec01CoreTests(Base):
    def test_compiled_build_ignores_an_unsigned_core_asset(self):
        self.compiled()
        rel = self.up().latest()
        self.assertIsNone(rel["probe"])                                   # the asset named like the core: ignored
        self.assertEqual(rel["core"]["url"], "CORE")
        self.assertEqual(rel["core"]["sha256"], hashlib.sha256(CORE).hexdigest())

    def test_install_probe_refuses_an_unsigned_core_outside_dev(self):
        self.compiled()
        res = self.up()._install_probe({"probe": "EVILDLL"}, None, "s")
        self.assertIn("not installed", res)
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")
        res = self.up(edition="dev")._install_probe({"probe": "EVILDLL"}, None, "s")   # dev compiled from GitHub too
        self.assertIn("not installed", res)
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")

    def test_a_replaced_core_asset_is_refused(self):
        self.files["CORE"] = EVIL                                         # the attacker swapped the named asset
        rel = self.up(edition="dev").describe(self.rel)
        with self.assertRaises(RuntimeError):
            self.up(edition="dev")._install_probe(rel, None, "s")
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")

    def test_the_signed_core_goes_in_on_the_dev_source_path(self):
        rel = self.up(edition="dev").describe(self.rel)
        self.assertIsNone(rel["probe"])                                   # signed release: its "core", no asset guess
        self.assertEqual(self.up(edition="dev")._install_probe(rel, None, "s"), str(self.probe / "TruckerLifeCore.dll"))
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), CORE)

    def test_base_compiled_update_keeps_the_signed_core_in_the_data_folder(self):
        self.compiled()
        rel = self.up().latest()
        got = self.up()._install_core(rel, None, "s")
        self.assertEqual(Path(got), core_fetch.installed(self.data))
        self.assertEqual(Path(got).read_bytes(), CORE)
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")   # core_swap puts it in later
        self.files["CORE"] = EVIL
        (self.data / "core" / "core.json").unlink()
        with self.assertRaises(ValueError):
            self.up()._install_core(rel, None, "s")

    def test_dev_unsigned_channel_still_installs_its_core(self):
        rel = {"tag_name": "v0.74.30", "zipball_url": "ZIP", "assets": [{"name": "TruckerLifeCore.dll", "url": "EVILDLL"}]}
        got = self.up(edition="dev").describe(rel)
        self.assertEqual(got["probe"], "EVILDLL")                         # dev's private repo: unsigned, as before
        self.assertIsNone(self.up(edition="base").describe(rel)["probe"])


class Sec02PackTests(Base):
    def test_only_packs_named_in_the_signed_manifest(self):
        rel = self.up().describe(self.rel)
        self.assertEqual([p["name"] for p in rel["packs"]], ["voice-v2.datapack.zip"])
        self.assertTrue(rel["packs"][0]["sha256"])

    def test_an_unlisted_pack_is_refused(self):
        up = self.up()
        self.assertEqual(up.install_packs([{"name": "evil.datapack.zip", "url": "EVILPACK"}], None), [])
        self.assertFalse((self.data / "addons").exists())
        self.assertTrue(up.refused)

    def test_a_pack_that_does_not_match_its_hash_is_refused(self):
        up = self.up()
        bad = [{"name": "voice-v2.datapack.zip", "url": "EVILPACK", "sha256": hashlib.sha256(GOOD_PACK).hexdigest()}]
        self.assertEqual(up.install_packs(bad, None), [])
        self.assertFalse(any(self.data.rglob("*.py")))

    def test_a_pack_never_writes_addons_components_state_or_code(self):
        up = self.up(edition="dev")                                      # even unsigned-ok channels
        got = up.install_packs([{"name": "evil.datapack.zip", "url": "EVILPACK"},
                                {"name": "voice-v2.datapack.zip", "url": "PACK"}], None)
        self.assertEqual(sorted(got), ["evil.datapack.zip", "voice-v2.datapack.zip"])
        for bad in ("addons", "components", "settings.json", "github_token.txt"):
            self.assertFalse((self.data / bad).exists(), bad)
        self.assertFalse((self.data / "driver_voices" / "x" / "run.exe").exists())
        self.assertTrue((self.data / "driver_voices" / "elevenlabs" / "need_1.wav").is_file())   # readers' places
        self.assertTrue((self.data / "sleep_spots.json").is_file())

    def test_pack_path_rule(self):
        ok = ("driver_voices/a/b.wav", "tacho_voices/n/x.wav", "sky_hd/asset/skybox/x.dds", "road_surface.json")
        bad = ("addons/state.json", "components/x", "core/TruckerLifeCore.dll", "settings.json", "../x.wav",
               "driver_voices/../addons/x", "/abs.wav", "driver_voices\\x.wav", "c:/x.wav", "sky_hd/x.pyd",
               "driver_voices/x.py", "datapacks.json", "driver_voices")
        self.assertTrue(all(updater.pack_path_ok(n) for n in ok))
        self.assertFalse(any(updater.pack_path_ok(n) for n in bad))

    def test_compiled_install_installs_only_signed_packs(self):
        self.compiled()
        up = self.up()
        rel = up.latest()
        dist = self.tmp / "app.dist"
        (dist / "companion" / "assets").mkdir(parents=True)
        (dist / "companion" / "assets" / cu.ASSETS_MARK).write_text("same")
        with mock.patch.object(updater.sys, "frozen", True, create=True), \
                mock.patch.object(updater.sys, "executable", str(dist / "TruckerLifeBase.exe")):
            res = up.install(rel)
        self.assertEqual(res["packs"], ["voice-v2.datapack.zip"])
        self.assertFalse((self.data / "addons").exists())
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")


class Sec02BuilderTests(unittest.TestCase):
    def builder(self):
        import importlib.util
        root = Path(updater.__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("bbr", root / "tools" / "deploy" / "build_base_release.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_the_release_builder_signs_the_packs_and_refuses_bad_ones(self):
        b = self.builder()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            good, bad = td / "voice-v2.datapack.zip", td / "evil.datapack.zip"
            good.write_bytes(GOOD_PACK)
            bad.write_bytes(EVIL_PACK)
            b.check_pack(good)
            with self.assertRaises(SystemExit):
                b.check_pack(bad)
            out = td / "out"
            out.mkdir()
            self.assertEqual(b.pack_entries([good], out),
                             [{"name": good.name, "sha256": hashlib.sha256(GOOD_PACK).hexdigest()}])
            self.assertTrue((out / good.name).is_file())


class Sec05SourceTests(Base):
    def test_a_base_source_copy_does_not_update_itself(self):
        up = self.up(edition="base")
        rel = up.describe(self.rel)
        with self.assertRaises(RuntimeError) as e:
            up.install(rel)
        self.assertIn("git pull", str(e.exception))
        self.assertEqual((self.app / "companion" / "ade.py").read_text(), 'VERSION = "0.74.26"\n')

    def test_the_dev_source_copy_still_updates(self):
        rel = self.up(edition="dev").describe(self.rel)
        self.up(edition="dev").install(rel)
        self.assertIn("0.74.30", (self.app / "companion" / "ade.py").read_text())

    def test_base_ignores_the_nas_channel(self):
        self.assertIsNone(self.up(edition="base", local_dir=self.tmp).local_dir)


class Sec12VersionsTests(Base):
    def test_a_compiled_build_can_install_a_listed_signed_version(self):
        self.compiled()
        unsigned = {"tag_name": "v0.74.29", "assets": [{"name": "TruckerLifeCore.dll", "url": "EVILDLL"}]}
        self.rel_list = [self.rel, unsigned]
        rows = self.up().versions()
        self.assertEqual([r["version"] for r in rows], ["0.74.30"])        # the unsigned one is not offered
        dist = self.tmp / "app.dist"
        (dist / "companion" / "assets").mkdir(parents=True)
        (dist / "companion" / "assets" / cu.ASSETS_MARK).write_text("same")
        with mock.patch.object(updater.sys, "frozen", True, create=True), \
                mock.patch.object(updater.sys, "executable", str(dist / "TruckerLifeBase.exe")):
            res = self.up().install(rows[0])                              # was: "This is the EXE build..."
        self.assertTrue(Path(res["swap"]).is_file())

    def test_a_tampered_listed_version_is_refused_at_install(self):
        self.compiled()
        rows = self.up().versions()
        self.files["RS"] = ed25519.sign(bytes(32), self.files["RJ"]).hex().encode()
        from companion.release_manifest import ReleaseError
        with mock.patch.object(updater.sys, "frozen", True, create=True), self.assertRaises(ReleaseError):
            self.up().install(rows[0])

    def fetch(self, url, token, accept):
        if "per_page" in url:
            return json.dumps(getattr(self, "rel_list", [self.rel])).encode()
        return super().fetch(url, token, accept)


class Oss09Tests(unittest.TestCase):
    def test_no_lan_path_or_private_repo_in_the_public_code(self):
        root = Path(updater.__file__).resolve().parent
        for f in ("updater.py", "app_settings.py", "tiers.py"):
            text = (root / f).read_text(encoding="utf-8")
            self.assertNotIn("192.168.", text, f)
            self.assertNotIn("ats-trucker-life-source", text, f)

    def test_defaults_are_empty_outside_dev(self):
        from companion import app_settings
        with mock.patch("companion.edition.dev", lambda: False):
            self.assertEqual(app_settings.dev_private("update_nas"), "")
            self.assertEqual(app_settings.dev_private("scenes_audio_src"), "")

    def test_dev_reads_devtools_private_json(self):
        from companion import app_settings
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / app_settings.PRIVATE).write_text(json.dumps({"update_nas": "N", "update_repo": 3}))
            with mock.patch("companion.edition.dev", lambda: True), mock.patch("companion.edition.DEVTOOLS", Path(td)):
                self.assertEqual(app_settings.dev_private("update_nas"), "N")
                self.assertEqual(app_settings.dev_private("update_repo"), "")          # not a string
                self.assertEqual(app_settings.dev_private("scenes_audio_src"), "")

    def test_no_repo_set_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            u = updater.Updater(Path(td), Path(td), "0.1", repo="", fetch=lambda *a: b"{}", edition="dev")
            with self.assertRaises(RuntimeError):
                u.latest()

    def test_base_try_needs_a_folder(self):
        from companion import tiers
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError):
                tiers.base_try_prepare(Path(""), Path(td), Path(td) / "dst")


if __name__ == "__main__":
    unittest.main()
