import random
import tempfile
import unittest

from companion.cb_library import Library
from companion.test_cb_library import voiced

CHARS = (
    '"character_id","name","handle","gender","age","region","home","voice_description","personality","speech_notes","swearing","nsfw_ok","knows"\n'
    + "".join(f'"CB_{c}","{c}","{c}","M","40","any","Ohio","40.","x","x","1","0",""\n' for c in "ABCDE")
)
HEAD = '"asset_id","character_id","semantic_event","kind","text","requires","provides","response_probability","when","mood","nsfw"\n'
LINES = HEAD + (
    '"Q","CB_A","question.weather","question","How is the weather ahead?","","t.weather|i.ask|said","1","","calm","0"\n'
    '"A1","CB_B","answer.traffic","answer","Traffic is bad up there.","t.weather","t.traffic|i.answer|answered","1","","calm","0"\n'
    '"A2","CB_C","answer.weather","answer","Rain past the river.","t.weather","t.weather|i.answer|answered","1","","calm","0"\n'
    '"OFF","CB_D","answer.truck","answer","Got a vibration in my truck.","t.traffic","t.truck|i.answer|answered","1","","calm","0"\n'
)


class TopicTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Library(voiced(self.td.name, CHARS, LINES))

    def tearDown(self):
        self.td.cleanup()

    def test_chime_in_stays_on_the_opener_topic(self):
        rng = random.Random(4)
        seen = set()
        for _ in range(400):
            self.lib.recent.clear()
            ids = [l.asset_id for l in self.lib.compose({"moving"}, rng, max_turns=7, max_answers=4, p_more=1.0, chime_in=True)]
            seen |= set(ids)
            self.assertNotIn("OFF", ids)          # answers the side topic (traffic), not the question (weather)
        self.assertTrue({"Q", "A1", "A2"} <= seen)


if __name__ == "__main__":
    unittest.main()
