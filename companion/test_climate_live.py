"""0.74.23.13: the sky & weather live dials (climate_live.py) - the settings, the probe commands, the card's lines."""
import unittest

from companion import climate_live as cl


class Store:
    def __init__(self, d=None):
        self.d = dict(d or {})

    def get(self, k, default=None):
        return self.d.get(k, default)

    def set(self, k, v):
        self.d[k] = v


class Fake(cl.ClimateLiveMixin):
    def __init__(self, cfg=None, ok=True):
        self.settings = Store({"climate_live_cfg": cfg})
        self.sent, self.ok, self.status = [], ok, {}

    def t(self, key, **kw):
        return key + ("".join(f" {k}={v}" for k, v in kw.items()) if kw else "")

    def feature_status(self, fid, text=None):
        if text is not None:
            self.status[fid] = text
        return self.status.get(fid, "")

    def _cl_send(self, cmds):
        self.sent += list(cmds)
        return self.ok


class SettingsTest(unittest.TestCase):
    def test_defaults_and_clamps(self):
        s = cl.settings(None)
        self.assertFalse(s["on"])
        self.assertTrue(all(s[d[0]] == 100 for d in cl.DIALS))
        s = cl.settings({"on": 1, "fog_density": "900", "sun_color": -5, "rain": "x", "unknown": 3})
        self.assertTrue(s["on"])
        self.assertEqual(s["fog_density"], 400)             # the dial's top
        self.assertEqual(s["sun_color"], 20)                # its floor
        self.assertEqual(s["rain"], 100)                    # junk -> the default
        self.assertNotIn("unknown", s)

    def test_commands(self):
        cfg = cl.settings({"on": True, "fog_density": 150, "sun_halo": 0})
        cmds = cl.commands(cfg)
        self.assertEqual(len(cmds), 2)
        self.assertTrue(cmds[0].startswith("CLIMATE mul "))
        self.assertIn("FogDensity=1.50", cmds[0])
        self.assertIn("SunHaloColor=0.00", cmds[0])
        self.assertIn("RainIntensity=1.00", cmds[0])         # untouched dials go back to 1 explicitly
        self.assertEqual(cmds[1], "CLIMATE on")
        self.assertEqual(cl.commands(cl.settings({"on": False}))[1], "CLIMATE off")
        # every probe attribute name once, no spaces inside a pair
        names = [p.split("=")[0] for p in cmds[0][len("CLIMATE mul "):].split(" ")]
        self.assertEqual(sorted(names), sorted(d[1] for d in cl.DIALS))


class MixinTest(unittest.TestCase):
    def test_apply_on(self):
        a = Fake({"on": True, "fog_density": 150})
        a._cl_apply()
        self.assertEqual(a.sent[1], "CLIMATE on")
        self.assertIn("cl_sent n=1 what=FogDensity 150 %", a.status["climate_live"])

    def test_apply_off_and_no_probe(self):
        a = Fake({"on": False, "fog_density": 150})
        a._cl_apply()
        self.assertEqual(a.sent[1], "CLIMATE off")
        self.assertIn("cl_off_sent", a.status["climate_live"])
        b = Fake({"on": True}, ok=False)
        b._cl_apply()
        self.assertIn("sky_no_probe", b.status["climate_live"])

    def test_reset_and_state(self):
        a = Fake({"on": True, "fog_density": 150, "snow": 0})
        self.assertIn("cl_state_on what=FogDensity 150 %, SnowIntensity 0 %", a._cl_state())
        a._cl_reset()
        self.assertEqual(a.settings.get("climate_live_cfg"), dict(cl.DEFAULTS))
        self.assertEqual(a.sent[-1], "CLIMATE off")
        self.assertIn("cl_state_off what=-", a._cl_state())

    def test_status(self):
        a = Fake(None)
        a._cl_status()
        self.assertEqual(a.sent, ["CLIMATE status", "CLIMATE names"])
        self.assertIn("cl_status_sent", a.status["climate_live"])


if __name__ == "__main__":
    unittest.main()
