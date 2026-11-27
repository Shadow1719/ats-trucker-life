"""0.47: presets - Medium is today's defaults, every key exists, apply / current round-trip."""
import unittest

from companion import presets as pr
from companion.app_settings import DEFAULTS
from companion.condition import ConditionConfig
from companion.needs import NeedsConfig
from companion.parking import ParkingConfig


class S(dict):
    def get(self, k, default=None):
        return dict.get(self, k, DEFAULTS.get(k, default))

    def set(self, k, v):
        self[k] = v


def target():
    return pr.Target(S(), NeedsConfig(), ConditionConfig(), ParkingConfig())


class PresetTests(unittest.TestCase):
    def test_medium_is_default(self):
        t = target()
        for page in pr.PAGES:
            self.assertEqual(pr.current(page, t), "medium", page)

    def test_every_key_exists_and_presets_differ(self):
        t = target()
        for page, presets in pr.PAGES.items():
            self.assertEqual(set(presets), set(pr.PRESET_NAMES))
            keys = set(presets["medium"])
            for name, values in presets.items():
                self.assertEqual(set(values), keys, (page, name))           # same knobs in every preset
                for k in values:
                    self.assertIsNotNone(t.get(k), (page, k))             # a real setting / attribute
            self.assertNotEqual(presets["easy"], presets["real"], page)

    def test_apply_and_custom(self):
        t = target()
        touched = pr.apply("st_needs", "easy", t)
        self.assertEqual(touched, ["cond", "needs", "park"])
        self.assertEqual(pr.current("st_needs", t), "easy")
        t.set("needs.thirst_full", 500)
        self.assertEqual(pr.current("st_needs", t), "custom")
        pr.apply("st_needs", "medium", t)
        self.assertEqual(pr.current("st_needs", t), "medium")


if __name__ == "__main__":
    unittest.main()
