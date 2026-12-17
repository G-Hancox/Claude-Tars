"""The nightly memory tidy: when it runs, what it keeps, and that nothing is lost."""
import datetime as dt
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_memory  # noqa: E402
import tars_dream  # noqa: E402
from tars_dream import Dreamer, parse, dream_night  # noqa: E402


class Now:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class DreamTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        tars_memory.FOLDER = d
        tars_memory.PATH = os.path.join(d, "memory.md")
        tars_memory.DIARY = os.path.join(d, "diary.md")
        tars_memory.remember("Workshop explored; hallway not yet", today=dt.date(2026, 12, 1))
        tars_memory.remember("Speaker due Thursday", today=dt.date(2026, 12, 2))
        tars_memory.remember("Speaker arrived and works", today=dt.date(2026, 12, 17))
        tars_memory.diary_add("Tested the camera with G. It works.", now=dt.datetime(2026, 12, 1, 10, 0))
        tars_memory.diary_add("Printed the hulls. One support snapped.", now=dt.datetime(2026, 12, 2, 9, 0))
        tars_memory.diary_add("Heard my own voice for the first time.", now=dt.datetime(2026, 12, 17, 9, 0))
        self.now = Now(dt.datetime(2026, 12, 18, 3, 5))
        self.calls = []

    def tidy(self, reply):
        def ask(prompt):
            self.calls.append(prompt)
            return reply, None
        return Dreamer(ask, now=self.now, log=lambda m: None)

    GOOD = ("NOTES:\n- 2026-12-01: Workshop explored; hallway not yet\n"
            "- 2026-12-17: Speaker arrived and works\n"
            "DIARY:\n- 2026-12-01: Camera tested and working; hulls printed after a snapped support.\n"
            "- 2026-12-17 09:00: Heard my own voice for the first time.\n"
            "TIDIED: Merged the speaker notes and boiled the first week down to a line.")

    def test_tidies_and_says_so(self):
        d = self.tidy(self.GOOD)
        self.assertTrue(d.due())
        self.assertEqual(d.tick(), "Merged the speaker notes and boiled the first week down to a line.")
        notes = tars_memory.notes()
        self.assertEqual(len(notes), 2)
        self.assertFalse(any("due Thursday" in n for n in notes))
        diary = tars_memory.diary_all()
        self.assertIn("2026-12-17 09:00: Heard my own voice for the first time.", diary)
        self.assertTrue(diary[-1].endswith("Tidied my memory overnight: Merged the speaker notes and "
                                           "boiled the first week down to a line."))
        prompt = self.calls[0]
        self.assertIn("on or after 2026-12-11", prompt)
        self.assertIn("Printed the hulls", prompt)

    def test_nothing_is_lost_raw_diary_archived_and_notebook_backed_up(self):
        self.tidy(self.GOOD).dream()
        archive = os.path.join(tars_memory.FOLDER, "diary-archive", "2026-12.md")
        with open(archive, encoding="utf-8") as f:
            raw = f.read()
        self.assertIn("One support snapped.", raw)               # the detail survives in the archive
        backup = os.path.join(tars_memory.FOLDER, "backups", "memory-2026-12-18.md")
        with open(backup, encoding="utf-8") as f:
            self.assertIn("Speaker due Thursday", f.read())

    def test_once_a_night_and_only_with_something_new(self):
        d = self.tidy(self.GOOD)
        d.tick()
        self.assertFalse(d.due())                                # done for tonight
        self.now.t = dt.datetime(2026, 12, 19, 3, 5)
        self.assertFalse(d.due())                                # next night, but nothing new
        tars_memory.diary_add("Walked to the door.", now=dt.datetime(2026, 12, 19, 8, 0))
        self.assertTrue(d.due())

    def test_before_3_am_belongs_to_the_night_before(self):
        self.assertEqual(dream_night(dt.datetime(2026, 12, 18, 2, 59)), "2026-12-17")
        self.assertEqual(dream_night(dt.datetime(2026, 12, 18, 3, 0)), "2026-12-18")

    def test_missed_night_is_caught_up_later(self):
        self.now.t = dt.datetime(2026, 12, 18, 18, 0)            # PC was off at 3 AM
        self.assertTrue(self.tidy(self.GOOD).due())

    def test_refuses_a_tidy_that_loses_too_much(self):
        before_notes, before_diary = tars_memory.notes(), tars_memory.diary_all()
        bad_loss = "NOTES:\n- 2026-12-17: Speaker works\nDIARY:\n- 2026-12-17 09:00: Heard my own voice for the first time.\nTIDIED: x"
        for reply in (bad_loss.replace("- 2026-12-17: Speaker works\n", ""),          # all notes gone
                      self.GOOD.replace("- 2026-12-17 09:00: Heard my own voice for the first time.\n", ""),  # recent entry dropped
                      "Sorry, I'd rather not."):                                     # garbled
            tars_memory.PATH, tars_memory.DIARY = tars_memory.PATH, tars_memory.DIARY
            self.assertIsNone(self.tidy(reply).dream())
            self.assertEqual(tars_memory.notes(), before_notes)
            self.assertEqual(tars_memory.diary_all(), before_diary)

    def test_busy_waits(self):
        self.assertIsNone(self.tidy(self.GOOD).tick(busy=True))
        self.assertEqual(self.calls, [])

    def test_parse_rejects_undated_lines(self):
        with self.assertRaises(ValueError):
            parse("NOTES:\n- no date here\nDIARY:\n- 2026-12-01: x\nTIDIED: y")


if __name__ == "__main__":
    unittest.main()
