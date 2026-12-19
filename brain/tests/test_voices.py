import os
import tempfile
import unittest

os.environ["TARS_VOICES_FILE"] = os.path.join(tempfile.mkdtemp(), "voices.json")
import tars_voices  # noqa: E402


class VoicesTests(unittest.TestCase):
    def setUp(self):
        tars_voices.FILE = os.path.join(tempfile.mkdtemp(), "voices.json")   # fresh each test

    def test_choose_reset_and_words(self):
        self.assertIsNone(tars_voices.get("fillers"))
        self.assertIn("joy", tars_voices.set_voice("filler words", "excited"))
        self.assertEqual(tars_voices.get("fillers"), "joy")
        self.assertIn("Unknown voice", tars_voices.set_voice("fillers", "sleepy"))
        self.assertIn("Unknown part", tars_voices.set_voice("legs", "joy"))
        tars_voices.set_voice("fillers", "normal")
        self.assertIsNone(tars_voices.get("fillers"))
        self.assertIn("fillers", tars_voices.describe())

    def test_each_part_has_its_own_speed(self):
        self.assertIsNone(tars_voices.speed("fillers"))
        self.assertIn("130 percent", tars_voices.set_speed("filler words", 130))
        self.assertEqual(tars_voices.speed("fillers"), 130)
        self.assertIsNone(tars_voices.speed("replies"))
        self.assertIn("50-200", tars_voices.set_speed("replies", 300))
        tars_voices.set_voice("fillers", "excited")              # mood and speed live together
        self.assertEqual((tars_voices.get("fillers"), tars_voices.speed("fillers")), ("joy", 130))
        tars_voices.set_speed("fillers", 0)
        self.assertIsNone(tars_voices.speed("fillers"))


if __name__ == "__main__":
    unittest.main()
