"""Filler words while Claude thinks: only when needed, in his mode, never twice in a row."""
import json
import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_memory  # noqa: E402
_MEM = tempfile.mkdtemp()
tars_memory.PATH = os.path.join(_MEM, "memory.md")
tars_memory.DIARY = os.path.join(_MEM, "diary.md")
import tars_fillers  # noqa: E402
tars_fillers.FILE = os.path.join(_MEM, "fillers.json")   # never touch his real lines
from tars_fillers import Fillers, LINES  # noqa: E402
from tars_voice import Voice  # noqa: E402


class FakeTimer:
    made = []

    def __init__(self, delay, fn, args=()):
        self.delay, self.fn, self.args, self.cancelled = delay, fn, args, False
        FakeTimer.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        if not self.cancelled:
            self.fn(*self.args)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def timers(delay):
    return [t for t in FakeTimer.made if t.delay == delay]


class FillerTests(unittest.TestCase):
    def setUp(self):
        FakeTimer.made = []
        self.said, self.clock = [], Clock()
        self.f = Fillers(self.said.append, timer=FakeTimer, now=self.clock, rand=random.Random(1))

    def test_a_long_wait_gets_worse(self):
        self.f.start({"mode": "tars", "humor": 30})
        kinds = [t.args[0] for t in sorted(FakeTimer.made, key=lambda t: t.delay)]
        self.assertEqual(kinds, ["wait", "long", "longer", "longest"])
        for t in sorted(FakeTimer.made, key=lambda t: t.delay):
            self.clock.t += 10
            t.fire()
        self.assertEqual(len(self.said), 4)
        self.assertIn(self.said[-1], tars_fillers.ROBOT_LINES["tars"]["longest"])

    def test_case_is_straight_to_the_point(self):
        real = tars_fillers.LINES
        tars_fillers.LINES = {"tars": tars_fillers.ROBOT_LINES["case"], "claude": tars_fillers.CLAUDE_LINES}
        try:
            f = Fillers(self.said.append, timer=FakeTimer, now=self.clock, rand=random.Random(1))
            f.persona = {"mode": "tars", "humor": 75}
            self.assertIn(f.pick("wait"), tars_fillers.ROBOT_LINES["case"]["wait"])   # short and plain
            self.assertEqual(f.pick("longer"), "Working on it.")
        finally:
            tars_fillers.LINES = real

    def test_quick_answers_get_no_filler(self):
        self.f.start({"mode": "tars", "humor": 75})
        self.f.stop()                                   # the answer came back fast
        for t in FakeTimer.made:
            t.fire()
        self.assertEqual(self.said, [])

    def test_slow_answers_get_one_then_a_second(self):
        self.f.start({"mode": "tars", "humor": 75})
        timers(tars_fillers.FIRST_AFTER_S)[0].fire()
        self.clock.t += 10
        timers(tars_fillers.SECOND_AFTER_S)[0].fire()
        self.assertEqual(len(self.said), 2)
        tars_lines = LINES["tars"]
        self.assertIn(self.said[0], tars_lines["wait"] + tars_lines["wait_dry"])
        self.assertIn(self.said[1], tars_lines["long"])

    def test_lines_fit_the_mode(self):
        self.f.start({"mode": "claude", "humor": 75})
        timers(tars_fillers.FIRST_AFTER_S)[0].fire()
        self.assertIn(self.said[0], LINES["claude"]["wait"])

    def test_dry_ones_only_with_humor_up(self):
        self.f.persona = {"mode": "tars", "humor": 20}
        dry_only = set(LINES["tars"]["wait_dry"]) - set(LINES["tars"]["wait"])
        picks = {self.f.pick("wait") for _ in range(200)}
        self.assertFalse(picks & dry_only)
        self.f.persona = {"mode": "tars", "humor": 90}
        picks = {self.f.pick("wait") for _ in range(200)}
        self.assertTrue(picks & dry_only)

    def test_never_the_same_line_twice_in_a_row(self):
        last = None
        for _ in range(50):
            self.f.start({"mode": "tars", "humor": 75})
            self.clock.t += 10
            line = timers(tars_fillers.FIRST_AFTER_S)[-1].fn("wait")
            self.assertNotEqual(line, last)
            last = line
            self.f.stop()

    def test_tool_lines_once_each_and_not_on_top_of_another(self):
        self.f.start({"mode": "tars", "humor": 75})
        self.f.tool("mcp__tars__look")
        self.f.tool("mcp__tars__look")                  # second look: nothing new to say
        self.clock.t += 1
        self.f.tool("WebSearch")                         # too soon after the last line
        self.clock.t += 5
        self.f.tool("mcp__tars__remember")               # quiet tools say nothing
        self.assertEqual(len(self.said), 1)
        self.assertIn(self.said[0], LINES["tars"]["look"])


class OwnLinesTests(unittest.TestCase):
    def setUp(self):
        tars_fillers.FILE = os.path.join(tempfile.mkdtemp(), "fillers.json")

    def test_starts_with_the_defaults_and_he_can_add_his_own(self):
        self.assertEqual(tars_fillers.lines(), LINES)
        tars_fillers.add("Consulting my circuits.", "wait", "tars")
        self.assertIn("Consulting my circuits.", tars_fillers.lines()["tars"]["wait"])
        self.assertIn("Consulting my circuits.", tars_fillers.describe())
        f = Fillers(lambda line: None, rand=random.Random(3))
        f.persona = {"mode": "tars", "humor": 20}
        self.assertIn("Consulting my circuits.", {f.pick("wait") for _ in range(300)})

    def test_he_can_retire_one_but_never_empty_a_pool(self):
        tars_fillers.drop("Stand by.")
        self.assertNotIn("Stand by.", tars_fillers.lines()["tars"]["wait"])
        for line in list(tars_fillers.lines()["tars"]["move"])[:-1]:
            tars_fillers.drop(line)
        with self.assertRaises(ValueError):
            tars_fillers.drop(tars_fillers.lines()["tars"]["move"][0])   # his last "move" line

    def test_keeps_them_short_and_sensible(self):
        for bad in (("x" * 80, "wait", "tars"), ("Hi.", "sing", "tars"), ("Hi.", "wait", "robot"), ("  ", "wait", "tars")):
            with self.assertRaises(ValueError):
                tars_fillers.add(*bad)
        with self.assertRaises(ValueError):
            tars_fillers.drop("Something he never said.")


