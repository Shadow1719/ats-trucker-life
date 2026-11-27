"""0.74.15: every settings key the code reads or writes must be in app_settings.DEFAULTS - the load drops the others
at every start (mods_game_version was lost: the old-mods banner rebuilt the mods on every start)."""
import re
import unittest
from pathlib import Path

from companion.app_settings import DEFAULTS


class SettingsKeysTests(unittest.TestCase):
    def test_every_key_used_is_kept(self):
        keys = set()
        for p in Path(__file__).resolve().parent.glob("*.py"):
            if p.name.startswith("test_"):
                continue
            keys |= set(re.findall(r'(?:settings|\bs)\.(?:get|set)\(\s*"([a-z_0-9]+)"', p.read_text(encoding="utf-8")))
        missing = sorted(k for k in keys if k not in DEFAULTS and not k.endswith("_"))
        self.assertEqual(missing, [])
