"""TARS's wondering list: what he wants to know, and how badly (1-10)."""
import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_wonder  # noqa: E402

T = dt.datetime(2026, 12, 17, 15, 0)


class WonderTests(unittest.TestCase):
    def setUp(self):
        os.environ["TARS_WONDER_FILE"] = os.path.join(tempfile.mkdtemp(), "wonders.json")

    def tearDown(self):
        os.environ.pop("TARS_WONDER_FILE", None)

    def test_rating_decides_what_happens(self):
        self.assertIn("as soon as he's free", tars_wonder.add("Is that a stair edge?", 10, "near it", T))
        self.assertIn("next good chance", tars_wonder.add("What's the grey box?", 7, "", T))
        self.assertIn("wait", tars_wonder.add("What's G's favourite song?", 2, "", T))
        self.assertEqual([w["urgency"] for w in tars_wonder.current(T)], [10, 7, 2])   # most wanted first
        self.assertEqual(tars_wonder.urgent_to_ask(T)["q"], "Is that a stair edge?")
        self.assertIn("10/10: Is that a stair edge?", tars_wonder.for_prompt(T))
        with self.assertRaises(ValueError):
            tars_wonder.add("", 5)

    def test_wanting_fades_by_its_score(self):
        tars_wonder.add("low", 2, "", T)
        tars_wonder.add("mid", 7, "", T)
        later = T + dt.timedelta(days=3)
        self.assertEqual([w["q"] for w in tars_wonder.current(later)], ["mid"])
        self.assertEqual(tars_wonder.current(T + dt.timedelta(days=8)), [])

    def test_urgent_asks_are_limited_and_spaced(self):
        tars_wonder.add("one?", 10, "", T)
        tars_wonder.add("two?", 9, "", T)
        tars_wonder.mark_urgent_asked("one?", T)
        self.assertIsNone(tars_wonder.urgent_to_ask(T + dt.timedelta(minutes=5)))    # too soon after
        self.assertEqual(tars_wonder.urgent_to_ask(T + dt.timedelta(minutes=11))["q"], "two?")
        many = [T - dt.timedelta(hours=h) for h in range(1, 5)]
        self.assertIsNone(tars_wonder.urgent_to_ask(T + dt.timedelta(minutes=11), log=many))  # daily cap

    def test_answered_takes_it_off(self):
        tars_wonder.add("What's the grey box on the bench?", 6, "", T)
        self.assertIn("isn't on your list", tars_wonder.answered("nothing like it", T))
        self.assertIn("Off your list", tars_wonder.answered("grey box", T))
        self.assertEqual(tars_wonder.current(T), [])

    def test_asked_waits_a_day_for_the_answer(self):
        tars_wonder.add("What's that?", 6, "", T, asked=True)
        self.assertIsNone(tars_wonder.urgent_to_ask(T))
        self.assertIn("waiting for an answer", tars_wonder.describe(T + dt.timedelta(hours=2)))
        self.assertEqual(tars_wonder.current(T + dt.timedelta(hours=25)), [])


class InterruptTests(unittest.TestCase):
    """A 10 may interrupt a conversation; a 9 waits for a pause."""

    def setUp(self):
        os.environ["TARS_WONDER_FILE"] = os.path.join(tempfile.mkdtemp(), "wonders.json")
        from test_voice import Clock, FakeTars
        import tars_voice
        self.tars = FakeTars()
        self.clock = Clock()
        self.v = tars_voice.Voice(self.tars, claude_cmd="claude", run=None, clock=self.clock)
        self.v.session, self.v.last_turn = "s1", self.clock.t          # mid-conversation

    def tearDown(self):
        os.environ.pop("TARS_WONDER_FILE", None)

    def test_nine_waits_ten_interrupts(self):
        now = dt.datetime(2026, 12, 17, 14, 0)                         # not quiet hours
        tars_wonder.add("Can wait a moment?", 9, "", now)
        self.assertIsNone(self.v.ask_urgent(now))
        self.clock.t += 300                                            # a pause
        self.assertEqual(self.v.ask_urgent(now), "Can wait a moment?")
        self.v.last_turn = self.clock.t                                # talking again
        tars_wonder.add("Is that smoke?", 10, "", now)
        self.assertEqual(self.v.ask_urgent(now + dt.timedelta(minutes=11)), "Is that smoke?")
        self.assertEqual(self.tars.said[-1], ("Is that smoke?", "curiosity"))

    def test_quiet_hours_only_if_hes_talking_anyway(self):
        night = dt.datetime(2026, 12, 17, 23, 30)

        class I:
            settings = {"quiet_start": "21:00", "quiet_end": "08:00"}
        self.v.idle = I()
        tars_wonder.add("Was that the door?", 10, "", night)
        self.clock.t += 600                                            # nobody talking
        self.assertIsNone(self.v.ask_urgent(night))
        self.v.last_turn = self.clock.t                                # G is talking to him
        self.assertEqual(self.v.ask_urgent(night), "Was that the door?")


if __name__ == "__main__":
    unittest.main()
