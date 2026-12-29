import datetime as dt
import os
import tempfile
import threading
import types
import unittest
from unittest import mock

import tars_choices as ch
import tars_voice

T = dt.datetime(2026, 12, 28, 21, 54)


class Mind:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def ready(self):
        return True

    def ask(self, text, system="", **kw):
        self.asked.append((text, system))
        return self.replies.pop(0), None


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.file = os.path.join(tempfile.mkdtemp(), "choices.txt")
        p = mock.patch.dict(os.environ, {"TARS_CHOICES_FILE": self.file})
        p.start()
        self.addCleanup(p.stop)

    def test_kept_as_plain_text_one_line_each(self):
        ch.add("body on\nor off | overnight", "off", "nothing to do", now=T)
        ch.add("couch or chair", "[soft] couch", now=T)
        with open(self.file, encoding="utf-8") as f:
            got = f.read().splitlines()
        self.assertTrue(got[0].startswith("#"))
        self.assertEqual(got[1], "2026-12-28 21:54 | body on or off / overnight | picked: off | why: nothing to do")
        self.assertIn("picked: couch | why: didn't say", got[2])                  # never a made-up reason
        self.assertRaises(ValueError, ch.add, "x", "")

    def test_he_picks_fresh_but_can_look_back_and_the_line_says_so(self):
        self.assertIn("No choices", ch.look_back("overnight", now=T))
        ch.add("keep the body on overnight, or off", "on", now=T)
        ch.add("couch or chair", "couch", now=T)
        self.assertNotIn("looked back", " ".join(ch.lines()))
        self.assertNotIn("overnight", ch.FOR_PROMPT)                # not put in front of him
        self.assertIn("picked: on", ch.look_back("body on tonight?", now=T))
        ch.add("body on or off", "off", now=T + dt.timedelta(minutes=2))
        ch.add("tea or coffee", "tea", now=T + dt.timedelta(minutes=3))
        self.assertEqual(["looked back" in ln for ln in ch.lines()], [False, False, True, False])
        ch.look_back("", now=T)
        ch.add("red or blue", "red", now=T + dt.timedelta(hours=1))
        self.assertNotIn("looked back", ch.lines()[-1])             # long ago doesn't count

    def test_reading_an_exchange_back(self):
        m = Mind('```json\n{"choice": true, "about": "body on or off tonight", "picked": "off", "why": ""}\n```',
                 '{"choice": false}', '{"choice": true, "about": "a or b", "picked": "None", "why": ""}')
        self.assertEqual(ch.note_from("on or off?", "Off.", m, now=T)[1], "off")
        self.assertIsNone(ch.note_from("turn left", "Done.", m))
        self.assertIsNone(ch.note_from("turn left", "Done.", m))
        self.assertEqual(len(ch.lines()), 1)

    def test_which_exchanges_are_worth_reading(self):
        for said, reply in (("do you want me to power you back up or do you want your body off?", "Off is fine."),
                            ("what should we name the printer", "Dave."), ("its up to you", "Left, then."),
                            ("nice day", "I'd rather be exploring.")):
            self.assertTrue(ch.worth_reading(said, reply), said)
        for said, reply in (("what time is it", "Nine."), ("turn left", "Done."), ("do you want a hat", None)):
            self.assertFalse(ch.worth_reading(said, reply), said)

    def test_only_a_choice_of_his_own_is_thought_over(self):
        for said in ("do you want your body on tonight?", "would you rather walk or sit", "it's up to you", "whats your favourite room"):
            self.assertTrue(ch.up_to_him(said), said)
        for said in ("turn left", "what time is it", "should i order the sensor", "go explore"):
            self.assertFalse(ch.up_to_him(said), said)

    def keep(self, mind, kept=0, robot=None):
        me = types.SimpleNamespace(from_robot=robot, local=mind)
        t = tars_voice.Voice.keep_choice(me, "do you want to stay on?", "I'd rather stay on.", kept, [("hi", "hey")])
        if isinstance(t, threading.Thread):
            t.join(5)
        return t

    def test_kept_after_a_conversation_unless_he_did_it_himself(self):
        yes = '{"choice": true, "about": "stay on or not", "picked": "stay on", "why": ""}'
        self.keep(Mind(yes))
        self.assertEqual(len(ch.lines()), 1)
        self.assertIsNone(self.keep(Mind(yes), kept=0))              # one was kept during the answer
        self.assertIsNone(self.keep(Mind(yes), kept=1, robot="CASE"))
        self.keep(Mind(), kept=1)                                    # his mind failing is no trouble
        self.assertEqual(len(ch.lines()), 1)

    def test_kept_with_his_body_off_too(self):
        v = mock.MagicMock(recent=[], from_robot=None)
        v.lock = threading.Lock()
        v.ask_claude.return_value = ("I'd rather stay on.", None)
        with mock.patch.object(tars_voice.tars_transcript, "write"):
            tars_voice.Voice.offline_reply(v, "body on or off?")
        self.assertEqual(v.keep_choice.call_args[0], ("body on or off?", "I'd rather stay on.", 0, []))

    def test_his_own_mind_and_claude_have_the_tools(self):
        import tars_local_tools as lt
        for n in ("chose", "my_choices"):
            self.assertIn(n, lt.LOCAL_TOOLS)
            self.assertIn("mcp__tars__" + n, tars_voice.ALLOWED)
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("no mcp here")
        self.assertIn("record", lt.run("chose", {"about": "a or b", "picked": "a"})[0])
        self.assertIn("picked: a", lt.run("my_choices", {})[0])


if __name__ == "__main__":
    unittest.main()
