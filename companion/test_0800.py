"""0.80.0 / core 0.9.64 (the maintainer 2026-11-06: "at ANY time skip a loading screen + an explanation + an animated icon,
like at the sleep"): every skip puts up the waiting screen - its kind (the icon), a title, the why - and takes it away
once the picture is back."""
import re
import unittest
from pathlib import Path

from companion import probe_dashboard as pd
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

HERE = Path(__file__).parent
CORE = HERE.parent / "tools" / "spf-probe"


class SkipScreenCommandTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self._orig = pd.send_command
        pd.send_command = lambda line: self.sent.append(line) or True
        self.addCleanup(setattr, pd, "send_command", self._orig)

    def test_the_line_the_core_reads(self):
        pd.skip_screen("unload", "AT THE DOCK", "Unloading at the retail DC.\nThe dock is closed until 06:00.")
        self.assertEqual(self.sent, ["SKIPFX unload AT THE DOCK\tUnloading at the retail DC. The dock is closed until 06:00."])

    def test_an_unknown_kind_is_a_wait_and_the_text_is_kept_short(self):
        pd.skip_screen("teleport", "T" * 200, "x " * 400)
        kind, rest = self.sent[0][len("SKIPFX "):].split(" ", 1)
        title, text = rest.split("\t")
        self.assertEqual(kind, "wait")
        self.assertLessEqual(len(title), 80)
        self.assertLessEqual(len(text), 400)

    def test_off_later_needs_a_timer_and_never_raises(self):
        pd.skip_screen_off_later(None)
        calls = []

        class Root:
            def after(self, ms, fn):
                calls.append(ms)
                fn()
        pd.skip_screen_off_later(Root(), 7000)
        self.assertEqual((calls, self.sent), ([7000], ["SKIPFX 0"]))


class EverySkipHasItsScreenTests(unittest.TestCase):
    CASES = {"waits_ui.py": ('"load" if plan["pickup"] else "unload"', '"wait", self.t("noload_title")'),
             "actions_hours.py": ('"rest", self.t("ph_stop")',),
             "kitchen_ui.py": ('"cook", self.t("kit_sit_eat")',),
             "inspect_ui.py": ('"repair", self.t("spare_title")',),
             "ptf_ui.py": ('"repair", self.t("pretrip_title")',),
             "duty_ui.py": ('"sleep", self.t("sleep_title")',)}   # 2026-11-08: the pre-trip has no skip any more

    def test_each_skip_says_what_it_is(self):
        for name, kinds in self.CASES.items():
            src = (HERE / name).read_text(encoding="utf-8")
            for k in kinds:
                self.assertIn(f"probe_dashboard.skip_screen({k}", src, name)
            self.assertIn("skip_screen_off_later(", src, name)

    def test_steps_stay_black_between_them(self):
        for name in ("waits_ui.py", "ptf_ui.py", "duty_ui.py"):
            self.assertIn("SKIPMORE", (HERE / name).read_text(encoding="utf-8"), name)


class CoreTests(unittest.TestCase):
    def test_the_core_knows_the_same_kinds(self):
        hud = (CORE / "hud_overlay.hpp").read_text(encoding="utf-8")
        names = re.search(r'static const char\* names\[\] = \{([^}]*)\}', hud).group(1)
        self.assertEqual([n.strip().strip('"') for n in names.split(",")][1:], list(pd.SKIP_KINDS))
        plug = core_source()
        self.assertIn('if (line.rfind("SKIPFX ", 0) == 0) { handle_skipfx(line.substr(7)); return; }', plug)
        self.assertIn("g_skip_game_min = common.game_time;", plug)
        self.assertIn('(g_skipfx.load() != SKX_OFF ? 5.0 : 1.5)', plug)
        ver = re.search(r'api->Info_SetVersion\(h, "0\.9\.(\d+)"\);', plug)    # 0.9.64 or later (0.9.65: wash)
        self.assertTrue(ver and int(ver.group(1)) >= 64)

    def test_no_lock_of_the_game_state_on_the_render_thread(self):
        hud = (CORE / "hud_overlay.hpp").read_text(encoding="utf-8")
        screen = hud[hud.index("inline void skip_screen("):hud.index("void fade_frame(")]
        self.assertNotIn("g_state_mutex", screen)          # 0.78.1's sleep crash was a lock taken twice


