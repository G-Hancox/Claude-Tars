import datetime as dt
import os
import tempfile
import unittest

import tars_lessons as L


class LessonsTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        L.PATH, L.STATE, L.FOLDER = os.path.join(d, "lessons.md"), os.path.join(d, "s.json"), d
        self.d = d

    def test_add_drop_prompt(self):
        self.assertEqual(L.for_prompt(), "")
        L.add("Short answers when he's in the shop.")
        self.assertEqual(L.add("short answers when he's in the shop."), "Already in your lessons.")
        L.add("He laughs at the deadpan ones.")
        self.assertIn("deadpan", L.for_prompt())
        L.drop("deadpan")
        self.assertEqual(L.lessons(), ["Short answers when he's in the shop."])

    def test_nightly_review(self):
        t = os.path.join(self.d, "t.txt")
        with open(t, "w") as f:
            f.write("10:00:00  G (voice): tell me a joke\n10:00:05  TARS: A long joke.\n"
                    "10:00:20  G (voice): too long lol\n")
        L.add("Old lesson.")
        asked = []

        def ask(prompt):
            asked.append(prompt)
            return "LESSONS:\n- Old lesson.\n- Jokes in one line.\nCHANGED: keep jokes short", None
        now = dt.datetime(2026, 12, 21, 3, 0)
        self.assertEqual(L.review(ask, now, transcript_path=t, log=lambda *a: None), "keep jokes short")
        self.assertIn("too long lol", asked[0])
        self.assertEqual(L.lessons(), ["Old lesson.", "Jokes in one line."])
        self.assertIsNone(L.review(ask, now, transcript_path=t, log=lambda *a: None))   # once a night

    def test_bad_review_keeps_the_old(self):
        t = os.path.join(self.d, "t.txt")
        with open(t, "w") as f:
            f.write("10:00:00  G (chat): hi\n")
        for i in range(10):
            L.add(f"Lesson {i}.")
        L.review(lambda p: ("LESSONS:\n- Only one.\nCHANGED: x", None), dt.datetime(2026, 12, 22, 3, 0),
                 transcript_path=t, log=lambda *a: None)
        self.assertEqual(len(L.lessons()), 10)


if __name__ == "__main__":
    unittest.main()


class ScriptTests(unittest.TestCase):
    def test_a_fixed_script_is_not_a_lesson(self):
        import tars_lessons
        self.assertTrue(tars_lessons.scripted('When humor level is 75%, end the response with a "knock knock" joke.'))
        self.assertTrue(tars_lessons.scripted("Always tell a joke after answering."))
        self.assertFalse(tars_lessons.scripted("G enjoys playing joke games, like knock-knock."))
        self.assertFalse(tars_lessons.scripted("Always look when G asks what I am doing."))