class FakeTars:
    url = "http://fake:8080"

    def __init__(self):
        self.p = {"mode": "tars", "honesty": 90, "humor": 75}
        self.said = []

    def persona(self, **changes):
        self.p.update(changes)
        return dict(self.p)

    def say(self, text, emotion=None):
        self.said.append(text)

    def show(self, text, seconds=15):
        pass

    def stop(self):
        pass


class VoiceTests(unittest.TestCase):
    def test_says_what_hes_doing_then_answers(self):
        FakeTimer.made = []
        tars = FakeTars()

        def stream(cmd, cwd, env, timeout):
            self.assertIn("stream-json", cmd)
            yield json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "mcp__tars__look", "input": {}}]}})
            yield json.dumps({"type": "result", "is_error": False, "session_id": "s1",
                              "result": "Bench is clear. Printer's still going."})

        v = Voice(tars, claude_cmd="claude", run=lambda *a, **k: None, stream=stream,
                  fillers=None)
        v.fillers = Fillers(tars.say, timer=FakeTimer)
        reply, _ = v.handle("What do you see?")
        self.assertEqual(reply, "Bench is clear. Printer's still going.")
        self.assertIn(tars.said[0], LINES["tars"]["look"])          # "Taking a look." first
        self.assertEqual(tars.said[-1], reply)
        self.assertTrue(all(t.cancelled for t in FakeTimer.made))    # no filler after the answer

    def test_voice_program_says_hello_first(self):
        tars = FakeTars()

        def run(cmd, **kw):
            import subprocess
            self.assertIn("switched on", cmd[cmd.index("-p") + 1])
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(
                {"type": "result", "is_error": False, "session_id": "g1", "result": "Morning. Bench looks busy."}))
        v = Voice(tars, claude_cmd="claude", run=run)
        v.fillers = Fillers(tars.say, timer=FakeTimer)
        self.assertEqual(v.greet(), "Morning. Bench looks busy.")
        self.assertEqual(tars.said[-1], "Morning. Bench looks busy.")

    def test_hello_waits_for_him_to_come_back(self):
        from tars_client import TarsError
        tars = FakeTars()
        real_say, tries = tars.say, []

        def say(text, emotion=None):
            tries.append(text)
            if len(tries) < 3:
                raise TarsError("Can't reach TARS (restarting)")
            return real_say(text, emotion)
        tars.say = say
        v = Voice(tars, claude_cmd="claude", run=lambda *a, **k: None)
        slept = []
        v.say_when_back("Morning.", sleep=slept.append)
        self.assertEqual(len(tries), 3)
        self.assertEqual(len(slept), 2)
        tars.say = lambda *a, **k: (_ for _ in ()).throw(TarsError("still off"))
        with self.assertRaises(TarsError):
            v.say_when_back("Morning.", wait_s=10, every_s=5, sleep=lambda s: None)

    def test_long_prompts_go_in_through_stdin(self):
        # Windows caps a command line near 32,000 characters: the nightly review was failing
        tars = FakeTars()
        seen = {}

        def run(cmd, **kw):
            import subprocess
            seen["cmd"], seen["input"] = cmd, kw.get("input")
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(
                {"type": "result", "is_error": False, "result": "ok"}))
        v = Voice(tars, claude_cmd="claude", run=run)
        long = "x" * 40000
        self.assertEqual(v.claude_once(long, "sys"), ("ok", None))
        self.assertEqual(seen["input"], long)
        self.assertNotIn(long, seen["cmd"])
        self.assertLess(sum(len(c) for c in seen["cmd"]), 20000)
        v.claude_once("short question", "sys")
        self.assertIsNone(seen["input"])
        self.assertIn("short question", seen["cmd"])

    def test_local_commands_get_no_filler(self):
        FakeTimer.made = []
        tars = FakeTars()
        v = Voice(tars, claude_cmd="claude", run=lambda *a, **k: None)
        v.fillers = Fillers(tars.say, timer=FakeTimer)
        v.handle("stop")
        self.assertEqual(FakeTimer.made, [])


if __name__ == "__main__":
    unittest.main()


class FillerTimingTests(unittest.TestCase):
    def test_quick_answers_get_none_and_tars_can_turn_waiting_ones_off(self):
        import tars_fillers
        armed = []

        class T:
            def __init__(self, delay, fn, args=()):
                armed.append((delay, args[0]))
            def start(self):
                pass
            def cancel(self):
                pass
        f = tars_fillers.Fillers(lambda line: None, timer=T)
        f.start({"mode": "tars"})
        self.assertEqual(armed[0], (4.0, "wait"))          # not 2 s any more
        armed.clear()
        f.start({"mode": "tars"}, wait_after=0)
        self.assertEqual(armed, [])                        # none while only thinking
        said = []
        f.say = said.append
        f.tool("WebSearch")
        self.assertEqual(len(said), 1)                     # a search still gets its line
