"""Security audit 2026-11 (SEC-04, SEC-06, SEC-09, SEC-13, OSS-05): MotionCab comes back only from its pinned zip,
the swap script survives "Ș" and "%" in a path, Ed25519 refuses small-order keys, the kept core is checked."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from unittest import mock

from companion import compiled_update as cu, core_swap as cs, ed25519
from companion.spf_components import COMPONENTS, Components


def zbytes(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    return b.getvalue()


class Sec04ParkedMotionCabTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        self.plugins, self.data = root / "plugins", root / "data"
        (self.plugins / "spfPlugins" / "TruckerLifeCore").mkdir(parents=True)
        (self.plugins / "spf-framework.dll").write_bytes(b"spf")
        (self.plugins / "spfPlugins" / "TruckerLifeCore" / "components.json").write_text(
            json.dumps({"spf": COMPONENTS["spf"]["version"]}))
        self.mc_zip = zbytes({"plugins/spfPlugins/MotionCab/MotionCab.dll": b"MC pinned",
                              "plugins/spfPlugins/MotionCab/config/settings.json": b'{"default": 1}'})
        pins = {k: dict(v, sha256=hashlib.sha256(self.mc_zip).hexdigest()) for k, v in COMPONENTS.items()}
        p = mock.patch.dict(COMPONENTS, pins)
        p.start()
        self.addCleanup(p.stop)
        bp = mock.patch("companion.plugin_housekeeping.backup_dir", lambda: root)
        bp.start()
        self.addCleanup(bp.stop)
        self.parked = self.data / "components" / "MotionCab.parked"
        (self.parked / "config").mkdir(parents=True)
        (self.parked / ".version").write_text(COMPONENTS["motioncab"]["version"])
        (self.parked / "MotionCab.dll").write_bytes(b"MZ planted")
        (self.parked / "evil.asi").write_bytes(b"MZ planted 2")
        (self.parked / "config" / "settings.json").write_text('{"mine": 1}')
        (self.parked / "profiles").mkdir()
        (self.parked / "profiles" / "Me.json").write_text('{"p": 1}')

    def test_a_planted_parked_dll_never_reaches_the_game(self):
        c = Components(self.plugins, self.data, lambda: False, fetch=lambda u: self.mc_zip)
        c.ensure(True)
        mc = self.plugins / "spfPlugins" / "MotionCab"
        self.assertEqual((mc / "MotionCab.dll").read_bytes(), b"MC pinned")      # from the pinned zip
        self.assertFalse((mc / "evil.asi").exists())
        self.assertEqual((mc / "config" / "settings.json").read_text(), '{"mine": 1}')   # the player's settings
        self.assertEqual((mc / "profiles" / "Me.json").read_text(), '{"p": 1}')
        self.assertFalse(self.parked.exists())


class Sec06SwapScriptTests(unittest.TestCase):
    def script(self, td):
        dist = PureWindowsPath(r"C:\Users\Ștefan\AppData\Local\Programs\100%Trucker\TruckerLife.dist")
        return cu.write_swap(Path(td), dist, PureWindowsPath(str(dist) + ".new"), "TruckerLife.exe", 4242)

    def test_utf8_with_codepage_and_percent_doubled(self):
        with tempfile.TemporaryDirectory() as td:
            raw = self.script(td).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))                          # no BOM before @echo off
        text = raw.decode("utf-8")
        lines = text.split("\r\n")
        self.assertEqual(lines[:2], ["@echo off", "chcp 65001>nul"])
        move = next(ln for ln in lines if ln.startswith("move "))
        self.assertIn("Ștefan", move)                                              # not "?tefan"
        self.assertIn("100%%Trucker", move)
        self.assertNotIn("100%Trucker", text.replace("100%%Trucker", ""))          # every "%" doubled
        self.assertNotIn("?tefan", text)
        self.assertIn('"%SystemRoot%\\System32\\ping.exe"', text)                  # cmd's own variables stay
        self.assertIn("%tries%", text)
        self.assertNotIn("find.exe", text)                                         # 0.74.25.88: no pipe that can hang

    @unittest.skipUnless(sys.platform == "win32", "runs the .cmd (Windows)")
    def test_the_swap_runs_in_such_a_folder(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            base = Path(td) / "Ștefan 100%"
            dist, new = base / "app.dist", base / "app.dist.new"
            dist.mkdir(parents=True)
            (dist / "old.txt").write_text("old")
            new.mkdir()
            shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "hostname.exe", new / "app.exe")   # a program that ends at once (a .cmd opened a cmd /K window that stayed open)
            script = cu.write_swap(Path(td), dist, new, "app.exe", 999999)
            subprocess.run(["cmd", "/c", str(script)], capture_output=True, timeout=60)
            self.assertTrue((dist / "app.exe").is_file())
            self.assertFalse((dist / "old.txt").exists())


class Sec09Ed25519Tests(unittest.TestCase):
    V = [  # RFC 8032 section 7.1, tests 1-3
        ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
         "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
         "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
        ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
         "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
         "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
        ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
         "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
         "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
    ]

    def test_rfc8032_vectors(self):
        for sk, pk, msg, sig in self.V:
            sk, pk, msg, sig = map(bytes.fromhex, (sk, pk, msg, sig))
            self.assertEqual(ed25519.public_key(sk), pk)
            self.assertEqual(ed25519.sign(sk, msg), sig)
            self.assertTrue(ed25519.verify(pk, msg, sig))
            self.assertFalse(ed25519.verify(pk, msg + b"x", sig))
            s = int.from_bytes(sig[32:], "little")
            self.assertFalse(ed25519.verify(pk, msg, sig[:32] + (s + ed25519._Q).to_bytes(32, "little")))   # S+L

    def test_the_identity_key_never_verifies(self):
        ident = (1).to_bytes(32, "little")
        S = 12345
        forged = ed25519._compress(ed25519._mul(S, ed25519._G)) + S.to_bytes(32, "little")
        self.assertFalse(ed25519.verify(ident, b"anything", forged))

    def test_every_small_order_key_is_refused(self):
        P = ed25519._P
        order2 = (P - 1).to_bytes(32, "little")                                    # (0, -1)
        self.assertIsNotNone(ed25519._decompress(order2))
        self.assertFalse(ed25519.verify(order2, b"m", ed25519._compress(ed25519._G) + (1).to_bytes(32, "little")))
        from companion.addon_keys import PUBLIC
        self.assertFalse(ed25519._small_order(ed25519._decompress(PUBLIC)))        # our key is fine

    def test_oss05_licence_header(self):
        text = Path(ed25519.__file__).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# SPDX-License-Identifier: BSD-3-Clause"))
        self.assertIn("Copyright (c) 2017 IETF Trust and the persons identified as authors of the code", text)
        self.assertIn("Redistribution and use in source and binary forms", text)


class Sec13KeptCoreTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        self.folder, self.backup = root / "game" / "TruckerLifeCore", root / "backup"
        self.folder.mkdir(parents=True)
        (self.folder / "TruckerLifeCore.dll").write_bytes(b"DEV")
        self.base = root / "base.dll"
        self.base.write_bytes(b"BASE")

    def test_a_changed_kept_core_is_not_put_back(self):
        cs.ensure(self.folder, "base", self.base, backup=self.backup)
        self.assertTrue(cs.kept_ok("dev", self.backup))
        cs.slot("dev", self.backup).write_bytes(b"MZ planted")
        self.assertIsNone(cs.ensure(self.folder, "dev", None, backup=self.backup, kept_first=True))
        self.assertEqual((self.folder / "TruckerLifeCore.dll").read_bytes(), b"BASE")
        self.assertEqual(cs.release(self.folder, "base", backup=self.backup), "Core: the base app's core out of the game")
        self.assertFalse((self.folder / "TruckerLifeCore.dll").exists())

    def test_an_unchanged_kept_core_comes_back(self):
        cs.ensure(self.folder, "base", self.base, backup=self.backup)
        cs.ensure(self.folder, "dev", None, backup=self.backup, kept_first=True)
        self.assertEqual((self.folder / "TruckerLifeCore.dll").read_bytes(), b"DEV")

    def test_a_core_kept_before_the_record_existed_still_comes_back(self):
        # 2026-11-03 (sandbox): Base up to 0.74.25.64 kept the dev core without a record; uninstalling 0.74.25.65 then
        # left the game with no core and the start with ATS on the removed app
        cs.ensure(self.folder, "base", self.base, backup=self.backup)
        (self.folder / "autostart.txt").write_text("C:/removed/TruckerLifeBase.exe", encoding="utf-8")
        cs.slot_autostart("dev", self.backup).write_text("C:/dev/start_outside_game.bat", encoding="utf-8")
        cs.slot_record("dev", self.backup).unlink()
        self.assertTrue(cs.kept_ok("dev", self.backup))
        cs.release(self.folder, "base", backup=self.backup)
        self.assertEqual((self.folder / "TruckerLifeCore.dll").read_bytes(), b"DEV")
        self.assertEqual((self.folder / "autostart.txt").read_text(encoding="utf-8"), "C:/dev/start_outside_game.bat")

    def test_no_kept_core_still_gives_the_start_back(self):
        cs.ensure(self.folder, "base", self.base, backup=self.backup)
        cs.slot("dev", self.backup).write_bytes(b"MZ planted")                  # refused: its record does not match
        (self.folder / "autostart.txt").write_text("C:/removed/TruckerLifeBase.exe", encoding="utf-8")
        cs.slot_autostart("dev", self.backup).write_text("C:/dev/start_outside_game.bat", encoding="utf-8")
        cs.release(self.folder, "base", backup=self.backup)
        self.assertFalse((self.folder / "TruckerLifeCore.dll").exists())
        self.assertEqual((self.folder / "autostart.txt").read_text(encoding="utf-8"), "C:/dev/start_outside_game.bat")


if __name__ == "__main__":
    unittest.main()
