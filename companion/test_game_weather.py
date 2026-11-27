"""0.61: the game-weather controller, protocol, CB schedule (game_weather.py) and the app wiring (game_weather_ui.py)."""
import json
import unittest
from datetime import date

from companion.game_weather import (MAX_LINE, ControlConfig, GameWeather, Probe, WeatherController, WeatherSchedule,
                                    cb_live_line, cb_local_line, from_live, from_model, local_target, parse_line,
                                    release_line, validate, weather_line)

API = {"proto": 1, "caps": ["mode", "rain", "thunder"], "ready": True, "owner": None}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def probe(**kw):
    p = Probe(connected=True, mp=None, seen=10, api=dict(API))
    for k, v in kw.items():
        setattr(p, k, v)
    return p


RAIN = GameWeather("local", "bad", 0.8, 0.0, "model: rain (heavy)")
NICE = GameWeather("local", "nice", None, 0.0, "model: clear")


def ctl(**cfg):
    clock = Clock()
    c = WeatherController(ControlConfig(apply=True, **cfg), clock=clock)
    c.set_source("local")
    return c, clock


def payload(line):
    verb, p, why = parse_line(line)
    assert why is None, why
    return verb, p


class ProtocolTests(unittest.TestCase):
    def test_line_round_trip(self):
        line = weather_line(RAIN, "w1", 120)
        self.assertTrue(line.startswith("WEATHER {"))
        verb, p = payload(line)
        self.assertEqual((verb, p["mode"], p["rain"], p["lease_s"], p["v"], p["src"]), ("WEATHER", "bad", 0.8, 120, 1, "local"))
        self.assertLessEqual(len(line), MAX_LINE)
        self.assertEqual(parse_line(release_line("w2", "off"))[0], "WEATHER_RELEASE")

    def test_strict_validation(self):
        good = {"v": 1, "id": "w1", "src": "local", "mode": "bad", "lease_s": 60}
        self.assertIsNone(validate(good))
        for change, why in (({"v": 2}, "proto"), ({"id": "a b"}, "id"), ({"src": "cb"}, "src"), ({"mode": "snow"}, "mode"),
                            ({"rain": 1.2}, "rain"), ({"rain": float("nan")}, "rain"), ({"rain": True}, "rain"),
                            ({"thunder": -0.1}, "thunder"), ({"lease_s": 5}, "lease_s"), ({"lease_s": 60.5}, "lease_s"),
                            ({"instant": 1}, "instant"), ({"temp": 3}, "unknown_field"),
                            ({"transition_game_min": 0}, "transition_game_min"),
                            ({"transition_game_min": 90}, "transition_game_min")):
            self.assertEqual(validate({**good, **change}), why, change)
        self.assertEqual(parse_line("WEATHER " + json.dumps({**good, "pad": "x" * 600}))[2], "too_long")
        self.assertEqual(parse_line("WEATHER {not json")[2], "json")
        with self.assertRaises(ValueError):
            weather_line(GameWeather("local", "bad", 1.5), "w1", 60)

    def test_caps_leave_out_what_the_probe_cannot_do(self):
        _, p = payload(weather_line(RAIN, "w1", 60, caps=("mode",)))
        self.assertNotIn("rain", p)
        # 0.74.21: the blend length only to a probe that says it can (0.8.69), never with an instant switch
        _, p = payload(weather_line(RAIN, "w1", 60, caps=("mode", "transition"), transition_min=45))
        self.assertEqual(p["transition_game_min"], 45)
        self.assertNotIn("transition_game_min", payload(weather_line(RAIN, "w1", 60, caps=("mode",), transition_min=45))[1])
        self.assertNotIn("transition_game_min", payload(weather_line(RAIN, "w1", 60, True, ("mode", "transition"), 45))[1])
        self.assertNotIn("thunder", p)


