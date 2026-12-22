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
        self.real = tars_threads.context
        tars_threads.context = lambda chat, current=None: f"<{chat}>"
        self.addCleanup(setattr, tars_threads, "context", self.real)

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
