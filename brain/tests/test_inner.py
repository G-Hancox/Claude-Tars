"""How his day's gone, his own project, his habits, guesses, and asking to go."""
import datetime as dt
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_choices  # noqa: E402
import tars_explore as ex  # noqa: E402
import tars_house  # noqa: E402
import tars_inner as inner  # noqa: E402
import tars_voice  # noqa: E402

NOW = dt.datetime(2026, 12, 28, 20, 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        p = mock.patch.dict(os.environ, {"TARS_INNER_FOLDER": self.dir, "TARS_HOUSE_FOLDER": self.dir})
        p.start()
        self.addCleanup(p.stop)


class MoodTests(Base):
    def test_real_events_add_up_and_fade(self):
        self.assertEqual(inner.mood_for_prompt(NOW), "")
        for _ in range(3):
            inner.felt("fell over", -1.5, NOW)
        self.assertEqual(inner.mood(NOW)[0], "a rough day")
        self.assertIn("fell over (3 times)", inner.mood_for_prompt(NOW))
        self.assertEqual(inner.mood(NOW + dt.timedelta(hours=12))[0], "about even")
        self.assertEqual(inner.mood_for_prompt(NOW + dt.timedelta(hours=19)), "")

    def test_a_broken_file_is_just_no_mood(self):
        for junk in ("nope", "{}", '[1, {"t": "x"}, {"t": "2026-12-28T19:00"}]'):
            with open(os.path.join(self.dir, "mood.json"), "w") as f:
                f.write(junk)
            self.assertEqual(inner.mood_for_prompt(NOW), "")


class ProjectTests(Base):
    def test_he_starts_notes_and_ends_his_own(self):
        self.assertIn("no project", inner.project_for_prompt())
        self.assertRaises(ValueError, inner.project_note, "x")
        inner.project_start("find where Simon sleeps", "I never see him", NOW)
        self.assertRaises(ValueError, inner.project_start, "another")
        inner.project_note("not the trunk", NOW)
        self.assertIn("2026-12-28 not the trunk", inner.project_for_prompt())
        self.assertIn("find where Simon sleeps", inner.project_line())
        inner.project_done("behind the couch", NOW)
        self.assertIsNone(inner.project())
        with open(os.path.join(self.dir, "projects.txt"), encoding="utf-8") as f:
            self.assertIn("how it ended: behind the couch", f.read())


class HabitTests(Base):
    def look_back(self, reply, now=NOW, n=12):
        asked = []
        with mock.patch.object(tars_choices, "lines", lambda: ["d | x | picked: Kitchen | why: smells"] * n), \
                mock.patch.object(tars_house, "visits", lambda: [("d", "dark doorway", "why: w", "found: f", "")] * 3), \
                mock.patch.object(inner.tars_memory, "diary_add") as diary, mock.patch("tars_self.add") as changed:
            got = inner.notice_habits(lambda p: (asked.append(p), reply)[1], now, log=lambda s: None)
        return got, asked, diary, changed

    def test_once_a_week_from_a_true_count(self):
        good = ('{"notice": "I go for doorways.", "like_it": "I do.", "change": "I look at one chair a week."}', None)
        self.assertIsNone(self.look_back(("", "offline"))[0])          # tries again the next night
        got, asked, diary, changed = self.look_back(good)
        self.assertIn("doorway 3", asked[0])
        self.assertIn("kitchen 12", asked[0])
        diary.assert_called_once()
        changed.assert_called_once_with("I look at one chair a week.")
        self.assertEqual(self.look_back(good, NOW + dt.timedelta(days=6))[1], [])
        self.assertTrue(self.look_back(good, NOW + dt.timedelta(days=8))[0])

    def test_nothing_to_notice_is_fine(self):
        self.assertEqual(self.look_back(("x", None), n=2)[1], [])      # too little to go on
        got, _, diary, changed = self.look_back(('{"notice": "nothing"}', None))
        self.assertIsNone(got)
        diary.assert_not_called()
        changed.assert_not_called()

    def test_going_to_see_things_is_choosing(self):
        visits = [("d", "chest", "why: w", "found: f", "")] * 3
        self.assertIn("each one your own pick: 3", inner.tally([], visits))
        self.assertNotIn("0", inner.tally([], visits).replace("let go of 0", ""))
        self.assertIn("asked to pick an answer to: 1;", inner.tally(["d | x | picked: a | why: b"], visits))

    def again(self, old, listed=("(2027-01-01) I would start choosing.",), count=None):
        """Looking back after the wrong count: (the prompt, what was added, what was dropped)."""
        inner._write("habits.json", {"last": "2027-01-01T03:22", **({"count": count} if count else {})})
        asked, log = [], []
        reply = json.dumps({"notice": "I go for chests.", "like_it": "I do.", "change": "", "old": old})
        with mock.patch.object(tars_choices, "lines", lambda: []), \
                mock.patch.object(tars_house, "visits", lambda: [("d", "chest", "why: w", "found: f", "")] * 18), \
                mock.patch.object(inner.tars_memory, "diary_add"), mock.patch("tars_self.items", lambda *a: list(listed)), \
                mock.patch("tars_self.add", return_value="Noted: that's part of you now.") as add, mock.patch("tars_self.drop") as drop:
            for _ in range(2):              # once only
                inner.notice_habits(lambda p: (asked.append(p), (reply, None))[1], dt.datetime(2027, 1, 3, 3, 5), log=log.append)
        self.assertLessEqual(len(asked), 1)
        return asked, [c.args[0] for c in add.call_args_list], [c.args[0] for c in drop.call_args_list]

    def test_he_gets_another_look_after_the_wrong_count(self):
        asked, added, dropped = self.again("keep")
        self.assertIn('"I would start choosing."', asked[0])
        self.assertIn("made 0", asked[0])
        self.assertEqual((added, dropped), ([], []))
        self.assertEqual(self.again("drop")[1:], ([], ["I would start choosing."]))
        self.assertEqual(self.again("I pick what I go and see.")[1:], (["I pick what I go and see."], ["I would start choosing."]))
        for nonsense in ("", None, 7):
            self.assertEqual(self.again(nonsense)[1:], ([], []))
        asked, added, dropped = self.again("drop", listed=())       # G already took it off
        self.assertNotIn("who you're becoming", asked[0])
        self.assertEqual(dropped, [])
        self.assertEqual(self.again("drop", count=inner.COUNT)[0], [])      # told right the first time: wait the week


class GuessTests(Base):
    def test_he_isnt_shown_his_guess_while_looking_and_is_told_the_truth_after(self):
        seen, said = [], []
        mind = types.SimpleNamespace(
            ask_with_tools=lambda p, s="", **k: (seen.append(p + s), ("It's open and empty.", None, []))[1],
            ask=lambda p, s="", **k: ('{"right": "no", "say": "Empty. So much for that."}', None))
        e = ex.Explorer(None, mind, said.append)
        e._go_after({"after": "trunk", "why": "curious", "guess": "it's locked", "state": "there", "go": "forward", "count": 1,
                     "hazard": False, "things": [{"name": "trunk", "where": "middle", "near": True}]}, b"jpg", None)
        self.assertNotIn("locked", seen[0])
        self.assertEqual(tars_house.visits()[0][4], "guessed: it's locked (wrong)")
        self.assertIn("not what you expected", tars_house.visits_for_prompt())
        self.assertIn("trunk wasn't what you expected", inner.mood_for_prompt())


class AskingTests(Base):
    def voice(self):
        v = tars_voice.Voice.__new__(tars_voice.Voice)
        v.t, v.idle, v.from_robot = 0, None, None
        v.clock = lambda: v.t
        v.current_persona = lambda: {"humor": 75}
        v.started = []
        v.practice = v.walking = types.SimpleNamespace(active=lambda: False)
        v.explorer = types.SimpleNamespace(active=lambda: bool(v.started), just_explored=lambda: False, stop=lambda: None,
                                           start=lambda m, h: (v.started.append(m), "Going.")[1])
        return v

    def test_only_a_yes_straight_after_he_asked_sends_him(self):
        ask = "I keep thinking about that doorway. Can I go look at it?"
        v = self.voice()
        v.note_asked_to_go(ask)
        self.assertEqual(v.explore_command("yeah go ahead"), "Going.")
        self.assertIn("doorway", v.explorer.wanted)
        for words, wait in (("no", 0), ("yes but not now", 0), ("what time is it", 0), ("yes", 3600)):
            v = self.voice()
            v.note_asked_to_go(ask)
            v.t = wait
            self.assertIsNone(v.explore_command(words), words)
            self.assertIsNone(v.explore_command("yes"), "a later yes is about something else")
        self.assertIsNone(self.voice().explore_command("yes"))

    def test_what_counts_as_asking(self):
        for s in ("May I explore the hallway?", "Mind if I take a look around?", "Want me to go check the kitchen?"):
            self.assertTrue(ex.ASKS_TO_GO.search(s), s)
        for s in ("Could you go check the stove?", "Did you go look at it?", "Can I help?", "I went to look."):
            self.assertFalse(ex.ASKS_TO_GO.search(s), s)


class StartTests(unittest.TestCase):
    """Dec 29: his hello took a minute (a cold mind, and he thought his own greeting over)."""

    def test_only_what_was_said_to_him_gets_thought_over(self):
        for raw, thinks in ((None, False), ("do you want your body on tonight?", True), ("hello", False)):
            v = tars_voice.Voice(mock.Mock(url="http://127.0.0.1:9"))
            v.raw_text, v.fillers, got = raw, mock.Mock(), {}
            v.local = mock.Mock(ready=lambda: True)
            v.local.ask_with_tools = lambda *a, **k: (got.update(k), ("Hello.", None, []))[1]
            v.ask_local((raw or tars_voice.GREETING), {"mode": "tars", "humor": 75, "honesty": 90})
            self.assertEqual((bool(got), bool(got.get("think"))), (True, thinks), raw)

    def test_his_mind_loads_while_the_pi_is_still_starting(self):
        tries, woke = [], []
        def heard(*a, **k):
            tries.append(1)
            if len(tries) < 4:
                raise tars_voice.TarsError("off")
            return 7, None, None
        up = iter([False, True])
        with mock.patch.object(tars_voice, "pi_is_up", lambda url: next(up)), \
                mock.patch.object(tars_voice.time, "sleep", lambda s: None):
            got = tars_voice.wait_for_tars(mock.Mock(next_heard=heard, url="http://x"), quiet=True, waking=lambda: woke.append(1))
        self.assertEqual((got, woke), (7, [1]))

    def test_loading_sends_no_question_and_respects_the_off_switch(self):
        import tars_local
        m, sent = tars_local.Local(), []
        m.post = lambda path, body, timeout: (sent.append(body), {"done": True})[1]
        with mock.patch.object(tars_local, "settings", lambda *a: {"on": True, "model": "m"}):
            self.assertTrue(m.load())
        self.assertEqual((sent[0]["messages"], sent[0]["options"]["num_ctx"]), ([], 16384))
        with mock.patch.object(tars_local, "settings", lambda *a: {"on": False, "model": "m"}):
            self.assertFalse(m.load())
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
