"""The transcript: the Pi's lines copied into a daily file on the PC, plus PC-only events."""
import datetime as dt
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_transcript  # noqa: E402
from tars_client import TarsError  # noqa: E402
from tars_transcript_window import tail, who_of  # noqa: E402


class FakePi:
    def __init__(self):
        self.items, self.off = [], False

    def transcript(self, after=0, wait=0):
        if self.off:
            raise TarsError("can't reach TARS")
        latest = self.items[-1]["id"] if self.items else 0
        return [i for i in self.items if i["id"] > after], latest

    def say(self, text, kind="said"):
        n = (self.items[-1]["id"] if self.items else 0) + 1
        self.items.append({"id": n, "t": dt.datetime(2026, 12, 17, 14, 0, n).timestamp(),
                           "who": "TARS", "kind": kind, "text": text})


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        tars_transcript.FOLDER = tempfile.mkdtemp()

    def lines(self):
        return tail(tars_transcript.path_for(dt.date(2026, 12, 17)))

    def test_copies_new_lines_only_and_survives_him_switching_off(self):
        pi = FakePi()
        pi.say("Old line from before the brain started.")
        r = tars_transcript.Recorder(pi, sleep=lambda s: None)
        r.poll_once()                                    # catches up, copies nothing old
        pi.say("Stand by.")
        pi.say("Bench is clear.", "screen")
        self.assertEqual(r.poll_once(), 2)
        self.assertEqual(self.lines(), ["14:00:02  TARS: Stand by.",
                                        "14:00:03  TARS (screen): Bench is clear."])
        pi.off = True
        self.assertEqual(r.poll_once(), -1)
        pi.off = False
        pi.items = []                                    # the Pi restarted, counting from 1
        r.poll_once()
        pi.say("Back on.")
        r.poll_once()
        self.assertEqual(self.lines()[-1], "14:00:01  TARS: Back on.")

    def test_pc_events_and_labels(self):
        when = dt.datetime(2026, 12, 17, 3, 5, 0)
        tars_transcript.write("TARS", "Tidied my memory.", "dream", when)
        tars_transcript.write("G", "what do you see", "voice", when)
        tars_transcript.write("TARS", "nothing (why: quiet)", "idle", when)
        self.assertEqual(self.lines(), ["03:05:00  TARS (overnight): Tidied my memory.",
                                        "03:05:00  G (voice): what do you see",
                                        "03:05:00  TARS (idle moment): nothing (why: quiet)"])
        self.assertEqual([who_of(x) for x in self.lines()], ["TARS", "G", "TARS"])


if __name__ == "__main__":
    unittest.main()