class ControllerTests(unittest.TestCase):
    def test_sends_once_then_dedupes_and_rate_limits(self):
        c, clock = ctl(ramp=0)                                  # 0.64.6: no ramp here
        self.assertEqual(len(c.tick(RAIN, probe())), 1)
        clock.t += 1
        self.assertEqual(c.tick(RAIN, probe()), [])                               # same weather: nothing
        clock.t += 1
        self.assertEqual(c.tick(GameWeather("local", "bad", 0.85, 0.0), probe()), [])   # under the rain step
        self.assertEqual(c.tick(NICE, probe()), [])                               # a change, but too soon
        clock.t += 25
        self.assertEqual(payload(c.tick(NICE, probe())[0])[1]["mode"], "nice")

    def test_dry_sky_flapping_is_held_rain_is_not(self):
        """0.69: overcast / clear readings alternating every ~40 s must not switch the game's sky each time."""
        c, clock = ctl(ramp=0, sky_min_s=0)                       # the sky minimum: SkyMinimumTests
        dry_bad = GameWeather("live", "bad", 0.0, 0.0, "live overcast")
        nice = GameWeather("live", "nice", 0.0, 0.0, "radar dry")
        c.set_source("live")
        c.config.apply_live = True
        self.assertEqual(payload(c.tick(nice, probe())[0])[1]["mode"], "nice")
        for i in range(8):                                       # bad, nice, bad, nice ... every 40 s
            clock.t += 40
            self.assertEqual(c.tick(dry_bad if i % 2 == 0 else nice, probe()), [], i)
        sent = []
        for _ in range(6):                                       # overcast for real now
            clock.t += 40
            sent += c.tick(dry_bad, probe())
        self.assertEqual([payload(x)[1]["mode"] for x in sent], ["bad"])   # once, after 180 s wanted
        clock.t += 40
        rain = c.tick(GameWeather("live", "bad", 0.45, 0.0, "radar rain"), probe())
        self.assertEqual(payload(rain[0])[1]["rain"], 0.45)      # rain is never held back

    def test_a_sky_stays_ten_minutes_even_when_a_shower_edge_comes_and_goes(self):
        """0.73.42 (the maintainer: sudden light jumps at night - nice, rain, nice, rain within 11 min)."""
        c, clock = ctl(ramp=0)
        c.set_source("live")
        c.config.apply_live = True
        nice = GameWeather("live", "nice", 0.0, 0.0, "radar dry")
        shower = GameWeather("live", "bad", 0.4, 0.0, "radar rain")
        c.tick(nice, probe())
        modes = []
        for i in range(14):                                      # the edge: rain, dry, rain ... every 40 s
            clock.t += 40
            modes += [payload(x)[1]["mode"] for x in c.tick(shower if i % 4 < 2 else nice, probe())]
        self.assertEqual(modes, [])                              # 560 s: the sky stays
        clock.t += 60
        modes += [payload(x)[1]["mode"] for x in c.tick(shower, probe())]
        self.assertEqual(modes, ["bad"])                         # 10 min on: the rain may come

    def test_rain_ramps_and_fades_before_clearing(self):
        c, clock = ctl(ramp=0.25, ramp_jitter=0)
        c.tick(GameWeather("local", "bad", 0.0, 0.0), probe())
        rains = []
        for _ in range(4):
            clock.t += 25
            rains.append(payload(c.tick(GameWeather("local", "bad", 0.9, 0.0), probe())[0])[1]["rain"])
        self.assertEqual(rains, [0.25, 0.5, 0.75, 0.9])
        clock.t += 25
        first = payload(c.tick(NICE, probe())[0])[1]                            # fades under the bad sky
        self.assertEqual((first["mode"], first["rain"]), ("bad", 0.65))

    def test_lease_is_renewed_while_holding(self):
        c, clock = ctl(lease_s=60)
        sent = c.tick(RAIN, probe())
        c.on_result({"id": payload(sent[0])[1]["id"], "ok": True, "reason": "applied"})
        clock.t += 10
        self.assertEqual(c.tick(RAIN, probe()), [])
        clock.t += 15                                                            # past lease / 3
        self.assertEqual(len(c.tick(RAIN, probe())), 1)

    def test_old_probe_is_told_once_without_retry(self):
        c, clock = ctl()
        old = probe(api=None, seen=2)
        self.assertEqual(c.tick(RAIN, old), [])
        self.assertNotEqual(c.status, "old_probe")                               # too early to tell
        old.seen = 6
        for _ in range(5):
            clock.t += 30
            self.assertEqual(c.tick(RAIN, old), [])
        self.assertEqual((c.status, c.reason), ("old_probe", "needs_probe_update"))
        self.assertEqual(sum("needs the probe update" in x for x in c.log), 1)
        self.assertEqual(len(c.tick(RAIN, probe())), 1)                          # the updated probe reconnected

    def test_spf_not_ready_and_multiplayer_send_nothing(self):
        c, _ = ctl()
        self.assertEqual(c.tick(RAIN, probe(api={**API, "ready": False})), [])
        self.assertEqual(c.reason, "spf_not_ready")
        self.assertEqual(c.tick(RAIN, probe(mp="unknown")), [])
        self.assertEqual(c.status, "multiplayer")
        self.assertEqual(c.tick(RAIN, probe(mp="TruckersMP")), [])

    def test_apply_off_sends_nothing(self):
        c = WeatherController(ControlConfig(apply=False))
        c.set_source("local")
        self.assertEqual(c.tick(RAIN, probe()), [])

    def test_ack_is_not_confirmation(self):
        c, clock = ctl(confirm_s=60)
        rid = payload(c.tick(RAIN, probe())[0])[1]["id"]
        c.on_result({"id": "someone-else", "ok": True})
        self.assertEqual(c.status, "sent")
        c.on_result({"id": rid, "ok": True, "reason": "applied"})
        self.assertEqual(c.status, "applied")                                    # void setters: not proof
        c.on_observed(0, 0.0)                                                    # the game still shows nice
        self.assertEqual(c.status, "applied")
        c.on_observed(1, 0.78)
        self.assertEqual(c.status, "confirmed")
        c.on_observed(0, 0.0)                                                    # the game changed it back
        self.assertNotEqual(c.status, "confirmed")
        clock.t += 61
        c.on_observed(0, 0.0)
        self.assertEqual(c.status, "not_confirmed")

    def test_refusal_is_kept_and_not_hammered(self):
        c, clock = ctl()
        rid = payload(c.tick(RAIN, probe())[0])[1]["id"]
        c.on_result({"id": rid, "ok": False, "reason": "owner_busy"})
        self.assertEqual((c.status, c.reason, c.holding), ("refused", "owner_busy", False))
        clock.t += 30
        self.assertEqual(c.tick(RAIN, probe()), [])
        clock.t += 31
        self.assertEqual(len(c.tick(RAIN, probe())), 1)

    def test_disconnect_drops_the_lease_locally(self):
        c, clock = ctl()
        rid = payload(c.tick(RAIN, probe())[0])[1]["id"]
        c.on_result({"id": rid, "ok": True})
        self.assertEqual(c.tick(RAIN, probe(connected=False)), [])
        self.assertEqual((c.status, c.holding), ("no_probe", False))             # the probe restores on its own
        clock.t += 1
        self.assertEqual(c.tick(RAIN, probe()), [])                              # 0.73.43: back - settles first
        self.assertEqual(c.reason, "settling")
        clock.t += 41
        self.assertEqual(len(c.tick(RAIN, probe())), 1)                          # the same sky 40 s: send again

    def test_after_a_load_a_changing_sky_settles_first(self):
        c, clock = ctl()
        c.tick(RAIN, probe(connected=False))
        c.note_game_time(1000.0)
        self.assertEqual(c.tick(NICE, probe()), [])                              # the stale reading of the old place
        clock.t += 30
        self.assertEqual(c.tick(RAIN, probe()), [])                              # the real one: the wait starts again
        clock.t += 39
        self.assertEqual(c.tick(RAIN, probe()), [])
        clock.t += 2
        out = c.tick(RAIN, probe())
        self.assertEqual(len(out), 1)
        self.assertEqual(payload(out[0])[1]["mode"], "bad")                       # one sky, no nice -> rain flip

    def test_off_releases_and_stops(self):
        c, clock = ctl()
        rid = payload(c.tick(RAIN, probe())[0])[1]["id"]
        c.on_result({"id": rid, "ok": True})
        out = c.set_source("off")
        self.assertEqual(payload(out[0])[0], "WEATHER_RELEASE")
        c.on_result({"id": payload(out[0])[1]["id"], "ok": True, "reason": "released"})
        self.assertEqual(c.status, "released")
        clock.t += 100
        self.assertEqual(c.tick(RAIN, probe()), [])

    def test_live_and_local_never_overlap(self):
        c, clock = ctl(apply_live=True)
        rid = payload(c.tick(RAIN, probe())[0])[1]["id"]
        c.on_result({"id": rid, "ok": True})
        out = c.set_source("live")
        self.assertEqual(payload(out[0])[0], "WEATHER_RELEASE")                 # LOCAL lets go first
        clock.t += 30
        self.assertEqual(c.tick(RAIN, probe()), [])                              # a LOCAL target is not taken in LIVE
        live = GameWeather("live", "bad", 0.5, 0.0, "live: Rain")
        self.assertEqual(payload(c.tick(live, probe())[0])[1]["src"], "live")

    def test_live_writes_only_when_allowed(self):
        c, _ = ctl(apply_live=False)                       # 0.79.2: on by default - switched off here to test the off
        c.set_source("live")
        self.assertEqual(c.tick(GameWeather("live", "bad", 0.5), probe()), [])

    def test_sleep_jump_skips_the_rate_limit(self):
        c, clock = ctl()
        c.note_game_time(600)
        c.tick(RAIN, probe())
        clock.t += 2
        c.note_game_time(1100)                                                   # 8 game hours in a bed
        self.assertEqual(len(c.tick(NICE, probe())), 1)


