import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_pilog  # noqa: E402
from tars_client import TarsError  # noqa: E402


class FakePi:
    def __init__(self):
        self.lines, self.started, self.up = [], 1.0, True

    def say(self, text):
        self.lines.append((len(self.lines) + 1, text))

    def restart(self):
        self.lines, self.started = [], self.started + 100

    def _request(self, method, path, timeout=5):
        if not self.up:
            raise TarsError("Can't reach TARS")
        after = int(path.split("after=")[1])
        return {"lines": [[i, t] for i, t in self.lines if i > after],
                "last": len(self.lines), "started": self.started}


class PiLogTests(unittest.TestCase):
    def setUp(self):
        self.pi = FakePi()
        self.t = [0.0]
        self.path = os.path.join(tempfile.mkdtemp(), "pi.log")
        self.log = tars_pilog.PiLog(self.pi, self.path, clock=lambda: self.t[0])

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read().splitlines()

    def tick(self):
        self.t[0] += tars_pilog.EVERY_S
        return self.log.tick()

    def test_new_lines_are_appended_once(self):
        self.pi.say("wake word heard")
        self.pi.say("! Traceback (most recent call last):")
        self.assertEqual(self.tick(), 2)
        self.assertEqual(self.tick(), 0)
        self.pi.say("said: hello")
        self.tick()
        self.assertEqual(self.read(), ["wake word heard", "! Traceback (most recent call last):", "said: hello"])

    def test_not_more_often_than_every_30_seconds(self):
        self.pi.say("a")
        self.tick()
        self.pi.say("b")
        self.assertEqual(self.log.tick(), 0)          # no time has passed

    def test_a_pi_restart_is_noted_and_followed(self):
        self.pi.say("before")
        self.tick()
        self.pi.restart()
        self.pi.say("after")
        self.tick()
        self.assertEqual(self.read(), ["before", "----- TARS (Pi) program restarted -----", "after"])

    def test_body_off_is_quiet(self):
        self.pi.up = False
        self.assertEqual(self.tick(), 0)
        self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__":
    unittest.main()
