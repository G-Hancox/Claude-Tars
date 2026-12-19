import os
import tempfile
import unittest

os.environ["TARS_VOICES_FILE"] = os.path.join(tempfile.mkdtemp(), "voices.json")
import tars_voices  # noqa: E402


class VoicesTests(unittest.TestCase):
    def test_choose_reset_and_words(self):
        self.assertIsNone(tars_voices.get("fillers"))
        self.assertIn("joy", tars_voices.set_voice("filler words", "excited"))
        self.assertEqual(tars_voices.get("fillers"), "joy")
        self.assertIn("Unknown voice", tars_voices.set_voice("fillers", "sleepy"))
        self.assertIn("Unknown part", tars_voices.set_voice("legs", "joy"))
        tars_voices.set_voice("fillers", "normal")
        self.assertIsNone(tars_voices.get("fillers"))
        self.assertIn("fillers", tars_voices.describe())


if __name__ == "__main__":
    unittest.main()
