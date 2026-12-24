import json
import os
import tempfile
import unittest

import tars_builder as b


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class DoorTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.clock = Clock()
        self.notes = []
        self.door = b.Door(self.home, now=self.clock, notify=self.notes.append)
        self.door.reset()

    def put(self, name, data):
        path = os.path.join(b.folder(self.home), name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def answer(self, name):
        with open(os.path.join(b.folder(self.home), "outbox", name), encoding="utf-8") as f:
            return json.load(f)

    def test_closed_by_default_and_commands_refused(self):
        self.put("inbox/1.json", {"cmd": "status"})
        self.door.check(lambda c: {"ok": True})
        self.assertIn("closed", self.answer("1.json")["error"])

    def test_open_from_chat_notifies_and_runs(self):
        self.put("open-request.json", {"minutes": 30, "said": "you've got 30 minutes"})
        self.put("inbox/2.json", {"cmd": "status"})
        self.door.check(lambda c: {"ok": True, "ran": c["cmd"]})
        self.assertTrue(self.door.is_open())
        self.assertTrue(self.notes and "30 min" in self.notes[0])
        self.assertEqual(self.answer("2.json")["ran"], "status")
        self.assertTrue(any("status" in ln for ln in self.door.recent()))

    def test_shuts_by_itself_and_is_capped(self):
        self.assertEqual(self.door.open(500), b.MAX_MINUTES)
        self.clock.t += b.MAX_MINUTES * 60 + 1
        self.assertFalse(self.door.is_open())
        self.assertTrue(any("time's up" in ln for ln in self.door.recent()))

    def test_reset_shuts_and_clears_inbox(self):
        self.door.open(30)
        self.put("inbox/3.json", {"cmd": "status"})
        self.door.reset()
        self.assertFalse(self.door.is_open())
        self.assertEqual(os.listdir(os.path.join(b.folder(self.home), "inbox")), [])


class RunnerTests(unittest.TestCase):
    def test_set_only_allowed_settings(self):
        saved = {}
        run = b.make_runner(local_json=lambda *a, **k: {}, load_settings=lambda: {},
                            save_settings=saved.update)
        run({"cmd": "set", "key": "whisper_model", "value": "large-v3-turbo"})
        self.assertEqual(saved, {"whisper_model": "large-v3-turbo"})
        with self.assertRaises(ValueError):
            run({"cmd": "set", "key": "backup_folder", "value": "C:/"})

    def test_answered_skips_fillers(self):
        self.assertTrue(b.answered("10:00:00  CASE: Done.", "CASE"))
        self.assertFalse(b.answered("10:00:00  CASE (filler): Still on it.", "CASE"))


class BubbleTests(unittest.TestCase):
    def test_builder_lines_are_written_as_claude(self):
        import tars_transcript
        self.assertEqual(tars_transcript.from_builder(b.PREFIX + "Hi both."), "Hi both.")
        self.assertIsNone(tars_transcript.from_builder("Hi both."))