class SourceTests(unittest.TestCase):
    def test_model_is_normalized(self):
        self.assertEqual(from_model({"falling": None, "sky": "clear"}).mode, "nice")
        storm = from_model({"falling": "storm", "heavy": True})
        self.assertEqual((storm.mode, storm.rain, storm.thunder), ("bad", 0.95, 1.0))
        snow = from_model({"falling": "snow", "heavy": False})
        self.assertEqual((snow.mode, snow.rain), ("bad", None))                  # the game's own precipitation

    def test_live_reading(self):
        self.assertIsNone(from_live(None))
        self.assertEqual(from_live({"game": "nice", "en": "Clear"}).mode, "nice")
        w = from_live({"game": "bad", "kind": "rain", "mm": 3.0, "en": "Rain"})
        self.assertEqual((w.source, w.mode, w.rain), ("live", "bad", 0.75))


class ScheduleTests(unittest.TestCase):
    def test_reserve_rules(self):
        s = WeatherSchedule()
        self.assertEqual(s.reserve("live", "rain", "WY_south", 100, 60, 50)[1], "not_local")
        self.assertEqual(s.reserve("local", "rain", None, 100, 60, 50)[1], "no_zone")
        self.assertEqual(s.reserve("local", "rain", "Z", 55, 60, 50)[1], "lead")              # too soon
        self.assertEqual(s.reserve("local", "rain", "Z", 100, 10, 50)[1], "duration")
        ev, why = s.reserve("local", "rain", "Z", 100, 60, 50)
        self.assertEqual(why, "ok")
        self.assertEqual(s.reserve("local", "storm", "Z", 130, 60, 50)[1], "overlap")
        self.assertEqual(s.reserve("local", "rain", "Y", 130, 60, 50)[1], "ok")             # another zone

    def test_announced_event_drives_local_weather_in_its_zone(self):
        s = WeatherSchedule()
        ev, _ = s.reserve("local", "storm", "Z", 100, 60, 50, rain=0.7)
        text = cb_local_line(ev, 50)
        self.assertIn("50 minutes", text)
        self.assertIsNone(s.update(80, "Z", "local"))
        now = s.update(110, "Z", "local")
        self.assertIs(now, ev)
        w = local_target({"falling": None, "sky": "clear"}, now)
        self.assertEqual((w.mode, w.rain, w.thunder), ("bad", 0.7, 1.0))
        self.assertEqual(local_target({"falling": None, "sky": "clear"}, None).mode, "nice")

    def test_route_change_sleep_and_mode_change(self):
        s = WeatherSchedule()
        a, _ = s.reserve("local", "rain", "Z", 100, 60, 50)
        b, _ = s.reserve("local", "rain", "Y", 300, 60, 50)
        s.update(110, "Z", "local")
        self.assertEqual(a.status, "active")
        s.update(120, "X", "local")                                              # the truck left the zone
        self.assertEqual(a.status, "missed")
        s.update(500, "Y", "local")                                              # slept through b
        self.assertEqual(b.status, "missed")
        c, _ = s.reserve("local", "snow", "Y", 600, 60, 550)
        s.update(560, "Y", "live")                                               # source changed: cancelled
        self.assertEqual(c.status, "cancelled")
        self.assertIsNone(s.update(610, "Y", "local"))

    def test_live_cb_says_observation_or_forecast(self):
        self.assertIn("right now", cb_live_line("observed", "light rain"))
        self.assertIn("forecast", cb_live_line("forecast", "storms"))


