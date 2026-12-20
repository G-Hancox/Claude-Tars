import datetime as dt
import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_backup  # noqa: E402


class FakePi:
    def _request(self, method, path, timeout=5):
        return {"/pronounce": {"hmm": "hum"}}.get(path, {})


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.out = tempfile.mkdtemp()
        for name, text in (("memory.md", "- cat is Pixel"), ("diary.md", "a day"), ("brain.log", "noise")):
            with open(os.path.join(self.data, name), "w") as f:
                f.write(text)
        os.makedirs(os.path.join(self.data, "transcripts"))
        with open(os.path.join(self.data, "transcripts", "2026-12-20.txt"), "w") as f:
            f.write("G: hi")
        os.makedirs(os.path.join(self.data, "sounds"))
        with open(os.path.join(self.data, "sounds", "big.mp3"), "wb") as f:
            f.write(b"x")

    def test_his_memory_goes_in_logs_and_sounds_dont(self):
        path = tars_backup.make(FakePi(), dt.datetime(2026, 12, 21, 3, 5), self.data, self.out)
        names = zipfile.ZipFile(path).namelist()
        self.assertIn("memory.md", names)
        self.assertIn(os.path.join("transcripts", "2026-12-20.txt"), names)
        self.assertNotIn("brain.log", names)
        self.assertFalse(any("sounds" in n for n in names))
        pi = json.loads(zipfile.ZipFile(path).read("pi-settings.json"))
        self.assertEqual(pi["pronounce"], {"hmm": "hum"})

    def test_only_the_last_14_are_kept(self):
        for d in range(20):
            tars_backup.make(None, dt.datetime(2026, 12, 1) + dt.timedelta(days=d), self.data, self.out)
        kept = sorted(os.listdir(self.out))
        self.assertEqual(len(kept), 14)
        self.assertEqual(kept[0], "tars-memory-2026-12-07.zip")

    def test_once_a_day_after_3am(self):
        now = [dt.datetime(2026, 12, 21, 2, 0)]
        real = tars_backup.target_folder
        tars_backup.target_folder = lambda: self.out
        self.addCleanup(setattr, tars_backup, "target_folder", real)
        n = tars_backup.Nightly(None, now=lambda: now[0], data=self.data, log=lambda *_: None)
        self.assertIsNone(n.tick())                         # before 3 AM
        now[0] = dt.datetime(2026, 12, 21, 3, 1)
        self.assertIsNone(n.tick(busy=True))                # mid-conversation: later
        self.assertTrue(n.tick())
        self.assertIsNone(n.tick())                         # once a day
        self.assertIn("2026-12-21", tars_backup.status(self.data))


if __name__ == "__main__":
    unittest.main()
