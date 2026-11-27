"""0.74.23.18: the Zeemods Audio Framework's XML (zaf_cfg.py)."""
import tempfile
import unittest
from pathlib import Path

from companion import zaf_cfg as z

XML = """<?xml version="1.0"?>
<Root>
\t<Settings>
\t\t<!-- allow_pedal_audio: "yes" to allow ... <allow_pedal_audio Value="maybe" /> -->
\t\t<allow_pedal_audio Value="yes" />
\t\t<refrigerated_trailer_audio_mode Value="always on" />
\t\t<AVMA_voice_type Value="Male1" />
\t</Settings>
\t<Hotkeys>
\t\t<toggle_CB Key="numpad_4" />
\t\t<change_truck_variant Key="control+shift+f12" />
\t</Hotkeys>
</Root>
"""


class XmlTest(unittest.TestCase):
    def test_read_skips_comments(self):
        self.assertEqual(z.read(XML), {"allow_pedal_audio": "yes", "refrigerated_trailer_audio_mode": "always on",
                                       "AVMA_voice_type": "Male1"})

    def test_plan_changes_only_the_values(self):
        new, changed = z.plan(XML, {"allow_pedal_audio": "no", "AVMA_voice_type": "", "not_there": "x"})
        self.assertEqual(sorted(changed), ["AVMA_voice_type", "allow_pedal_audio"])
        self.assertIn('<allow_pedal_audio Value="no" />', new)
        self.assertIn('<AVMA_voice_type Value="" />', new)
        self.assertIn('Value="maybe"', new)                     # the comment stays as it was
        self.assertNotIn("not_there", new)
        self.assertEqual(new.replace('"no"', '"yes"', 1).replace('Value=""', 'Value="Male1"'), XML)

    def test_write_backup_restore(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / z.XML
            p.write_text(XML, encoding="utf-8")
            z.write(p, {"allow_pedal_audio": "no"})
            self.assertTrue(p.with_name(z.BACKUP).is_file())
            z.write(p, {"allow_pedal_audio": "yes"})
            self.assertTrue(z.restore(p))
            self.assertEqual(p.read_text(encoding="utf-8"), XML)

    def test_key_combos(self):
        self.assertEqual(z.combo("control+shift+f12"), (frozenset({"ctrl", "shift"}), 0x7B))
        self.assertEqual(z.combo("numpad_4"), (frozenset(), 0x64))


if __name__ == "__main__":
    unittest.main()
