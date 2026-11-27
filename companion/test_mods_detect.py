"""Which other mods sit in the game folder (companion/mods_detect.py): presence, version resource, Snowymoon's
dxgi.dll and its settings file - nothing of theirs is changed."""
import tempfile
import unittest
from pathlib import Path

from companion import mods_detect as md


def version_blob(text: str) -> bytes:
    return (b"F\x00i\x00l\x00e\x00V\x00e\x00r\x00s\x00i\x00o\x00n\x00\x00\x00\x00\x00" + text.encode("utf-16le") + b"\x00\x00")


class ScanTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.win64 = Path(self._tmp.name) / "bin" / "win_x64"
        self.plugins = self.win64 / "plugins"
        (self.plugins / "spfPlugins" / "SPFProbe").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_nothing_there(self):
        items = md.scan(self.plugins)
        self.assertEqual([e["id"] for e in items], list(md.ORDER))
        self.assertFalse(any(e["found"] for e in items))
        self.assertEqual(md.summary(items, "none"), "none")
        self.assertEqual(md.scan(None), [dict(e, found=False) for e in items])

    def test_everyone_found(self):
        (self.win64 / "dxgi.dll").write_bytes(b"MZ\x00\x00snowymoon.io Lighting v2.5.9 - ATS\x00")
        (self.win64 / "snowymoon_lighting").mkdir()
        (self.win64 / "snowymoon_lighting" / "settings.cfg").write_bytes(b"[SSAO]\nSSAO_Intensity=1\n")
        (self.plugins / "MODGuard.dll").write_bytes(b"MZ" + version_blob("1.9.3"))
        (self.plugins / "moddir.txt").write_bytes(b"[control]\nsmoke_model=real\n")
        (self.plugins / "ZeemodsAudioFramework_retail_x64.dll").write_bytes(b"MZ")
        (self.plugins / "spf-framework.dll").write_bytes(b"MZ" + version_blob("1.2.5"))
        (self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").write_bytes(b"MZ")
        (self.plugins / "spfPlugins" / "MotionCab").mkdir()
        (self.plugins / "spfPlugins" / "MotionCab" / "MotionCab.dll").write_bytes(b"MZ")
        by = {e["id"]: e for e in md.scan(self.plugins)}
        self.assertTrue(all(e["found"] for e in by.values()))
        self.assertEqual(by["snowymoon"]["version"], "2.5.9")
        self.assertEqual(by["snowymoon"]["note"], "cfg: settings.cfg")
        self.assertEqual(by["spf"]["version"], "1.2.5")
        self.assertIsNone(by["probe"]["version"])
        self.assertEqual((by["modguard"]["version"], by["modguard"]["note"]), ("1.9.3", "ini"))
        self.assertTrue(by["zeemods"]["path"].endswith("ZeemodsAudioFramework_retail_x64.dll"))
        self.assertEqual(md.summary(list(by.values())),
                         "Snowymoon lighting 2.5.9 · MODGuard 1.9.3 · ZeeMods audio · "
                         "MotionCab · SPF 1.2.5 · Trucker Life probe")
        (self.plugins / "MODGuard.dll").rename(self.plugins / "MODGuard.dll.off")
        by = {e["id"]: e for e in md.scan(self.plugins)}
        self.assertEqual((by["modguard"]["found"], by["modguard"]["note"]), (False, "off"))

    def test_a_plain_dxgi_is_not_snowymoon(self):
        (self.win64 / "dxgi.dll").write_bytes(b"MZ some other wrapper")
        self.assertFalse({e["id"]: e for e in md.scan(self.plugins)}["snowymoon"]["found"])
        self.assertIsNone(md.snowymoon_config(self.win64))


if __name__ == "__main__":
    unittest.main()
