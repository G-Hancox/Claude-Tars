"""Each robot keeps a conversation per chat, and sees the last lines of the chat he's in,
the other robot's included."""
import datetime as dt
import os
import tempfile
import unittest

import tars_robot
import tars_threads


class ContextTests(unittest.TestCase):
    rows = [("tars", "10:00:01  G (chat): hi TARS"), ("tars", "10:00:03  TARS: Hello."),
            ("case", "10:00:05  G (chat): hi CASE"), ("case", "10:00:06  CASE: Hi."),
            ("tars", "10:00:10  G (group): who's tidying up?"), ("case", "10:00:10  G (group): who's tidying up?"),
            ("tars", "10:00:12  TARS: Not me."), ("case", "10:00:13  CASE: I will."),
            ("tars", "10:01:00  G (voice): what time is it"), ("tars", "10:01:02  TARS: Ten.")]

    def test_the_group_chat_shows_what_case_said(self):
        ctx = tars_threads.context("both", current="ok thanks", rows=self.rows)
        self.assertIn("CASE: I will.", ctx)
        self.assertIn("You: Not me.", ctx)              # his own lines read as "You"
        self.assertNotIn("hi CASE", ctx)                # CASE's private chat stays out
        self.assertNotIn("what time", ctx)              # and so does live

    def test_his_own_chat_and_live(self):
        own = tars_threads.context("tars", rows=self.rows)
        self.assertIn("hi TARS", own)
        self.assertNotIn("I will", own)
        live = tars_threads.context("live", current="what time is it", rows=self.rows[:-1])
        self.assertNotIn("what time", live)             # the message being answered isn't repeated
        self.assertIn("Who's who", live)                # but he's still told who's who

    def test_empty_chat_says_nothing(self):
        self.assertEqual(tars_threads.context("tars", rows=[]), "")
        self.assertIn("You are TARS", tars_threads.context("both", rows=[]))


class VoiceChatSwitchTests(unittest.TestCase):
    def setUp(self):
        import tars_voice
        self.v = tars_voice.Voice.__new__(tars_voice.Voice)
        self.v.clock = lambda: 100.0
        self.v.recent, self.v.unseen_by_claude, self.v.session = [], [], None
        self.v.chat, self.v.chats, self.v.thread_hint = tars_robot.KEY, {}, None
        real = (tars_threads.context, tars_threads.elsewhere, tars_threads.all_rows)
        tars_threads.context = lambda chat, current=None, rows=None: f"<{chat}>"
        tars_threads.elsewhere = lambda chat, rows=None: ""
        tars_threads.all_rows = lambda: []

        def restore():
            tars_threads.context, tars_threads.elsewhere, tars_threads.all_rows = real
        self.addCleanup(restore)

    def test_each_chat_keeps_its_own_conversation(self):
        v = self.v
        self.assertEqual(v.use_chat("hi", "typed"), "<tars>")
        v.recent, v.session = [("hi", "Hello.")], "s-tars"
        self.assertEqual(v.use_chat("what time", "voice"), "<live>")
        self.assertEqual((v.recent, v.session), ([], None))       # a fresh conversation for live
        v.recent, v.session = [("what time", "Ten.")], "s-live"
        v.hint_chat("lights out", "both", "said to both")
        self.assertEqual(v.use_chat("lights  out", "typed"), "<both>[said to both]\n")
        self.assertEqual(v.use_chat("and you?", "typed"), "<tars>")   # no hint: his own chat
        self.assertEqual((v.recent, v.session), ([("hi", "Hello.")], "s-tars"))   # back where it was
        v.use_chat("again", "voice")
        self.assertEqual(v.session, "s-live")


