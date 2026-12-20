"""Idle moments: the random timer, the guards, one choice at a time, the log and test mode."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_memory  # noqa: E402
_MEM = tempfile.mkdtemp()
tars_memory.PATH = os.path.join(_MEM, "memory.md")     # never touch the real notes
tars_memory.DIARY = os.path.join(_MEM, "diary.md")
import tars_idle  # noqa: E402
import tars_transcript  # noqa: E402
tars_transcript.FOLDER = os.path.join(_MEM, "transcripts")   # never the real transcripts
from tars_idle import Idle, parse_choice, in_quiet_hours  # noqa: E402
from tars_voice import Voice  # noqa: E402


class FakeTars:
    url = "http://fake:8080"

    def __init__(self):
        self.p = {"mode": "tars", "honesty": 90, "humor": 75}
        self.st = {"busy": False, "unused_for_s": 99999, "display": True}
        self.said, self.shown, self.notes = [], [], []

    def status(self):
        return dict(self.st)

    woken = 0

    def wake(self):
        self.woken += 1
        self.st["asleep"] = False

    def persona(self, **changes):
        self.p.update(changes)
        return dict(self.p)

    def say(self, text, emotion=None):
        self.said.append(text)

    def show(self, text, seconds=15):
        self.shown.append(text)

    def note(self, who, text, kind="note"):
        self.notes.append((who, text, kind))

    def stop(self):
        pass


class FakeClaude:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        reply = self.replies.pop(0)
        if isinstance(reply, dict):
            reply = json.dumps({"type": "result", "session_id": "x", "is_error": False, **reply})
        return subprocess.CompletedProcess(cmd, 0, stdout=reply, stderr="")


def answer(choice, text="", why="it felt right"):
    return {"result": f"Some thinking first.\nCHOICE: {choice}\nTEXT: {text}\nWHY: {why}"}


class Now:
    def __init__(self, when):
        self.t = when

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        tars_idle.FOLDER = self.folder
        self.now = Now(dt.datetime(2026, 12, 16, 14, 0))
        self.tars = FakeTars()
        self.rolls = []

    def rand(self, lo, hi):
        self.rolls.append((lo, hi))
        return lo + (hi - lo) * 0.5

    def make(self, *replies, enabled=True, **settings):
        s = dict(tars_idle.DEFAULTS, enabled=enabled, **settings)
        tars_idle.save_settings(s)
        self.claude = FakeClaude(*replies)
        self.voice = Voice(self.tars, claude_cmd="claude", run=self.claude)
        self.idle = Idle(self.tars, self.voice, now=self.now, rand=self.rand)
        self.voice.idle = self.idle
        return self.idle

    def log(self):
        path = os.path.join(self.folder, "idle-log.txt")
        return open(path, encoding="utf-8").read().splitlines() if os.path.exists(path) else []

    def fire(self, idle, last_voice=None):
        """Start the timer, then jump past it and tick."""
        idle.tick(last_voice)
        self.now.t = idle.next_at + dt.timedelta(seconds=1)
        return idle.tick(last_voice)


class TimerTests(Base):
    def test_on_by_default_and_writes_a_settings_file(self):
        idle = Idle(self.tars, Voice(self.tars, claude_cmd="claude", run=FakeClaude()),
                    now=self.now, rand=self.rand)
        self.assertTrue(idle.settings["enabled"])
        self.assertTrue(json.load(open(os.path.join(self.folder, "idle.json")))["enabled"])
        self.assertIsNone(idle.tick())          # first tick just starts the random timer
        self.assertIsNotNone(idle.next_at)

    def test_each_wait_is_random_between_min_and_max(self):
        import random
        idle = self.make(answer("nothing"), answer("nothing"), answer("nothing"))
        idle.rand = random.Random(7).uniform
        waits = []
        idle.tick()
        for _ in range(3):
            start = self.now.t
            waits.append((idle.next_at - start).total_seconds() / 60)
            self.now.t = idle.next_at + dt.timedelta(seconds=1)
            idle.tick()
        self.assertTrue(all(45 <= w <= 180 for w in waits), waits)
        self.assertEqual(len(set(round(w, 3) for w in waits)), 3)   # a new wait every time

    def test_wait_limits_come_from_the_settings(self):
        idle = self.make(enabled=True, min_minutes=5, max_minutes=7)
        idle.tick()
        self.assertEqual(self.rolls[-1], (5, 7))

    def test_quiet_hours_push_it_to_the_morning(self):
        idle = self.make(answer("say", "hi"))
        idle.tick()
        self.now.t = dt.datetime(2026, 12, 16, 22, 30)
        self.assertIsNone(idle.tick())
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(idle.next_at.date(), dt.date(2026, 12, 17))
        self.assertGreaterEqual(idle.next_at.time(), dt.time(8, 0))
        self.assertTrue(in_quiet_hours(dt.datetime(2026, 1, 1, 3, 0), idle.settings))
        self.assertFalse(in_quiet_hours(dt.datetime(2026, 1, 1, 8, 0), idle.settings))

    def test_daily_cap(self):
        idle = self.make(answer("say", "hi"), max_per_day=2)
        with open(os.path.join(self.folder, "idle-log.txt"), "w") as f:
            f.write("2026-12-16 09:00 | nothing | why: quiet\n2026-12-16 11:00 | said: hello | why: x\n"
                    "2026-12-16 12:00 | skipped: Claude usage limit reached | why: limit\n"
                    "2026-12-15 12:00 | nothing | why: yesterday\n")
        self.assertIsNone(self.fire(idle))
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(idle.next_at.date(), dt.date(2026, 12, 17))


class GuardTests(Base):
    def test_never_interrupts_a_busy_tars(self):
        idle = self.make(answer("say", "hi"))
        self.tars.st["busy"] = True
        self.assertIsNone(self.fire(idle))
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(self.rolls[-1], tars_idle.RETRY_MINUTES)   # looks again in 10-20 min

    def test_dozing_doesnt_stop_a_moment_and_he_wakes_to_speak(self):
        idle = self.make(answer("say", "hi"))
        self.tars.st["asleep"] = True
        self.assertEqual(self.fire(idle), "say")
        self.assertEqual(self.tars.woken, 1)

    def test_skips_if_someone_used_him_recently(self):
        idle = self.make(answer("say", "hi"))
        self.tars.st["unused_for_s"] = 120
        self.assertIsNone(self.fire(idle))
        self.tars.st["unused_for_s"] = 9999
        self.assertIsNone(self.fire(idle, last_voice=300))          # talked to him 5 min ago
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(self.fire(idle, last_voice=900), "say")   # 15 min: fine

    def test_drops_the_choice_if_someone_started_using_him_meanwhile(self):
        idle = self.make(answer("say", "hello there"))
        idle.tick()
        self.now.t = idle.next_at + dt.timedelta(seconds=1)

        def claude_then_busy(cmd, **kw):
            self.tars.st["busy"] = True          # "Hey TARS" while Claude was thinking
            return FakeClaude(answer("say", "hello there"))(cmd, **kw)
        self.voice.run = claude_then_busy
        self.assertEqual(idle.tick(), "dropped")
        self.assertEqual(self.tars.said, [])
        self.assertIn("dropped say: hello there", self.log()[-1])


class MomentTests(Base):
    def test_say_show_or_nothing_one_thing_only(self):
        idle = self.make(answer("say", "The workshop's quiet."),
                         answer("show", "12:04"),
                         answer("nothing", "", "Nothing needed saying."))
        self.assertEqual(self.fire(idle), "say")
        self.assertEqual(self.fire(idle), "show")
        self.assertEqual(self.fire(idle), "nothing")
        self.assertEqual(self.tars.said, ["The workshop's quiet."])
        self.assertEqual(self.tars.shown, ["12:04"])
        log = self.log()
        self.assertEqual(len(log), 3)
        self.assertIn("| said: The workshop's quiet. | why: it felt right", log[0])
        self.assertIn("| showed: 12:04 |", log[1])
        self.assertRegex(log[2], r"^\d{4}-\d\d-\d\d \d\d:\d\d \| nothing \| why: Nothing needed saying\.( \| claude)?$")
        # and each one, with its why, in the transcript
        self.assertEqual(self.tars.notes[2], ("TARS", "nothing (why: Nothing needed saying.)", "idle"))

    def test_claude_gets_a_look_and_his_memory_but_no_other_tools(self):
        idle = self.make(answer("nothing"))
        self.fire(idle)
        cmd, kw = self.claude.calls[0]
        allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
        denied = cmd[cmd.index("--disallowedTools") + 1].split(",")
        self.assertIn("mcp__tars__look", allowed)
        self.assertIn("mcp__tars__diary", allowed)          # he can keep what he notices
        for tool in ("mcp__tars__move", "mcp__tars__say", "mcp__tars__show", "Bash", "WebSearch"):
            self.assertNotIn(tool, allowed)
        for tool in ("mcp__tars__move", "mcp__tars__say", "mcp__tars__show", "Bash", "WebSearch"):
            self.assertIn(tool, denied)
        self.assertEqual(kw["env"]["TARS_IDLE"], "1")         # his own look doesn't count as "use"
        self.assertIn("--max-turns", cmd)

    def test_prompt_is_open_and_has_time_mode_and_recent_notes(self):
        idle = self.make(answer("nothing"), answer("nothing"))
        with open(os.path.join(self.folder, "idle-log.txt"), "w") as f:
            f.write("2026-12-16 10:05 | said: Morning. | why: first light\n")
        self.fire(idle)
        cmd, _ = self.claude.calls[0]
        prompt, system = cmd[cmd.index("-p") + 1], cmd[cmd.index("--append-system-prompt") + 1]
        self.assertIn("Wednesday", prompt)
        self.assertIn("afternoon", prompt)
        self.assertIn("Doing nothing is a real choice", prompt)
        self.assertIn("said: Morning. | why: first light", prompt)
        self.assertIn("playing TARS", system)                   # his current mode
        self.tars.p["mode"] = "claude"
        self.fire(idle)
        system = self.claude.calls[1][0][self.claude.calls[1][0].index("--append-system-prompt") + 1]
        self.assertIn("speaking as yourself", system)

    def test_no_screen_means_no_show_option(self):
        idle = self.make(answer("nothing"))
        self.tars.st["display"] = False
        self.fire(idle)
        prompt = self.claude.calls[0][0][self.claude.calls[0][0].index("-p") + 1]
        self.assertIn("CHOICE: say, ask or nothing", prompt)
        self.assertNotIn("put something on your screen", prompt)

    def test_usage_limit_is_logged_and_skipped(self):
        idle = self.make({"is_error": True, "result": "Claude usage limit reached. Your limit will reset at 5pm."})
        self.assertEqual(self.fire(idle), "limit")
        self.assertEqual(self.tars.said, [])
        self.assertIn("skipped: Claude usage limit reached", self.log()[-1])
        self.assertEqual(idle.done_today(), 0)                   # doesn't count toward the 6
        self.assertGreaterEqual((idle.next_at - self.now.t).total_seconds(), 120 * 60)

    def test_no_photos_are_kept(self):
        idle = self.make(answer("say", "hi"))
        self.fire(idle)
        self.assertEqual(sorted(os.listdir(self.folder)), ["idle-log.txt", "idle-state.json", "idle.json"])

    def test_test_mode_ignores_switch_quiet_hours_cap_and_recent_use_but_not_busy(self):
        idle = self.make(answer("say", "Testing."), enabled=False, max_per_day=0)
        self.now.t = dt.datetime(2026, 12, 16, 23, 30)
        self.tars.st["unused_for_s"] = 5
        self.assertEqual(idle.run_once(test=True), "say")
        self.assertTrue(self.log()[-1].endswith("| test"))
        self.tars.st["busy"] = True
        self.assertEqual(idle.run_once(test=True), "dropped")
        self.assertEqual(len(self.claude.calls), 1)


class VoiceCommandTests(Base):
    def test_on_and_off_by_voice(self):
        idle = self.make(enabled=False)
        self.assertEqual(self.voice.handle("Hey TARS, idle moments on.")[0], "Idle moments on.")
        self.assertTrue(json.load(open(os.path.join(self.folder, "idle.json")))["enabled"])
        self.assertIsNotNone(idle.next_at)
        self.assertEqual(self.voice.handle("turn off idle moments")[0], "Idle moments off.")
        self.assertFalse(tars_idle.load_settings()["enabled"])
        self.assertEqual(self.voice.handle("Idol moments on")[0], "Idle moments on.")  # Whisper's spelling
        self.assertEqual(self.claude.calls, [])                   # handled without asking Claude


class ParseTests(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual(parse_choice("CHOICE: say\nTEXT: Hello.\nWHY: because"), ("say", "Hello.", "because"))
        self.assertEqual(parse_choice("**CHOICE:** Show\n**TEXT:** 42\n**WHY:** neat"), ("show", "42", "neat"))
        self.assertEqual(parse_choice("CHOICE: nothing\nTEXT:\nWHY: calm")[0], "nothing")
        self.assertEqual(parse_choice("CHOICE: say\nTEXT:\nWHY: oops")[0], "nothing")    # nothing to say
        self.assertEqual(parse_choice("I'd rather not answer in that format.")[0], "nothing")


if __name__ == "__main__":
    unittest.main()


class AskTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        os.environ["TARS_WONDER_FILE"] = os.path.join(self.dir, "wonders.json")

    def tearDown(self):
        os.environ.pop("TARS_WONDER_FILE", None)

    def test_ask_is_a_choice(self):
        self.assertEqual(tars_idle.parse_choice("CHOICE: ask\nTEXT: What's the grey box?\nWHY: new"),
                         ("ask", "What's the grey box?", "new"))


class NoticedChangeTests(unittest.TestCase):
    def test_a_new_change_brings_the_moment_forward_once(self):
        t = FakeTars()
        idle = tars_idle.Idle(t, voice=None, now=lambda: dt.datetime(2026, 12, 17, 14, 0))
        t.st["change"] = {"changes": 3, "score": 0.4}
        now = dt.datetime(2026, 12, 17, 14, 0)
        self.assertFalse(idle.noticed_change(now))          # first sight of the count: baseline
        t.st["change"] = {"changes": 4, "score": 0.4}
        self.assertTrue(idle.noticed_change(now))
        self.assertFalse(idle.noticed_change(now))          # same change: only once
        idle.last_moment_at = now
        t.st["change"] = {"changes": 5, "score": 0.5}
        self.assertFalse(idle.noticed_change(now + dt.timedelta(minutes=5)))   # too soon after a moment


    def test_a_change_doesnt_reshuffle_tomorrow_once_todays_are_used_up(self):
        t = FakeTars()
        now = dt.datetime(2026, 12, 17, 14, 0)
        idle = tars_idle.Idle(t, voice=None, now=lambda: now)
        idle.was_enabled = True
        idle.settings = dict(tars_idle.DEFAULTS)
        tomorrow = dt.datetime(2026, 12, 18, 9, 30)
        idle.next_at = tomorrow
        idle.done_today = lambda: 99                       # today's moments all used
        idle.noticed_change = lambda when: self.fail("shouldn't even look for changes")
        orig = tars_idle.load_settings
        tars_idle.load_settings = lambda: dict(tars_idle.DEFAULTS)
        try:
            for _ in range(3):
                self.assertIsNone(idle.tick())
        finally:
            tars_idle.load_settings = orig
        self.assertEqual(idle.next_at, tomorrow)            # left alone, not re-rolled


class OwnMindTests(Base):
    """Idle moments run on his own (free) mind when it's up, with looking and memory tools."""

    def own_mind(self, *replies, **settings):
        import tars_local
        idle = self.make(answer("nothing"), **settings)       # one Claude answer in reserve
        self.ollama = list(replies)
        self.bodies = []

        def post(path, body, timeout):
            self.bodies.append(body)
            r = self.ollama.pop(0)
            return {"message": {"role": "assistant", "content": "", **r} if isinstance(r, dict)
                    else {"role": "assistant", "content": r}}
        os.environ["TARS_LOCAL_BRAIN"] = "1"
        self.addCleanup(os.environ.__setitem__, "TARS_LOCAL_BRAIN", "0")
        self.voice.local = tars_local.Local(post=post)
        import tars_local_tools
        real = tars_local_tools.run
        self.ran = []
        tars_local_tools.run = lambda n, a, url=None, idle=False: (
            self.ran.append((n, idle)) or ("Standing.", ["UElD"] if n == "look" else []))
        self.addCleanup(setattr, tars_local_tools, "run", real)
        return idle

    def test_a_change_is_looked_at_by_his_own_mind_not_claude(self):
        idle = self.own_mind({"tool_calls": [{"function": {"name": "look", "arguments": {}}}]},
                             "CHOICE: say\nTEXT: The printer's moved on a layer.\nWHY: saw it")
        self.assertEqual(idle.run_once(reason="change"), "say")
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(self.ran, [("look", True)])                 # an idle look, not "use"
        tools = {t["function"]["name"] for t in self.bodies[0]["tools"]}
        self.assertIn("look", tools)
        self.assertFalse(tools & {"show", "levels", "personality", "play_sound"})
        self.assertIn("Look at what changed", self.bodies[0]["messages"][-1]["content"])
        self.assertNotIn("| claude", self.log()[-1])

    def test_every_moment_starts_with_a_fresh_picture(self):
        idle = self.own_mind("CHOICE: say\nTEXT: I see the printer's still at it.\nWHY: saw it")
        self.tars.snapshot = lambda: b"JPEGDATA"
        self.assertEqual(idle.run_once(), "say")                 # he saw it, so he may say so
        first = self.bodies[0]["messages"][1]
        self.assertEqual(first["images"], ["SlBFR0RBVEE="])
        self.assertIn("taken just now, is attached", first["content"])
        self.assertIn("Decide from what you sense now", first["content"])
        self.assertEqual(self.tars.said, ["I see the printer's still at it."])

    def test_describing_a_view_without_looking_does_nothing(self):
        idle = self.own_mind("CHOICE: say\nTEXT: I see G at his desk.\nWHY: hello")
        self.assertEqual(idle.run_once(), "nothing")
        self.assertEqual(self.tars.said, [])
        self.assertIn("without looking", self.log()[-1])

    def test_more_often_while_his_own_mind_is_up(self):
        idle = self.own_mind()
        s = idle.effective(tars_idle.load_settings())
        self.assertEqual((s["min_minutes"], s["max_minutes"], s["max_per_day"]), (20, 90, 24))
        self.assertEqual(s["claude_max_per_day"], 8)
        os.environ["TARS_LOCAL_BRAIN"] = "0"
        s = idle.effective(tars_idle.load_settings())
        self.assertEqual((s["min_minutes"], s["max_per_day"]), (45, 8))

    def test_claudes_share_is_capped_when_his_own_mind_fails(self):
        idle = self.own_mind("no choice line here", max_per_day=0)
        idle.settings = idle.effective(tars_idle.load_settings())
        self.assertEqual(idle.run_once(), "dropped")
        self.assertEqual(self.claude.calls, [])
        self.assertIn("Claude's share", self.log()[-1])


class ScheduleSurvivesRestartTests(unittest.TestCase):
    def test_a_restart_doesnt_start_the_wait_over(self):
        import tempfile
        old = tars_idle.FOLDER
        tars_idle.FOLDER = tempfile.mkdtemp()
        try:
            now = [dt.datetime(2026, 12, 18, 9, 0)]
            a = tars_idle.Idle(FakeTars(), voice=None, now=lambda: now[0])
            a.next_at = dt.datetime(2026, 12, 18, 9, 40)
            b = tars_idle.Idle(FakeTars(), voice=None, now=lambda: now[0])   # brain restarted
            self.assertEqual(b.resume_schedule(), dt.datetime(2026, 12, 18, 9, 40))
            now[0] = dt.datetime(2026, 12, 18, 10, 30)                        # came due while down
            c = tars_idle.Idle(FakeTars(), voice=None, now=lambda: now[0])
            due = c.resume_schedule()
            self.assertTrue(now[0] < due <= now[0] + dt.timedelta(minutes=10))
        finally:
            tars_idle.FOLDER = old
