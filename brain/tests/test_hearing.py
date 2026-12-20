import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_hearing  # noqa: E402


class HearingTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        tars_hearing.FILE = os.path.join(d, "hearing.json")
        tars_hearing.CORRECTIONS = os.path.join(d, "hearing-corrections.jsonl")

    def test_a_fix_is_applied_from_then_on(self):
        self.assertIn("I'll hear it right", tars_hearing.add_fix("jemma", "Gemma"))
        self.assertEqual(tars_hearing.apply_fixes("is Jemma answering?"), "is Gemma answering?")
        self.assertEqual(tars_hearing.apply_fixes("dilemma"), "dilemma")      # whole words only
        self.assertIn("Gemma", tars_hearing.vocabulary())

    def test_longer_fixes_win_and_newer_replace_older(self):
        tars_hearing.add_fix("tanger", "change")
        tars_hearing.add_fix("tanger the", "change the")
        tars_hearing.add_fix("Tanger", "set")
        self.assertEqual(tars_hearing.apply_fixes("tanger the neutral speed"), "change the neutral speed")
        self.assertEqual(tars_hearing.fixes()["Tanger"], "set")
        self.assertNotIn("tanger", tars_hearing.fixes())

    def test_a_corrected_line_teaches_just_the_changed_words(self):
        made = tars_hearing.learn_from_correction("Tanger the neutral speed to 140%",
                                                  "change the neutral speed to 140%")
        self.assertEqual(made, [("Tanger", "change")])
        self.assertEqual(tars_hearing.apply_fixes("tanger it"), "change it")
        made = tars_hearing.learn_from_correction("Can we do a self-cake, please?",
                                                  "Can we do a self-check, please?")
        self.assertEqual(made, [("cake", "check")])

    def test_common_words_and_whole_new_sentences_are_kept_but_not_learned(self):
        self.assertEqual(tars_hearing.learn_from_correction("is it on", "is Gemma on"), [])
        self.assertEqual(tars_hearing.apply_fixes("is it on"), "is it on")       # "it" left alone
        self.assertEqual(tars_hearing.learn_from_correction("what time is it", "play the tesseract sound"), [])
        lines = open(tars_hearing.CORRECTIONS, encoding="utf-8").read().splitlines()
        self.assertEqual(len(lines), 2)                                           # both pairs kept

    def test_bad_fixes_are_refused(self):
        for heard, meant in (("", "x"), ("same", "same"), ("x" * 90, "y")):
            with self.assertRaises(ValueError):
                tars_hearing.add_fix(heard, meant)


if __name__ == "__main__":
    unittest.main()