class LiveTests(unittest.TestCase):
    def test_said_out_loud_to_both_shows_once_and_both_answers_are_live(self):
        rows = [("tars", "10:01:00  G (voice): what do you two think"), ("tars", "10:01:03  TARS: Fine by me."),
                ("case", "10:01:05  G (voice): what do you two think"), ("case", "10:01:08  CASE: Same.")]
        self.assertEqual(tars_threads.threads(rows), ["live", "live", "skip", "live"])
        ctx = tars_threads.context("live", rows=rows)
        self.assertEqual(ctx.count("what do you two think"), 1)
        self.assertIn("You: Fine by me.", ctx)
        self.assertIn("CASE: Same.", ctx)

    def test_someone_else_talking_counts_too(self):
        rows = [("tars", "10:01:00  Sam (voice): hi TARS"), ("tars", "10:01:02  TARS: Hello, Sam.")]
        self.assertEqual(tars_threads.threads(rows), ["live", "live"])

    def test_passing_on_only_when_said_to_all(self):
        import tars_chat_app as app
        self.assertTrue(app.BOTH_ANY.search("what do you two think"))
        self.assertTrue(app.BOTH_ANY.search("goodnight y'all"))
        self.assertFalse(app.BOTH_ANY.search("what time is it"))


class RobotTalkTests(unittest.TestCase):
    """In the group chat they can talk to each other, a few turns, until done or interrupted."""

    def setUp(self):
        import tars_chat_app as app
        import tars_voice
        self.app = app
        self.sent = []
        self.real = (app.sibling_on, app._local_json, tars_voice.threading.Thread)
        app.sibling_on = lambda key: True
        app._local_json = lambda port, path, body=None, timeout=2.0: self.sent.append(body)

        class Now:                                   # run the hand-off straight away
            def __init__(s, target, daemon=None, **k):
                s.t = target

            def start(s):
                s.t()
        tars_voice.threading.Thread = Now
        tars_voice.time.sleep, self.real_sleep = (lambda s: None), tars_voice.time.sleep
        self.addCleanup(self.restore)
        self.v = tars_voice.Voice.__new__(tars_voice.Voice)
        self.v.chat, self.v.robot_turn, self.v.from_robot, self.v.got_at = "both", 0, None, 5.0
        self.v.clock = lambda: 10.0

    def restore(self):
        import tars_voice
        self.app.sibling_on, self.app._local_json, tars_voice.threading.Thread = self.real
        tars_voice.time.sleep = self.real_sleep

    def test_naming_him_passes_it_on(self):
        self.v.pass_on_group("Case, what do you make of the new legs?")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual((self.sent[0]["who"], self.sent[0]["turn"]), ("TARS", 1))

    def test_not_to_him_stays_put(self):
        self.v.pass_on_group("Noted, Gabe.")
        self.assertEqual(self.sent, [])

    def test_a_question_back_when_he_spoke_to_us(self):
        self.v.from_robot, self.v.robot_turn = "CASE", 2
        self.v.pass_on_group("Which part worries you?")
        self.assertEqual(self.sent[0]["turn"], 3)

    def test_their_own_minds_go_on_and_on(self):
        self.v.robot_turn, self.v.last_by_claude = 40, False
        self.v.pass_on_group("CASE, one more thing.")
        self.assertEqual(len(self.sent), 1)

    def test_claude_turns_are_capped_and_interrupt_stops_it(self):
        import tars_voice
        self.v.robot_claude, self.v.last_by_claude = tars_voice.CLAUDE_ROBOT_TURNS - 1, True
        self.v.pass_on_group("CASE, one more thing.")
        self.assertEqual(self.sent, [])
        self.v.robot_claude, self.v.last_by_claude = 1, True
        self.v.pass_on_group("CASE, one more thing.")
        self.assertEqual(self.sent[-1]["claude_turns"], 2)
        self.sent.clear()
        self.v.hushed_at = 6.0
        self.v.pass_on_group("CASE, one more thing.")
        self.assertEqual(self.sent, [])

    def test_only_in_the_group_chat(self):
        self.v.chat = "tars"
        self.v.pass_on_group("CASE is quiet today.")
        self.assertEqual(self.sent, [])

    def test_his_passed_on_line_shows_once(self):
        rows = [("tars", "10:00:01  G (group): you two chat"), ("tars", "10:00:03  TARS: CASE, hello."),
                ("case", "10:00:05  TARS (group): CASE, hello."), ("case", "10:00:07  CASE: Hello, TARS.")]
        self.assertEqual(tars_threads.threads(rows), ["both", "both", "skip", "both"])

    def test_nothing_means_quiet(self):
        import tars_voice
        self.assertTrue(tars_voice.quiet("NOTHING."))
        self.assertFalse(tars_voice.quiet("Nothing to report, Gabe."))