class WiringTests(unittest.TestCase):
    """game_weather_ui with a fake app and a fake probe state."""

    def setUp(self):
        from companion import probe_dashboard as pd
        self.pd = pd
        self.sent = []
        self._send, self._mp = pd.send_command, pd.multiplayer
        pd.send_command = lambda line: self.sent.append(line) or True
        with pd.lock:
            self._state = dict(pd.state)
            pd.state.update({"connected": True, "mp": "None", "conn_messages": 10, "weather_api": dict(API),
                             "data": {"game.time": 600.0 + 1440 * 30, "world.city": "Rawlins",
                                      "world.weather_bad": 0, "world.rain": 0.0}})

    def tearDown(self):
        self.pd.send_command = self._send
        with self.pd.lock:
            self.pd.state.clear()
            self.pd.state.update(self._state)

    def app(self, **settings):
        from companion.app_settings import DEFAULTS
        from companion.actions_cb import CbActionsMixin            # 0.74.26: the CB weather warnings live there
        from companion.game_weather_ui import GameWeatherMixin

        class S(dict):
            def get(self, k):
                return dict.get(self, k, DEFAULTS.get(k))

            def set(self, k, v):
                self[k] = v

        class Where:
            state = "wyoming"

        class Live:
            last = None

        class App(GameWeatherMixin, CbActionsMixin):
            lang = "en"
            where = Where()
            live = Live()

            def t(self, k, **kw):
                return k

            def _log(self, m):
                self.logs.append(m)

            def _wx_source(self):
                v = self.settings.get("wx_source")
                return v if v in ("app", "live", "off") else "app"

            def _game_date(self):
                return date(2026, 7, 15)

        a = App()
        a.settings, a.logs = S({"wx_source": "app", **settings}), []
        a._gw_init()
        return a

    def test_nothing_is_written_by_default(self):
        a = self.app()
        a._gw_tick()
        self.assertEqual(self.sent, [])

    def test_local_writes_through_the_probe(self):
        a = self.app(wx_apply=True, cb_wx=False, wx_storm=False)   # 0.67: the storm look has its own test
        a._gw_tick()
        self.assertEqual(len(self.sent), 1)
        verb, p = payload(self.sent[0])
        self.assertEqual((verb, p["src"]), ("WEATHER", "local"))
        with self.pd.lock:
            self.pd.state["weather_results"] = [{"id": p["id"], "ok": True, "reason": "applied"}]
        a._gw_tick()
        self.assertIn(a.gw.status, ("applied", "confirmed"))

    def test_old_probe(self):
        with self.pd.lock:
            self.pd.state["weather_api"] = None
        a = self.app(wx_apply=True, cb_wx=False)
        a._gw_tick()
        self.assertEqual((self.sent, a.gw.status), ([], "old_probe"))

    def test_off_releases(self):
        a = self.app(wx_apply=True, cb_wx=False)
        a._gw_tick()
        rid = payload(self.sent[0])[1]["id"]
        with self.pd.lock:
            self.pd.state["weather_results"] = [{"id": rid, "ok": True}]
        a._gw_tick()
        a.settings.set("wx_source", "off")
        a._gw_tick()
        self.assertEqual(payload(self.sent[-1])[0], "WEATHER_RELEASE")

    def test_cb_announcement_is_reserved_first(self):
        a = self.app(cb_wx=True, cb_wx_chance=100, cb_enabled=True)
        said = []
        a._gw_cb_say = said.append

        class Lib:
            characters = {"a": object()}

        class CB:
            library = Lib()
        a.cb, a.cb_busy, a._gw_cb_next = CB(), False, 0
        a._gw_where({"game.time": 600.0})
        zone, day, hour, gt = a._gw_where(self.pd.state["data"])
        for _ in range(40):                                                      # many chances: some lines
            a._gw_cb_next = 0
            a._gw_cb_tick({}, "local", zone, day, hour, gt)
        planned = [e for e in a.gw_schedule.events if e.status == "planned"]
        self.assertGreater(len(said), 0)
        self.assertEqual(len(said), len(planned))                                # every line has its event
        for e in planned:
            self.assertEqual(e.zone, zone)
        a.gw_schedule.update(gt, zone, "live")
        self.assertTrue(all(e.status == "cancelled" for e in planned))



