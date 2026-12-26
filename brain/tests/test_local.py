import json
import os
import sys
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("TARS_MEMORY_DIR", tempfile.mkdtemp())
import tars_local  # noqa: E402
from tars_voice import Voice  # noqa: E402
from test_voice import FakeClaude, FakeTars, ok, Clock  # noqa: E402


class FakeOllama:
    def __init__(self, replies):
        self.replies = list(replies)
        self.bodies = []

    def __call__(self, path, body, timeout):
        self.bodies.append(body)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, dict):
            return {"message": {"role": "assistant", "content": "", **r}}
        return {"message": {"role": "assistant", "content": r}}


class LocalMindTests(unittest.TestCase):
    def setUp(self):
        os.environ["TARS_LOCAL_BRAIN"] = "1"
        self.clock = Clock()

    def tearDown(self):
        os.environ["TARS_LOCAL_BRAIN"] = "0"

    def voice(self, local_replies, claude_replies=()):
        self.ollama = FakeOllama(local_replies)
        self.claude = FakeClaude(claude_replies)
        v = Voice(FakeTars(), claude_cmd="claude", run=self.claude, clock=self.clock)
        v.local = tars_local.Local(post=self.ollama, clock=self.clock)
        return v

    def test_everyday_talk_stays_local(self):
        v = self.voice(["[joy] Morning. Systems nominal."])
        reply, emotion = v.ask_claude("good morning")
        self.assertEqual(reply, "Morning. Systems nominal.")
        self.assertEqual(emotion, "joy")         # the same rule as Claude's: a tag counts
        self.assertEqual(self.claude.calls, [])
        body = self.ollama.bodies[0]
        self.assertFalse(body["think"])
        self.assertEqual(body["model"], tars_local.DEFAULT_MODEL)

    def test_a_claim_without_a_tool_gets_a_second_chance(self):
        import tars_local_tools
        real = tars_local_tools.run
        tars_local_tools.run = lambda n, a, url=None: ("Neutral speed, 150 percent. Confirmed.", [])
        try:
            v = self.voice(["Speed, 150 percent. Confirmed.",
                            {"tool_calls": [{"function": {"name": "voice",
                                                          "arguments": {"mood": "neutral", "speed": 150}}}]},
                            "Neutral speed, 150 percent. Confirmed."])
            reply, _ = v.ask_claude("take your neutral speed to 150")
        finally:
            tars_local_tools.run = real
        self.assertEqual(reply, "Neutral speed, 150 percent. Confirmed.")
        self.assertEqual(self.claude.calls, [])
        self.assertEqual(self.ollama.bodies[1]["messages"][-1]["content"], tars_local.NUDGE)

    def test_made_up_actions_go_to_claude(self):
        for made_up in ("Initiating self-diagnostic now. All systems are functional.",
                        "I am observing the living room.", "Speed, 110 percent. Confirmed.",
                        "I cannot record video clips myself."):
            v = self.voice([made_up, made_up], [ok("Real answer.")])
            self.assertEqual(v.ask_claude("tell me something")[0], "Real answer.", made_up)

    def test_the_web_goes_to_claude(self):
        for text in ("what's the weather tomorrow", "search for servo prices", "shut down"):
            v = self.voice([], [ok("Done.")])
            v.ask_claude(text)
            self.assertEqual(self.ollama.bodies, [], text)
            self.assertEqual(len(self.claude.calls), 1, text)

    def test_figures_of_speech_arent_claims(self):
        import tars_local
        for fine in ("I see. My apologies for the assumption.", "I see, if you mean Simon, sure.",
                     "Please hold it in front of my camera.", "My camera is offline for a few days."):
            self.assertFalse(tars_local.claims_action(fine), fine)
        for claim in ("I see a spool of solder on the bench.", "My camera shows the door open.",
                      "I am observing the layout of your tools.", "I have noted that."):
            self.assertTrue(tars_local.claims_action(claim), claim)

    def test_clips_stay_with_his_own_mind(self):
        import tars_local
        import tars_local_tools
        self.assertIn("watch", tars_local_tools.LOCAL_TOOLS)
        for text in ("take a short video clip", "is the printer moving", "watch the door"):
            self.assertFalse(tars_local.needs_claude(text), text)

    def test_his_own_mind_uses_his_tools(self):
        import tars_local_tools
        ran = []
        real = tars_local_tools.run
        tars_local_tools.run = lambda n, a, url=None: (ran.append((n, a)) or
                                                       ("Volume, 50 percent. Confirmed.", []))
        try:
            v = self.voice([{"tool_calls": [{"function": {"name": "levels", "arguments": {"volume": 50}}}]},
                            "Volume, 50 percent. Confirmed."])
            reply, _ = v.ask_claude("turn your volume down to fifty")
        finally:
            tars_local_tools.run = real
        self.assertEqual(reply, "Volume, 50 percent. Confirmed.")      # a real change may say so
        self.assertEqual(ran, [("levels", {"volume": 50})])
        self.assertEqual(self.claude.calls, [])
        tools = {t["function"]["name"] for t in self.ollama.bodies[0]["tools"]}
        self.assertIn("look", tools)
        self.assertIn("move", tools)                                  # his own legs (G's call)
        self.assertNotIn("shut_down", tools)
        self.assertEqual(self.ollama.bodies[1]["messages"][-1]["role"], "tool")

    def test_a_look_sends_the_picture_to_his_own_mind(self):
        import tars_local_tools
        real = tars_local_tools.run
        tars_local_tools.run = lambda n, a, url=None: ("Standing.", ["UElD"])
        try:
            v = self.voice([{"tool_calls": [{"function": {"name": "look", "arguments": {}}}]},
                            "I see the printer."])
            reply, _ = v.ask_claude("what's in front of you")
        finally:
            tars_local_tools.run = real
        self.assertEqual(reply, "I see the printer.")
        self.assertEqual(self.ollama.bodies[1]["messages"][-1]["images"], ["UElD"])

    def test_handing_over_catches_claude_up(self):
        v = self.voice(["Hi G.", "[ask claude]"], [ok("Here's the answer.")])
        v.ask_claude("hi there")
        reply, _ = v.ask_claude("explain quantum tunnelling properly")
        self.assertEqual(reply, "Here's the answer.")
        prompt = self.claude.calls[0][self.claude.calls[0].index("-p") + 1]
        self.assertIn("G: hi there\nYou: Hi G.", prompt)
        self.assertTrue(prompt.endswith("explain quantum tunnelling properly"))
        # the local mind saw the first exchange when it was asked the second
        self.assertEqual(self.ollama.bodies[1]["messages"][-3]["content"], "hi there")

    def test_ollama_down_goes_to_claude_and_waits_a_minute(self):
        v = self.voice([urllib.error.URLError("refused")], [ok("Claude here."), ok("Again.")])
        self.assertEqual(v.ask_claude("hello")[0], "Claude here.")
        self.assertFalse(v.local.ready())
        v.ask_claude("hello again")                  # not retried within the minute
        self.assertEqual(len(self.ollama.bodies), 1)
        self.clock.t += tars_local.RETRY_AFTER_S + 1
        self.assertTrue(v.local.ready())

    def test_claude_out_of_usage_falls_back_to_his_own_mind(self):
        limit = json.dumps({"type": "result", "is_error": True, "result": "Claude usage limit reached"})
        v = self.voice(["[ask claude]", "Can't search right now. Usage limit."], [limit])
        reply, _ = v.ask_claude("why is the sky blue in detail")
        self.assertEqual(reply, "Can't search right now. Usage limit.")
        self.assertIn("usage limit", self.ollama.bodies[1]["messages"][0]["content"])

    def test_nightly_jobs_think_locally(self):
        v = self.voice(["- a tidy diary"])
        reply, problem = v.dream_ask("tidy up")
        self.assertEqual((reply, problem), ("- a tidy diary", None))
        self.assertTrue(self.ollama.bodies[0]["think"])
        self.assertEqual(self.claude.calls, [])

    def test_claudes_answers_are_saved_for_teaching(self):
        import tars_training
        folder = tempfile.mkdtemp()
        tars_training.FOLDER = folder
        v = self.voice(["Hi.", "[ask claude]", "Initiating diagnostics.", "Initiating diagnostics."],
                       [ok("Tunnelling is..."), ok("Real check."), ok("Sunny.")])
        v.ask_claude("hello")
        v.ask_claude("explain quantum tunnelling")
        v.ask_claude("tell me something")
        v.ask_claude("what's the weather")
        items = [json.loads(l) for f in sorted(os.listdir(folder))
                 for l in open(os.path.join(folder, f), encoding="utf-8")]
        self.assertEqual([i["why"] for i in items], ["handed_over", "claimed", "routed"])
        self.assertEqual(items[0]["history"], [["hello", "Hi."]])
        self.assertEqual(items[0]["answer"], "Tunnelling is...")
        self.assertEqual(items[1]["local_said"], "Initiating diagnostics.")
        self.assertEqual(tars_training.counts(), (3, 2))
        self.assertIn("2 usable of 3", tars_training.status())

    def test_switched_off_means_claude_only(self):
        os.environ["TARS_LOCAL_BRAIN"] = "0"
        v = self.voice([], [ok("Claude.")])
        self.assertEqual(v.ask_claude("hello")[0], "Claude.")
        self.assertEqual(self.ollama.bodies, [])

    def test_his_own_mind_is_shown_how_his_humor_sounds(self):
        import tars_settings
        v = self.voice(["Ha."])
        v.ask_claude("good morning")
        system = self.ollama.bodies[0]["messages"][0]["content"]
        self.assertIn("I notice everything", system)           # the 61-80 band (humor 75)
        self.assertIn("flat assistant", system)
        self.assertIn("No jokes", tars_settings.humor_style(5))
        self.assertNotIn("flat assistant", tars_settings.humor_examples(5))
        self.assertIn("evil plans", tars_settings.humor_examples(100))
        self.assertIn("Nobody was plotting", tars_settings.humor_examples(90))

    def test_a_big_humor_step_up_gets_a_joke(self):
        import tars_settings
        first = lambda jokes: jokes[0]
        self.assertIn("Airlock", tars_settings.humor_up_joke(75, 85, first))
        self.assertIsNone(tars_settings.humor_up_joke(90, 85))      # going down: no joke
        self.assertIsNone(tars_settings.humor_up_joke(60, 70))      # not high enough
        self.assertIn("airlock", tars_settings.humor_up_joke(None, 100, first))
        line = tars_settings.confirmation({"humor": 90}, {"mode": "tars", "humor": 90}, old={"humor": 75})
        self.assertTrue(line.startswith("Humor level, 90 percent. Confirmed. "))
        self.assertEqual(tars_settings.confirmation({"humor": 90}, {"mode": "claude", "humor": 90},
                                                    old={"humor": 75}), "Humor level, 90 percent. Confirmed.")

    def test_humor_examples_never_claim_an_action(self):
        import tars_settings
        for _, lines in tars_settings.HUMOR_EXAMPLES + tars_settings.CASE_HUMOR_EXAMPLES:
            for line in lines:
                self.assertFalse(tars_local.claims_action(line), line)

    def test_an_ollama_error_gets_a_retry_and_no_lockout(self):
        err = urllib.error.HTTPError("u", 500, "Internal Server Error", {}, None)
        v = self.voice([err, "Hi."])
        self.assertEqual(v.ask_claude("hello")[0], "Hi.")         # the retry answered
        self.assertEqual(self.claude.calls, [])
        v = self.voice([err, err, "Back."], [ok("Claude.")])
        self.assertEqual(v.ask_claude("hello")[0], "Claude.")     # two errors: Claude answers
        self.assertTrue(v.local.ready())                          # but no minute-long lockout
        self.assertEqual(v.ask_claude("hello again")[0], "Back.")

    def test_one_failed_call_isnt_announced_as_a_problem(self):
        m = tars_local.Local(post=lambda p, b, t: (_ for _ in ()).throw(
            urllib.error.HTTPError("u", 500, "boom", {}, None)), clock=self.clock)
        m.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(m.status()[0], "ok")                     # two failed tries, one call
        m.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(m.status()[0], "problem")

    def test_the_second_chance_doesnt_push_for_an_action(self):
        self.assertIn("If he didn't ask for anything, just reply again", tars_local.NUDGE)

    def test_when_his_own_mind_fills_in_the_conversation_carries_on(self):
        limit = json.dumps({"type": "result", "is_error": True, "result": "Claude usage limit reached"})
        v = self.voice(["[ask claude]", "On my own today."], [limit])
        v.ask_claude("why is the sky blue")
        self.assertEqual(v.turns, 1)
        self.assertEqual(v.last_turn, self.clock.t)

    def test_gaming_mode_hands_the_graphics_card_back(self):
        import tars_gaming
        import tars_hearing
        unloaded = []
        real = tars_gaming._unload_model
        tars_gaming._unload_model = lambda: unloaded.append(True)
        self.addCleanup(setattr, tars_gaming, "_unload_model", real)
        self.addCleanup(tars_gaming._save, False)
        v = self.voice([], [ok("Claude here.")])
        reply, _ = v.local_command("Hey TARS, gaming mode")
        self.assertEqual(reply, tars_gaming.ON_LINE)
        self.assertEqual(unloaded, [True])
        self.assertTrue(tars_gaming.is_on())
        self.assertFalse(v.local.ready())                          # his own mind steps aside
        self.assertEqual(v.ask_claude("hello")[0], "Claude here.")
        self.assertEqual(self.ollama.bodies, [])
        self.assertFalse(tars_hearing._gpu_ok())                   # speech-to-text off the card
        self.assertTrue(tars_local.now_showing()["gaming"])
        self.assertEqual(v.local.status()[0], "off")
        for said in ("normal mode", "back to normal mode", "gaming mode off", "exit gaming mode"):
            tars_gaming._save(True)
            self.assertEqual(v.local_command(said)[0], tars_gaming.OFF_LINE, said)
            self.assertFalse(tars_gaming.is_on())
        self.assertTrue(v.local.ready())

    def test_todays_count_of_each_mind(self):
        import tars_usage
        tars_usage.FILE = os.path.join(tempfile.mkdtemp(), "usage.json")
        v = self.voice(["Hi.", "Again."], [ok("Claude.")])
        v.ask_claude("hello")
        v.ask_claude("hello again")
        v.ask_claude("what's the weather")
        self.assertEqual(tars_usage.today(), {"local": 2, "claude": 1, "saved_pct": 67})

    def test_whose_voice_is_noted_and_voice_commands_learn(self):
        import tars_people
        v = self.voice(["Hi."])
        v.speaker_note = tars_people.speaker_note_for((None, None))
        v._handle("hello", "voice")
        prompt = self.ollama.bodies[0]["messages"][-1]["content"]
        self.assertIn("someone you don't know", prompt)
        learned = []
        real = tars_people.learn_voice
        tars_people.learn_voice = lambda tars, name: learned.append(name) or "Got it."
        self.addCleanup(setattr, tars_people, "learn_voice", real)
        self.assertEqual(v.local_command("Hey TARS, relearn my voice")[0], "Got it.")
        self.assertEqual(v.local_command("learn my voice I'm Sarah")[0], "Got it.")
        self.assertEqual(learned, ["G", "Sarah"])

    def test_call_me_renames_whoever_was_talking(self):
        import numpy as np
        import tars_people
        tars_people.FILE = os.path.join(tempfile.mkdtemp(), "people.json")
        tars_people._store("Sarah", "voice", np.ones(4, np.float32), 5)
        v = self.voice([])
        v.speaker = None
        self.assertIn("not sure whose voice", v.local_command("call me Sam")[0])
        v.speaker = ("Sarah", "sure")
        self.assertEqual(v.local_command("Hey TARS, call me Sam")[0], "From now on I'll call Sarah Sam.")
        self.assertIn("Sam", tars_people.known())

    def test_his_own_mind_gets_one_mood_in_three(self):
        v = self.voice(["[joy] One.", "[anger] Two.", "[surprise] Three.", "Four.", "[fear] Five."])
        moods = [v.ask_claude(f"line {i}")[1] for i in range(5)]
        self.assertEqual(moods[0], "joy")
        self.assertNotIn(moods[1], ("anger",))            # too soon after the last tag
        self.assertNotIn(moods[2], ("surprise",))
        self.assertEqual(moods[4], "fear")                # two untagged since: allowed again

    def test_loud_and_soft_reach_the_voice_but_not_the_chat(self):
        import tars_transcript
        from tars_voice import split_emotion
        text, mood = split_emotion("[joy] Humor setting, [beat] [LOUD] seventy five. [soft] Kidding.")
        self.assertEqual(mood, "joy")
        self.assertEqual(text, "Humor setting, [beat] [loud] seventy five. [soft] Kidding.")
        tars_transcript.FOLDER = tempfile.mkdtemp()
        line = tars_transcript.write("TARS", text, "said")
        self.assertTrue(line.endswith("TARS: Humor setting, seventy five. Kidding."))

    def test_clean_and_escalated(self):
        self.assertEqual(tars_local.clean("<think>hmm</think> Hi."), "Hi.")
        self.assertTrue(tars_local.escalated("[Ask Claude]"))
        self.assertTrue(tars_local.escalated(""))
        self.assertFalse(tars_local.escalated("Hello."))

    def test_status(self):
        m = tars_local.Local(post=lambda p, b, t: {"models": [{"name": tars_local.DEFAULT_MODEL}]})
        self.assertEqual(m.status()[0], "ok")
        m = tars_local.Local(post=lambda p, b, t: {"models": []})
        self.assertIn("ollama pull", m.status()[1])

    def test_chat_window_sees_which_mind(self):
        v = self.voice(["Hi."], [ok("Claude.")])
        v.ask_claude("hello")
        self.assertEqual(tars_local.now_showing(), {"who": "local", "model": "gemma4 12b", "busy": False, "gaming": False})
        v.ask_claude("search the news")
        self.assertEqual(tars_local.now_showing()["who"], "claude")
        self.assertFalse(tars_local.now_showing()["busy"])

    def test_short_names(self):
        self.assertEqual(tars_local.short_name("claude-sonnet-5-5"), "Sonnet 5.5")
        self.assertEqual(tars_local.short_name("claude-haiku-5-5-20261001"), "Haiku 5.5")
        self.assertEqual(tars_local.short_name("gemma4:12b-it-qat"), "gemma4 12b")
        self.assertEqual(tars_local.short_name("sonnet"), "sonnet")


if __name__ == "__main__":
    unittest.main()