class ElsewhereTests(unittest.TestCase):
    rows = [("tars", "10:00:01  G (voice): what's the weather like"), ("tars", "10:00:03  TARS: Grey and cold."),
            ("case", "10:00:05  G (chat): CASE, keep this between us"), ("case", "10:00:06  CASE: Understood."),
            ("tars", "10:02:00  G (chat): what did you mean by grey")]

    def test_his_own_chat_knows_what_was_said_out_loud(self):
        got = tars_threads.elsewhere("tars", rows=self.rows)
        self.assertIn("out loud (Live)", got)
        self.assertIn("You: Grey and cold.", got)
        self.assertNotIn("between us", got)        # CASE's private chat never shows to TARS

    def test_nothing_elsewhere_says_nothing(self):
        self.assertEqual(tars_threads.elsewhere("live", rows=self.rows[:2]), "")


class RoutingTests(unittest.TestCase):
    def test_history_words_dont_send_it_to_claude(self):
        import tars_voice
        v = tars_voice.Voice.__new__(tars_voice.Voice)

        class Mind:
            def ready(self):
                return True
        v.local = Mind()
        v.raw_text = "Fair enough, a draw it is."
        seen = []
        import tars_local
        real = tars_local.needs_claude
        tars_local.needs_claude = lambda t: seen.append(t) or real(t)
        try:
            ctx = "[Earlier: TARS: Draw recorded. Legs first, then I'll walk.]\n"
            v.fillers = None                          # stops before any model call
            try:
                v.ask_local(ctx + v.raw_text, {"mode": "tars", "humor": 75, "honesty": 90})
            except Exception:  # noqa: BLE001 - only the routing check matters here
                pass
        finally:
            tars_local.needs_claude = real
        self.assertEqual(seen[0], "Fair enough, a draw it is.")
        self.assertFalse(real(seen[0]))


class TakeTurnsTests(unittest.TestCase):
    def test_waits_until_the_other_has_finished_speaking(self):
        import tars_chat_app as app
        import tars_voice
        answers = [True, True, False]
        asked = []
        real = (app.sibling_on, app._local_json, tars_voice.time.sleep)
        app.sibling_on = lambda key: True
        app._local_json = lambda port, path, body=None, timeout=2.0: asked.append(path) or {"speaking": answers.pop(0)}
        tars_voice.time.sleep = lambda s: None
        try:
            v = tars_voice.Voice.__new__(tars_voice.Voice)
            v.chat = "both"
            v.wait_for_others()
            self.assertEqual(asked, ["/api/speaking"] * 3)
            asked.clear()
            v.chat = "tars"                        # his own chat: no waiting
            v.wait_for_others()
            self.assertEqual(asked, [])
        finally:
            app.sibling_on, app._local_json, tars_voice.time.sleep = real


class EchoTests(unittest.TestCase):
    def test_copying_the_other_robots_line_is_dropped(self):
        import tars_voice
        real = tars_threads.all_rows
        tars_threads.all_rows = lambda: [("case", "16:35:54  CASE: I am aware of the updates.")]
        try:
            self.assertEqual(tars_voice.not_their_lines("CASE: I am aware of the updates. Gabe, thanks."),
                             "Gabe, thanks.")
            self.assertEqual(tars_voice.not_their_lines("Case is quiet today."), "Case is quiet today.")
        finally:
            tars_threads.all_rows = real

    def test_body_unreachable_is_not_a_camera_fault(self):
        import tars_local
        self.assertFalse(tars_local.claims_action("[beat] Initiating sequence."))


