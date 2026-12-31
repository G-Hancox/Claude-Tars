""" "Practice your turns" reaching him, and everything that has to stop it."""
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TARS_PRACTICE_FOLDER", tempfile.mkdtemp())
import tars_voice  # noqa: E402


class Doing:
    def __init__(self, on=False):
        self.on, self.calls = on, []
        self.still = types.SimpleNamespace(wait=lambda s: None)

    def active(self):
        return self.on

    def just_explored(self):
        return False

    def __getattr__(self, name):
        def f(*a, **k):
            self.calls.append(name)
            if name == "stop":
                self.on = False
            return "Going." if name == "start" else None
        return f


class CommandTests(unittest.TestCase):
    def voice(self, practicing=False, exploring=False):
        v = tars_voice.Voice.__new__(tars_voice.Voice)
        v.practice, v.explorer, v.walking = Doing(practicing), Doing(exploring), Doing()
        v.thread_hint = v.shutdown_asked = None
        v.clock, v.idle, v.tars = (lambda: 0.0), None, None
        v.current_persona = lambda: {"humor": 75}
        return v

    def test_start_and_stop(self):
        v = self.voice()
        self.assertEqual(v.local_command("TARS, practice your turns for 5 minutes")[0], "Going.")
        v = self.voice(practicing=True)
        self.assertEqual(v.local_command("Stop!")[0], "Stopping.")
        self.assertFalse(v.practice.on)

    def test_never_both_at_once(self):
        v = self.voice(exploring=True)
        self.assertIn("exploring", v.local_command("practice your turns")[0])
        v = self.voice(practicing=True)
        self.assertIn("practicing", v.local_command("go explore")[0])
        self.assertEqual(v.explorer.calls, [])
        v.from_robot = None
        self.assertIn("practicing", v.run_tool("explore", {})[0])

    def test_walking(self):
        v = self.voice()
        self.assertEqual(v.local_command("practice walking faster")[0], "Going.")
        self.assertEqual((v.walking.ways, v.practice.calls), (("fast",), []))
        v.walking.on = True
        for t in ("practice your turns", "walk fast", "practice walking"):
            self.assertIn("One thing at a time", v.local_command(t)[0])
        self.assertIn("practicing", v.local_command("go explore")[0])
        self.assertEqual(v.local_command("stop")[0], "Stopping.")
        self.assertFalse(v.walking.on)

    def test_the_other_robot_cant_send_him(self):
        v = self.voice()
        v.robot_said = lambda text: True
        v.local_command("practice your turns")
        self.assertEqual(v.practice.calls, [])

    def test_he_holds_still_while_he_answers(self):
        v = self.voice(practicing=True)
        v._answer = lambda text, how: v.practice.calls.append("answer") or "ok"
        v._handle("how is it going", "chat")
        self.assertEqual(v.practice.calls, ["pause", "answer", "resume"])

    def test_interrupt_stops_it(self):
        v = self.voice(practicing=True)
        v.hush()
        self.assertFalse(v.practice.on)


if __name__ == "__main__":
    unittest.main()