class DockTriggerTests(unittest.TestCase):
    """the maintainer 2026-11-07: a save loaded with an active job (on the highway, loaded) started "Loading at a manufacturing
    8 h 19 min" - "only by the LOAD or UNLOAD trigger"."""

    def make(self):
        from companion.waits_ui import WaitsMixin

        class App(WaitsMixin):
            def __init__(self):
                self.settings = {"waits_on": True}
                self.started = []

            def _wait_start(self, d, pickup):
                self.started.append(pickup)

            def _wait_step(self, d):
                pass
        return App()

    def job(self, on=True, loaded=None, **kw):
        d = {"job.on": on, "game.time": 600, "job.cargo_id": "steel", "job.from": "Reno", "job.to": "Elko",
             "job.income": 9000}
        if loaded is not None:
            d["job.loaded"] = loaded
        d.update(kw)
        return d

    def test_a_save_loaded_with_a_job_or_a_ready_trailer_never_waits(self):
        app = self.make()
        app._waits_tick(self.job(on=False))
        app._waits_tick(self.job(loaded=True))          # the save comes in already loaded (or a freight-market job)
        app._waits_tick(self.job(loaded=True))
        self.assertEqual(app.started, [])

    def test_the_cargo_loaded_at_the_shipper_starts_the_loading(self):
        app = self.make()
        app._waits_tick(self.job(loaded=False))         # a cargo-market job: at the shipper, not loaded yet
        app._waits_tick(self.job(loaded=True))          # the game loads it
        self.assertEqual(app.started, [True])
        app._waits_tick(self.job(loaded=True))
        self.assertEqual(app.started, [True])

    def test_another_job_or_an_old_core_without_the_flag_does_not_count(self):
        app = self.make()
        app._waits_tick(self.job(loaded=False))
        app._waits_tick(self.job(loaded=True, **{"job.to": "Ely"}))   # not the same job
        app._waits_tick(self.job())                                    # an older core: no "loaded" at all
        app._waits_tick(self.job())
        self.assertEqual(app.started, [])

    def test_the_core_sends_the_flag(self):
        plug = core_source()
        self.assertIn('",\\"loaded\\":" << boolean(s.job.is_cargo_loaded)', plug)


class MapPinTests(unittest.TestCase):
    """the maintainer 2026-11-07: the app map's arrow ~50 km west of the phone's - the pin (arrow + label) was centered."""

    def test_only_the_mark_sits_on_the_point(self):
        css = (HERE / "web" / "common" / "map.css").read_text(encoding="utf-8")
        self.assertIn(".tlm-pin{position:absolute;transform:translate(0,-50%);", css)
        self.assertNotIn("translate(-50%,-50%);display:flex", css)
        self.assertIn(".tlm-pin > .tlm-arrow{margin-left:-13px;", css)     # the arrow is 26 px wide
        self.assertIn(".tlm-pin > i{margin-left:-8px;", css)               # the dot: 12 px + 2 x 2 px border
        self.assertIn(".tlm-arrow{width:26px;height:26px;", css)


class RestockTests(unittest.TestCase):
    """the maintainer 2026-11-07: the inventory "is useless as it is" - Base has no expense rules, so it never filled."""

    def make(self):
        import tempfile
        from companion.actions_needs import NeedsActionsMixin
        from companion.needs import STOCK_TAGS, DriverNeeds

        class App(NeedsActionsMixin):
            def __init__(self):
                self.logs = []
                self.needs = DriverNeeds()
                self.needs.set_cabin(STOCK_TAGS, cab="big_sleeper", source="my_truck", key="k")
                self.needs.storage.items = []                                # the cab emptied (eaten, drunk)
                self.needs._grid_mirror()
                tmp = tempfile.mkdtemp()
                self.needs_path = Path(tmp) / "needs.json"

            def _log(self, m):
                self.logs.append(m)
        return App()

    def test_a_visit_fills_up_to_max_once(self):
        app = self.make()
        from companion.needs import STOCK_TAGS
        got = app._needs_restock("shop")
        self.assertTrue(got)
        for tag in STOCK_TAGS:
            self.assertEqual(app.needs.total(tag), app.needs.target_max(tag), tag)
        self.assertEqual(app._needs_restock("refuel"), {})           # already full: nothing more
        self.assertTrue(any("Supplies restocked (shop)" in m for m in app.logs))

    def test_the_shop_and_the_refuel_call_it(self):
        src = (HERE / "actions_needs.py").read_text(encoding="utf-8")
        self.assertIn('self._needs_restock("shop")', src)
        self.assertIn('self._needs_restock("refuel")', src)


class SkipBarTests(unittest.TestCase):
    """the maintainer 2026-11-07 (another plugin's wash screen): a progress bar - the end game minute in a third field."""

    def test_the_end_minute_rides_along(self):
        sent = []
        orig = pd.send_command
        pd.send_command = lambda line: sent.append(line) or True
        self.addCleanup(setattr, pd, "send_command", orig)
        with pd.lock:
            old = pd.state.get("data")
            pd.state["data"] = {"game.time": 1000}
        self.addCleanup(lambda: pd.state.__setitem__("data", old))
        pd.skip_screen("load", "AT THE DOCK", "Loading.", 120)
        pd.skip_screen("wait", "NO LOADS", "Waiting.")
        self.assertEqual(sent, ["SKIPFX load AT THE DOCK\tLoading.\t1120", "SKIPFX wait NO LOADS\tWaiting."])

    def test_the_core_draws_the_bar_from_it(self):
        hud = (CORE / "hud_overlay.hpp").read_text(encoding="utf-8")
        self.assertIn("to = std::atol(text.c_str() + tab2 + 1);", hud)
        self.assertIn("g_skipfx_from = (long)g_skip_game_min.load(); g_skipfx_to = to;", hud)
        self.assertIn("(m - f) / (double)(t - f)", hud)