class EchoOfHimselfTests(unittest.TestCase):
    def test_his_own_words_coming_back_are_ignored(self):
        import time as _t
        import tars_voice
        v = tars_voice.Voice.__new__(tars_voice.Voice)
        now = _t.monotonic()
        v.said_recent = [(now, "Almost.", True), (now, "Yes?", False),
                         (now, "My apologies. I have not actually performed a system reboot. I was merely "
                               "expressing my confusion regarding our progress.", False)]
        self.assertTrue(v.heard_himself("Almost."))
        self.assertTrue(v.heard_himself("Apologies, I have not actually performed a system of it, "
                                        "I was nearly expressing my confusion regarding our progress, stan-"))
        self.assertFalse(v.heard_himself("No, you're literally talking to yourself"))
        self.assertFalse(v.heard_himself("interrupting cow"))
        self.assertFalse(v.heard_himself("yes"))            # G answering his "Yes?"


class GroupStartTests(unittest.TestCase):
    def test_he_can_start_the_group_chat(self):
        import tars_chat_app as app
        sent, wrote = [], []
        real = (app.sibling_on, app._local_json, tars_threads.tars_transcript.write)
        app.sibling_on = lambda key: True
        app._local_json = lambda port, path, body=None, timeout=2.0: sent.append(body) or {"ok": True}
        tars_threads.tars_transcript.write = lambda who, text, kind="said": wrote.append((who, kind))
        try:
            self.assertIn("CASE", tars_threads.post_group("CASE, the legs ship Thursday."))
        finally:
            app.sibling_on, app._local_json, tars_threads.tars_transcript.write = real
        self.assertEqual(wrote, [("TARS", "group")])
        self.assertEqual((sent[0]["who"], sent[0]["chat"]), ("TARS", "both"))

    def test_he_can_send_a_picture_with_it(self):
        import tempfile
        import tars_chat_app as app
        import tars_robot
        import tars_shared
        sent, wrote = [], []
        real = (app.sibling_on, app._local_json, tars_threads.tars_transcript.write, tars_robot.SHARED)
        app.sibling_on = lambda key: True
        app._local_json = lambda port, path, body=None, timeout=2.0: sent.append(body) or {"ok": True}
        tars_threads.tars_transcript.write = lambda who, text, kind="said": wrote.append(text)
        tars_robot.SHARED = tempfile.mkdtemp()
        try:
            tars_threads.post_group("CASE, look at this: G's on the ladder.", picture=b"\xff\xd8jpeg")
            jpeg, meta = tars_shared.latest_for("case")
        finally:
            app.sibling_on, app._local_json, tars_threads.tars_transcript.write, tars_robot.SHARED = real
        self.assertEqual(jpeg, b"\xff\xd8jpeg")
        self.assertEqual(meta["from"], "TARS")
        self.assertIn("ladder", meta["text"])
        self.assertIn("shared_picture()", sent[0]["note"])
        self.assertIn("[sent a picture]", wrote[0])

    def test_no_picture_yet(self):
        import tempfile
        import tars_robot
        import tars_shared
        real = tars_robot.SHARED
        tars_robot.SHARED = tempfile.mkdtemp()
        try:
            self.assertIsNone(tars_shared.latest_for("case"))
        finally:
            tars_robot.SHARED = real

    def test_his_own_group_line_is_in_the_group_chat(self):
        rows = [("tars", "19:20:00  TARS (group): CASE, the legs ship Thursday."),
                ("case", "19:20:01  TARS (group): CASE, the legs ship Thursday."),
                ("case", "19:20:05  CASE: Good news, TARS.")]
        self.assertEqual(tars_threads.threads(rows), ["both", "skip", "both"])

    def test_case_reads_about_tars_as_the_other_robot(self):
        import re as _re
        text = "## The group chat with CASE. TARS talks to CASE."
        out = _re.sub(r"\b(TARS|CASE)\b(?!-AI)", lambda m: "CASE" if m.group(1) == "TARS" else "TARS", text)
        self.assertEqual(out, "## The group chat with TARS. CASE talks to TARS.")
