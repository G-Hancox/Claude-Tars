"""The hands-free loop: local commands, persona prompts, and calling Claude Code."""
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
tars_memory.DIARY = os.path.join(_MEM, "diary.md")     # or the real diary
import tars_voice  # noqa: E402
from tars_voice import Voice, split_emotion, spoken  # noqa: E402


class FakeTars:
    url = "http://fake:8080"

    def __init__(self):
        self.p = {"mode": "claude", "honesty": 90, "humor": 75}
        self.said, self.shown, self.stopped, self.shutdowns = [], [], 0, 0

    def persona(self, **changes):
        self.p.update(changes)
        return dict(self.p)

    def stop(self):
        self.stopped += 1

    def shutdown(self):
        self.shutdowns += 1

    def say(self, text, emotion=None):
        self.said.append((text, emotion))

    def listen_again(self, seconds=8):
        self.__dict__.setdefault("follow_ups", []).append(seconds)

    def show(self, text, seconds=15):
        self.shown.append(text)


class FakeClaude:
    """Stands in for `claude -p ... --output-format json`."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return subprocess.CompletedProcess(cmd, 0, stdout=reply, stderr="")


def ok(result, session="s1"):
    return json.dumps({"type": "result", "is_error": False, "result": result, "session_id": session})


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class LocalCommandTests(unittest.TestCase):
    def setUp(self):
        self.tars = FakeTars()
        self.claude = FakeClaude([])
        self.v = Voice(self.tars, claude_cmd="claude", run=self.claude)

    def test_stop_is_instant_and_never_asks_claude(self):
        for phrase in ("Stop!", "hey tars stop", "Freeze."):
            self.v.handle(phrase)
        self.assertEqual(self.tars.stopped, 3)
        self.assertEqual(self.claude.calls, [])

    def test_mode_switching_survives_misheard_words(self):
        self.v.handle("Switch to TARS mode.")
        self.assertEqual(self.tars.p["mode"], "tars")
        self.assertEqual(self.tars.said[-1][0], "TARS mode, confirmed. Honesty, 90 percent. Humor, 75 percent.")
        self.v.handle("claude mode")
        self.assertEqual(self.tars.p["mode"], "claude")
        self.v.handle("Stars mode")          # common mishearing
        self.assertEqual(self.tars.p["mode"], "tars")
        self.v.handle("Cloud mode.")
        self.assertEqual(self.tars.p["mode"], "claude")
        self.assertEqual(self.claude.calls, [])

    def test_settings(self):
        self.v.handle("Set humor to 60 percent.")
        self.v.handle("honesty setting 95")
        self.assertEqual((self.tars.p["humor"], self.tars.p["honesty"]), (60, 95))
        self.assertEqual(self.tars.said[-1][0], "Honesty level, 95 percent. Confirmed.")
        self.v.handle("set humor to 250")
        self.assertEqual(self.tars.p["humor"], 60)
        self.assertIn("only goes up to 100", self.tars.said[-1][0])

    def test_play_a_sound_by_voice(self):
        import tars_sounds, tempfile, os, io, wave
        d = tempfile.mkdtemp()
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 1600)
        with open(os.path.join(d, "drumroll.wav"), "wb") as f:
            f.write(b.getvalue())
        old, tars_sounds.FOLDER = tars_sounds.FOLDER, d
        played = []
        self.tars.play = lambda wav, name: played.append(name)
        try:
            self.v.handle("Hey TARS, play the drumroll please")
            self.v.handle("play some music")          # no such sound: goes to Claude instead
        except IndexError:
            pass                                      # (FakeClaude has nothing scripted)
        finally:
            tars_sounds.FOLDER = old
        self.assertEqual(played, ["drumroll"])
        self.assertNotIn(("", None), self.tars.said)

    def test_speed_by_voice(self):
        lv = {"speed": 100}
        self.tars.levels = lambda **c: (lv.update(c), dict(lv))[1]
        self.v.handle("Set your speaking speed to 120 percent")
        self.assertEqual(self.tars.said[-1][0], "Speed, 120 percent. Confirmed.")
        self.v.handle("Talk a little slower please")
        self.assertEqual(lv["speed"], 110)
        self.v.handle("speak much faster")
        self.assertEqual(lv["speed"], 135)
        self.assertEqual(self.claude.calls, [])

    def test_keeps_listening_after_a_spoken_answer_only(self):
        self.tars.levels = lambda **c: dict(c)
        self.v.handle("volume 50", "typed")
        self.assertEqual(getattr(self.tars, "follow_ups", []), [])
        self.v.handle("volume 40", "voice")
        self.assertEqual(len(self.tars.follow_ups), 1)

    def test_volume_and_mic_by_voice(self):
        lv = {}
        self.tars.levels = lambda **c: (lv.update(c), dict(lv))[1]
        self.v.handle("Hey TARS, set your volume to 50%.")
        self.assertEqual(self.tars.said[-1][0], "Volume, 50 percent. Confirmed.")
        self.v.handle("Set your mic level to 90 percent.")
        self.assertEqual(self.tars.said[-1][0], "Mic level, 90 percent. Confirmed.")
        self.v.handle("mike 80")
        self.assertEqual(lv, {"volume": 50, "mic": 80})
        self.v.handle("volume 300")
        self.assertIn("only goes up to 100", self.tars.said[-1][0])
        self.assertEqual(self.claude.calls, [])

    def test_ordinary_questions_go_to_claude(self):
        self.claude.replies.append(ok("It's a workbench."))
        self.v.handle("What do you see on the table?")
        self.assertEqual(len(self.claude.calls), 1)


class SleepTests(unittest.TestCase):
    def test_go_to_sleep_and_wake_up_by_voice(self):
        tars = FakeTars()
        tars.slept = 0
        tars.sleep = lambda: setattr(tars, "slept", tars.slept + 1)
        claude = FakeClaude([])
        v = Voice(tars, claude_cmd="claude", run=claude, clock=Clock())
        reply, _ = v.handle("Hey TARS, go to sleep.")
        self.assertIsNone(reply)
        self.assertEqual(tars.slept, 1)
        self.assertIn("Hey TARS to wake me", tars.said[-1][0])
        self.assertEqual(v.handle("Hey TARS, wake up")[0], "I'm up.")
        v.handle("shut down")                       # shutting down still asks first
        self.assertEqual(tars.slept, 1)
        self.assertEqual(claude.calls, [])


class ShutdownTests(unittest.TestCase):
    def setUp(self):
        self.tars = FakeTars()
        self.claude = FakeClaude([])
        self.clock = Clock()
        self.v = Voice(self.tars, claude_cmd="claude", run=self.claude, clock=self.clock)

    def test_asks_first_then_shuts_down_on_yes(self):
        reply, _ = self.v.handle("Hey TARS, shut down.")
        self.assertIn("confirm", reply.lower())
        self.assertEqual(self.tars.shutdowns, 0)
        reply, _ = self.v.handle("Yes")
        self.assertIsNone(reply)
        self.assertEqual(self.tars.shutdowns, 1)
        self.assertEqual(self.tars.said[-1][0], "Shut my body down? Say yes to confirm.")  # no extra speech
        self.assertEqual(self.claude.calls, [])

    def test_no_or_anything_else_cancels(self):
        self.v.handle("shut down")
        self.assertEqual(self.v.handle("no")[0], "Staying on.")
        self.v.handle("power off")
        self.v.handle("stop")          # something else: the question lapses
        self.claude.replies.append(ok("Yes to what?"))
        self.v.handle("yes")           # a later yes goes to Claude, not to the shutdown
        self.assertEqual(self.tars.shutdowns, 0)

    def test_yes_too_late_does_nothing(self):
        self.v.handle("shut down")
        self.clock.t += 30
        self.claude.replies.append(ok("Yes to what?"))
        self.v.handle("yes")
        self.assertEqual(self.tars.shutdowns, 0)


class ClaudeCallTests(unittest.TestCase):
    def setUp(self):
        self.tars = FakeTars()
        self.clock = Clock()

    def voice(self, replies):
        self.claude = FakeClaude(replies)
        return Voice(self.tars, claude_cmd="claude", run=self.claude, clock=self.clock)

    def arg(self, cmd, flag):
        return cmd[cmd.index(flag) + 1]

    def test_body_off_chat_reply_is_spoken_on_the_pc(self):
        import tars_pc_voice
        import tars_transcript
        said, real = [], (tars_pc_voice.speak, tars_pc_voice.settings)
        real_write = tars_transcript.write
        tars_transcript.write = lambda *a, **k: None          # keep the shared transcript clean
        tars_pc_voice.speak = lambda text, emotion=None, speed=None, wait=False: said.append(text)
        tars_pc_voice.settings = lambda robot=None: {"voice_here": True, "voice_muted": False}
        try:
            v = self.voice([ok("Hello, Gabe.")])
            self.assertEqual(v.offline_reply("hey tars"), "Hello, Gabe.")
            tars_pc_voice.settings = lambda robot=None: {"voice_here": True, "voice_muted": True}
            v2 = self.voice([ok("Quiet now.")])
            v2.offline_reply("hello")
        finally:
            tars_pc_voice.speak, tars_pc_voice.settings = real
            tars_transcript.write = real_write
        self.assertEqual(said, ["Hello, Gabe."])              # muted: written, not said

    def test_command_is_locked_down(self):
        import tempfile
        import tars_transcript
        from unittest import mock
        p = mock.patch.object(tars_transcript, "FOLDER", tempfile.mkdtemp())   # no chat before this
        p.start()
        self.addCleanup(p.stop)
        v = self.voice([ok("Hi.")])
        v.handle("hello")
        cmd = self.claude.calls[0]
        self.assertEqual(cmd[:3], ["claude", "-p", "hello"])
        self.assertEqual(self.arg(cmd, "--output-format"), "json")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertTrue(self.arg(cmd, "--mcp-config").endswith(".mcp.json"))
        denied = self.arg(cmd, "--disallowedTools").split(",")
        for tool in ("Bash", "Write", "Edit", "Read", "mcp__tars__say", "mcp__tars__listen"):
            self.assertIn(tool, denied)
        allowed = self.arg(cmd, "--allowedTools").split(",")
        self.assertIn("mcp__tars__look", allowed)
        self.assertNotIn("Bash", allowed)
        self.assertNotIn("--resume", cmd)
        self.assertIn("mcp__tars__remember", allowed)
        self.assertIn("mcp__tars__personality", allowed)   # "crank up the humor" goes to Claude
        self.assertIn("Confirmed.", self.arg(cmd, "--append-system-prompt"))

    def test_notes_are_in_every_conversation(self):
        tars_memory.remember("Workshop explored; hallway not yet")
        try:
            v = self.voice([ok("Right.")])
            v.handle("where were we")
            system = self.arg(self.claude.calls[0], "--append-system-prompt")
            self.assertIn("hallway not yet", system)
            self.assertIn("Save to the notebook on your own", system)
            self.assertIn("same in Claude mode and TARS mode", system)
        finally:
            tars_memory.forget("hallway")

    def test_conversation_continues_then_resets_on_idle_and_mode_change(self):
        v = self.voice([ok("One.", "s1"), ok("Two.", "s2"),
                        ok("We tested the camera together and it worked.", "s2"),   # the wrap-up
                        ok("Three.", "s3"), ok("Four.", "s4")])
        v.handle("first")
        v.handle("second")
        self.assertEqual(self.arg(self.claude.calls[1], "--resume"), "s1")
        self.clock.t += 11 * 60
        v.handle("much later")
        wrap = self.claude.calls[2]                      # the finished conversation gets a diary line
        self.assertEqual(self.arg(wrap, "--resume"), "s2")
        self.assertIn("diary", self.arg(wrap, "-p"))
        self.assertEqual(tars_memory.diary_recent(1)[0][18:], "We tested the camera together and it worked.")
        self.assertNotIn("--resume", self.claude.calls[3])
        self.tars.p["mode"] = "tars"
        v.handle("now in tars mode")                     # only one exchange before: no wrap-up
        self.assertEqual(len(self.claude.calls), 5)
        self.assertNotIn("--resume", self.claude.calls[4])

    def test_short_or_empty_conversations_dont_get_a_diary_line(self):
        v = self.voice([ok("Hi.", "s1"), ok("Hello again.", "s2"), ok("Yes.", "s2"), ok("NOTHING", "s2")])
        v.handle("hi")
        self.clock.t += 11 * 60
        before = len(tars_memory.diary_recent(100))
        v.handle("hello")                                # one exchange before: no wrap-up call
        v.handle("still there?")
        self.clock.t += 11 * 60
        self.assertIsNone(v.wrap_up())                   # Claude said NOTHING worth keeping
        self.assertEqual(len(tars_memory.diary_recent(100)), before)

    def test_persona_prompts(self):
        v = self.voice([ok("Affirmative."), ok("Sure.")])
        self.tars.p.update(mode="tars", humor=60)
        v.handle("status report")
        system = self.arg(self.claude.calls[0], "--append-system-prompt")
        self.assertIn("playing TARS", system)
        self.assertIn("Humor 60%", system)
        self.assertIn("never say anything false", system)
        self.tars.p["mode"] = "claude"
        v.handle("hello")
        self.assertIn("You are Claude, speaking as yourself", self.arg(self.claude.calls[1], "--append-system-prompt"))

    def test_reply_is_spoken_with_emotion_and_thinking_screen_cleared(self):
        v = self.voice([ok("[joy] That's **great** news! See https://example.com")])
        v.handle("I finished the legs")
        self.assertEqual(self.tars.said[-1], ("That's great news! See", "joy"))
        self.assertEqual(self.tars.shown, ["…", ""])

    def test_failures_are_spoken_not_crashes(self):
        v = self.voice([json.dumps({"is_error": True, "result": "auth"}), "not json at all",
                        subprocess.TimeoutExpired("claude", 240)])
        for q in ("a", "b", "c"):
            v.handle(q)
        self.assertEqual(len(self.tars.said), 3)
        self.assertIn("too long", self.tars.said[-1][0])
        self.assertIsNone(v.session)

    def test_no_claude_installed(self):
        v = Voice(self.tars, claude_cmd=None, run=None)
        v.claude = None
        v.handle("hello")
        self.assertIn("can't find Claude Code", self.tars.said[-1][0])


class SettingsTests(unittest.TestCase):
    def test_humor_scales_from_none_to_twisted_with_fixed_limits(self):
        import tars_settings as ts
        self.assertIn("No jokes", ts.humor_style(0))
        self.assertIn("Deadpan", ts.humor_style(50))
        self.assertIn("twisted", ts.humor_style(100))
        for level in (0, 50, 100):
            self.assertIn("never mean-spirited", ts.humor_style(level))
            self.assertIn("safety", ts.humor_style(level))
        self.assertEqual(ts.humor_style(250), ts.humor_style(100))

    def test_honesty_is_bluntness_never_lying(self):
        import tars_settings as ts
        self.assertIn("diplomatic", ts.honesty_style(20))
        self.assertIn("Bluntly", ts.honesty_style(100))
        for level in (0, 100):
            self.assertIn("never say anything false", ts.honesty_style(level))

    def test_settings_apply_in_claude_mode_too(self):
        tars = FakeTars()
        tars.p["humor"] = 100
        claude = FakeClaude([ok("Hi.")])
        Voice(tars, claude_cmd="claude", run=claude).handle("hello")
        system = claude.calls[0][claude.calls[0].index("--append-system-prompt") + 1]
        self.assertIn("speaking as yourself", system)
        self.assertIn("twisted", system)


class ConfirmationTests(unittest.TestCase):
    def test_confirmation_lines(self):
        import tars_settings as ts
        p = {"mode": "tars", "honesty": 80, "humor": 100}
        self.assertEqual(ts.confirmation({"humor": 100}, p), "Humor level, 100 percent. Confirmed.")
        self.assertEqual(ts.confirmation({"honesty": 80, "humor": 100}, p),
                         "Honesty level, 80 percent. Confirmed. Humor level, 100 percent. Confirmed.")
        self.assertEqual(ts.confirmation({"mode": "tars"}, p), "TARS mode, confirmed.")


class HelperTests(unittest.TestCase):
    def test_split_emotion(self):
        self.assertEqual(split_emotion("[surprise] Oh!"), ("Oh!", "surprise"))
        self.assertEqual(split_emotion("[neutral] Fine."), ("Fine.", None))
        self.assertEqual(split_emotion("[smug] Fine."), ("Fine.", None))
        self.assertEqual(split_emotion("[joy] Wait [beat] for it."), ("Wait [beat] for it.", "joy"))
        # only the last pause stays: one after every sentence sounds mechanical
        self.assertEqual(split_emotion("[joy] Wait [beat] for it. [long pause] Done."),
                         ("Wait for it. [long beat] Done.", "joy"))
        self.assertEqual(split_emotion("One. [beat] Two. [beat] Three. [beat] Punchline."),
                         ("One. Two. Three. [beat] Punchline.", None))
        self.assertEqual(split_emotion("[curious] Hi."), ("Hi.", "curiosity"))

    def test_spoken_trims_long_replies_at_a_sentence(self):
        long = "This is a sentence. " * 40
        out = spoken(long)
        self.assertLessEqual(len(out), 480)
        self.assertTrue(out.endswith("."))


class LiveLoopTest(unittest.TestCase):
    """The real voice program against the simulated TARS, with a fake `claude` on the PATH."""

    def test_typed_question_round_trip(self):
        import urllib.request
        port = 8141
        pi = subprocess.Popen([sys.executable, "-m", "tars", "--mock", "--port", str(port)],
                              cwd=os.path.join(os.path.dirname(os.path.dirname(HERE)), "pi"),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tmp = tempfile.mkdtemp()
        log = os.path.join(tmp, "claude-args.json")
        fake = os.path.join(tmp, "claude")
        with open(fake, "w") as f:
            f.write(f"#!{sys.executable}\nimport json,sys\njson.dump(sys.argv[1:], open({log!r}, 'w'))\n"
                    "stream = 'stream-json' in sys.argv\n"
                    "if stream: print(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'mcp__tars__look'}]}}))\n"
                    "print(json.dumps({'type': 'result', 'is_error': False, 'result': '[joy] Hello from the test.', 'session_id': 'x'}))\n")
        os.chmod(fake, 0o755)
        url = f"http://127.0.0.1:{port}"
        voice = None
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(url + "/status", timeout=0.5).read()
                    break
                except OSError:
                    import time
                    time.sleep(0.1)
            env = {**os.environ, "TARS_URL": url, "PATH": tmp + os.pathsep + os.environ["PATH"],
                   "TARS_MEMORY_FILE": os.path.join(tmp, "memory.md"),
                   "TARS_DIARY_FILE": os.path.join(tmp, "diary.md"),
                   "TARS_IDLE_DIR": tmp}
            voice = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(HERE), "tars_voice.py")],
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            import time
            time.sleep(1.5)

            def post(path, body):
                req = urllib.request.Request(url + path, data=json.dumps(body).encode(), method="POST")
                return json.loads(urllib.request.urlopen(req).read())

            post("/heard", {"text": "TARS mode"})
            for _ in range(50):
                if json.loads(urllib.request.urlopen(url + "/persona").read())["mode"] == "tars":
                    break
                time.sleep(0.1)
            self.assertEqual(json.loads(urllib.request.urlopen(url + "/persona").read())["mode"], "tars")

            post("/heard", {"text": "What's up?"})
            for _ in range(100):
                if os.path.exists(log):
                    break
                time.sleep(0.1)
            time.sleep(0.5)
            with open(log) as f:
                args = json.load(f)
            self.assertEqual(args[:2], ["-p", "[Typed in the chat window.] What's up?"])
            self.assertIn("playing TARS", args[args.index("--append-system-prompt") + 1])
        finally:
            if voice:
                voice.terminate()
                out = voice.communicate(timeout=5)[0]
                self.assertIn("TARS:   Hello from the test.", out)
            pi.terminate()
            pi.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()


class JustSwitchedOnTests(unittest.TestCase):
    def test_only_a_fresh_pi_counts_as_a_power_on(self):
        import tars_voice

        class T:
            def __init__(self, up):
                self.up = up

            def status(self):
                if self.up == "off":
                    raise tars_voice.TarsError("no")
                return {} if self.up is None else {"uptime_s": self.up}
        self.assertTrue(tars_voice.just_switched_on(T(40)))
        self.assertFalse(tars_voice.just_switched_on(T(3600)))   # only the PC brain restarted
        self.assertTrue(tars_voice.just_switched_on(T(None)))    # older Pi code: assume fresh
        self.assertFalse(tars_voice.just_switched_on(T("off")))


class ConversationSurvivesRestartTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        import tars_memory
        self.old = tars_memory.FOLDER, tars_memory.DIARY
        tars_memory.FOLDER = tempfile.mkdtemp()
        tars_memory.DIARY = os.path.join(tars_memory.FOLDER, "diary.md")

    def tearDown(self):
        import tars_memory
        tars_memory.FOLDER, tars_memory.DIARY = self.old

    def test_a_restarted_brain_still_diaries_the_conversation(self):
        clock = Clock()
        claude = FakeClaude([ok("Hi.", "s9"), ok("Sure.", "s9")])
        v = Voice(FakeTars(), claude_cmd="claude", run=claude, clock=clock)
        v.restore_conversation()                    # the real brain does this at start
        v.ask_claude("hello")
        v.ask_claude("and another thing")
        # ...the brain restarts: a new Voice picks the conversation up
        clock2 = Clock()
        claude2 = FakeClaude([ok("Talked with G about the hull print.")])
        v2 = Voice(FakeTars(), claude_cmd="claude", run=claude2, clock=clock2)
        v2.restore_conversation()
        self.assertEqual((v2.session, v2.turns), ("s9", 2))
        clock2.t += 11 * 60                          # quiet for a while
        v2.quiet_check()
        self.assertIn("--resume", claude2.calls[0])
        import tars_memory
        self.assertIn("hull print", open(tars_memory.DIARY, encoding="utf-8").read())
        self.assertIsNone(v2.session)
        v3 = Voice(FakeTars(), claude_cmd="claude", run=FakeClaude([]), clock=Clock())
        v3.restore_conversation()
        self.assertIsNone(v3.session)                # written up once, then gone


class DebugModeCommandTests(unittest.TestCase):
    def test_debug_mode_on_and_off(self):
        calls = []
        tars = FakeTars()
        tars.debug = lambda on, hours: calls.append((on, hours))
        v = Voice(tars, claude_cmd="claude", run=lambda *a, **k: None)
        line, _ = v.local_command("Debug mode on for 2 hours.")
        self.assertIn("on for 2 hours", line)
        line, _ = v.local_command("turn off debug mode")
        self.assertIn("off", line)
        self.assertEqual(calls, [(True, 2), (False, 3)])


class FixYourselfCommandTests(unittest.TestCase):
    def test_wifi_address_and_restart(self):
        calls = []
        tars = FakeTars()
        tars.fix_wifi = lambda: calls.append("wifi")
        tars.restart = lambda: calls.append("restart")
        tars.selfcheck = lambda: {"network": {"ip": "192.168.50.180"}}
        v = Voice(tars, claude_cmd="claude", run=lambda *a, **k: None)
        self.assertIn("Restarting my Wi-Fi", v.local_command("Fix your Wi-Fi.")[0])
        self.assertEqual(v.local_command("What's your IP address?")[0],
                         "My address is 192 dot 168 dot 50 dot 180.")
        self.assertIn("newest code", v.local_command("Hey TARS, restart yourself")[0])
        self.assertEqual(calls, ["wifi", "restart"])


class ShutdownWordsTests(unittest.TestCase):
    def test_caught_when_asked_not_when_asked_about(self):
        from tars_voice import wants_shutdown
        for t in ("shut down", "go ahead and shut down your body", "power off now please",
                  "turn your body off for a while", "im going to shut you down for a minute",
                  "shut down so i can put your parts in"):
            self.assertTrue(wants_shutdown(t), t)
        for t in ("will you shut down", "do you want your body shut down or what", "dont shut down",
                  "shut down the lights", "i turned off the lights"):
            self.assertFalse(wants_shutdown(t), t)