class HeldOffTests(unittest.TestCase):
    """the maintainer 2026-11-07: no police lights, no pull-over, no cab prompts - Base held their switches off."""

    class Store(dict):
        def get(self, k, d=None):
            return dict.get(self, k, d)

        def set(self, k, v):
            self[k] = v

    def setUp(self):
        from companion import modules
        self.m = modules
        self.old = modules.ACTIVE
        self.addCleanup(setattr, modules, "ACTIVE", self.old)

    def test_the_cab_prompts_pump_ledger_skies_have_owners_now(self):
        from companion import tiers
        self.m.ACTIVE = {"needs", "economy", "skies", "phone"}
        held = tiers._held_keys([], "base")
        for k in ("s.kitchen_on", "s.cab_points_on", "s.bunk_point_on", "s.cab_anim_on", "s.pump_on", "s.ledger_on",
                  "s.sky_on"):
            self.assertNotIn(k, held, k)
        for k in tiers.RETIRED_OFF:
            self.assertIn(k, held, k)                               # retired: still held off
        self.m.ACTIVE = set()
        self.assertIn("s.kitchen_on", tiers._held_keys([], "base"))   # without Driver's needs: off

    def test_held_off_by_mistake_goes_back_on_once(self):
        from companion import settings_schema as ss, tiers
        self.m.ACTIVE = {m.id for m in self.m.MODULES}              # every addon here
        st = self.Store({"s.scenes_on": False, "s.kitchen_on": False, "s.sky_on": False, "s.reshade_on": False,
                         "s.flat_on": False})
        on = tiers.restore_held_once(st, ss.features(), "base")
        self.assertIn("s.scenes_on", on)
        self.assertIn("s.kitchen_on", on)
        self.assertIn("s.sky_on", on)
        self.assertNotIn("s.reshade_on", on)                        # retired
        self.assertNotIn("s.flat_on", on)                           # off by default: left as it is
        st["s.scenes_on"] = False                                   # the player turns it off afterwards
        self.assertEqual(tiers.restore_held_once(st, ss.features(), "base"), [])
        self.assertIs(st["s.scenes_on"], False)
        self.assertEqual(tiers.restore_held_once(self.Store(), ss.features(), "dev"), [])

    def test_a_paid_addon_late_still_gets_its_switches_back(self):
        from companion import settings_schema as ss, tiers
        free = {m.id for m in self.m.MODULES if m.tier != "paid"}
        self.m.ACTIVE = set(free)                                   # the first start: no paid package loaded yet
        st = self.Store({"s.scenes_on": False, "s.sky_on": False})
        self.assertEqual(tiers.restore_held_once(st, ss.features(), "base"), ["s.sky_on"])
        self.assertIs(st["s.scenes_on"], False)
        self.m.ACTIVE = free | {"law"}                              # a later start: Law & Road is here
        self.assertEqual(tiers.restore_held_once(st, ss.features(), "base"), ["s.scenes_on"])
        self.assertEqual(tiers.restore_held_once(st, ss.features(), "base"), [])


class PipelineBackTests(unittest.TestCase):
    """The split audit's C5: the derived triggers / rules / pending store ship in the Framework, Base starts them."""

    def test_the_framework_ships_the_pipeline(self):
        import sys
        sys.path.insert(0, str(HERE.parent / "tools" / "deploy"))
        try:
            import base_build
        finally:
            sys.path.remove(str(HERE.parent / "tools" / "deploy"))
        for m in ("expense_pipeline", "expense_rules", "expense_store", "expense_engine", "derived_triggers",
                  "trigger_actions", "trigger_engine", "trigger_runtime"):
            self.assertIn(f"companion.{m}", base_build.SHARED, m)
            self.assertNotIn(m, base_build.NEVER, m)

    def test_base_starts_with_the_rules(self):
        src = (HERE / "base_main.py").read_text(encoding="utf-8")
        self.assertIn('rules_path = data / "rules.json"', src)
        self.assertIn('store_path=data / "expenses.json"', src)
        self.assertNotIn("rules_path=None, store_path=None", src)
        self.assertTrue((HERE / "rules.example.json").is_file())


if __name__ == "__main__":
    unittest.main()
