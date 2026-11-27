import random
import tempfile
import unittest

from companion.cb_library import Library
from companion.test_cb_library import voiced

CHARS = (
    '"character_id","name","handle","gender","age","region","home","voice_description","personality","speech_notes","swearing","nsfw_ok","knows"\n'
    '"CB_A","Ann","Two-Step","F","38","any","Illinois","38, Midwest.","x","x","1","0",""\n'
    '"CB_G","Gord","Maple","M","48","canada","Alberta","48, Alberta.","x","x","2","1",""\n'
)
HEAD = '"line_id","character_id","kind","fragment","text","when","provides","requires","response_probability","mood","nsfw","arc","note"\n'
LINES = HEAD + (
    '"L1","CB_A","statement","full","Quiet out here today.","","","","0.1","calm","0","",""\n'
    '"L2","CB_G","statement","full","Welcome to Alberta, eh.","canada","","","0.1","warm","0","",""\n'
    '"L3","CB_G","complaint","full","Some crude line.","","","","0.1","grumpy","1","",""\n'
    '"L4","CB_A","story","full","First week on the road.","","","","0.1","nervous","0","rookie:1",""\n'
    '"L5","CB_A","story","full","Second week, getting better.","","","","0.1","warm","0","rookie:2",""\n'
    '"L6","CB_A","statement","open","Hey westbound,","","","","0","calm","0","",""\n'
    '"L7","CB_A","statement","close","Y\'all be safe.","","","","0","calm","0","",""\n'
    '"L8","CB_A","statement","body","the lot\'s full at the next stop.","","","","0.1","calm","0","",""\n'
)


class V3Tests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Library(voiced(self.td.name, CHARS, LINES))

    def tearDown(self):
        self.td.cleanup()

    def ids(self, tags, n=300, seed=1):
        rng = random.Random(seed)
        return {l.asset_id for _ in range(n) for l in self.lib.compose(tags, rng)}

    def test_region_nsfw_fragments(self):
        self.lib.region = "texas"
        got = self.ids({"moving"})
        self.assertFalse(got & {"L2", "L3"})                  # Gord is only heard in Canada
        self.assertFalse(got & {"L6", "L7"})                  # fragments never alone
        self.lib.region = "canada"
        got = self.ids({"moving", "canada"})
        self.assertIn("L2", got)
        self.assertNotIn("L3", got)                           # NSFW off by default
        self.lib.allow_nsfw = True
        self.assertIn("L3", self.ids({"moving", "canada"}))

    def test_story_arcs_go_step_by_step(self):
        rng, order = random.Random(1), []
        for _ in range(400):
            order += [l.asset_id for l in self.lib.compose({"moving"}, rng) if l.arc]
        self.assertEqual(order[:2], ["L4", "L5"])            # step 1 first, then step 2, then the story is done
        self.assertEqual(len(order), 2)
        self.lib.arc_progress = {"rookie": 1}
        got = self.ids({"moving"})
        self.assertIn("L5", got)
        self.assertNotIn("L4", got)
        self.assertTrue(self.lib.arcs_changed or self.lib.arc_progress["rookie"] == 2)

    def test_opener_and_closer_around_a_body(self):
        from companion.cb_radio import CBRadio, render
        cb = CBRadio(rng=random.Random(4))
        cb.library = self.lib
        body = next(l for l in self.lib.lines if l.asset_id == "L8")
        seen = set()
        for i in range(40):
            p = cb._lines_pick([body], "statement")
            seen.add(p.turns[0].text)
            if p.turns[0].parts:
                self.assertTrue(render(p, random.Random(i))[0][:4] == b"RIFF")
        self.assertIn("Hey westbound, the lot's full at the next stop. Y'all be safe.", seen)
        self.assertIn("the lot's full at the next stop.", seen)


if __name__ == "__main__":
    unittest.main()