class StormLookTests(unittest.TestCase):
    """0.67:  storm levels -> the WEATHERFX line."""

    def test_levels_day_night_and_gate(self):
        from companion.game_weather import storm_fx, storm_level
        self.assertEqual([storm_level(r) for r in (0.2, 0.45, 0.7, 0.9, 1.0)], ["light", "moderate", "heavy", "storm", "extreme"])
        self.assertEqual(storm_fx(0, False), "WEATHERFX off")
        day = storm_fx(0.9, False)
        self.assertIn("fog=2:0.02", day)
        self.assertIn("sun=0.5", day)
        self.assertNotIn("light=", day)                                    # no warning, no lightning
        night = storm_fx(0.9, True, thunder_warning=True)
        self.assertIn("fog=1.65:0.012", night)
        self.assertIn("sun=1 ", night)                                     # the night keeps its light
        self.assertIn("light=0.35", night)
        self.assertIn("fog=1.5:0.02", storm_fx(0.9, False, strength=0.5))  # half way to the table

if __name__ == "__main__":
    unittest.main()


class DenseFogTests(unittest.TestCase):
    """0.74.5 (the maintainer's 25 Oct test: "dense fog renders a clear sky"): dense fog = the overcast sky, dry."""

    def test_model_and_live(self):
        from companion.game_weather import from_live, from_model
        g = from_model({"fog": True, "fog_level": "dense"})
        self.assertEqual((g.mode, g.rain), ("bad", 0.0))
        self.assertEqual(from_model({"fog": True, "fog_level": "light"}).mode, "nice")
        g = from_live({"kind": "fog", "en": "Fog", "game": "nice"})
        self.assertEqual((g.mode, g.rain), ("bad", 0.0))
        self.assertEqual(from_live({"kind": "clear", "en": "Clear", "game": "nice"}).mode, "nice")
