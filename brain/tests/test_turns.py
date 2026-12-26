import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_robot  # noqa: E402
import tars_turns  # noqa: E402


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p = mock.patch.object(tars_robot, "shared", lambda *parts: os.path.join(self.dir, *parts))
        self.p.start()
        self.t = [1000.0]
        self.slept = []

    def tearDown(self):
        self.p.stop()

    def other_talking_until(self, until):
        other = next(k for k in tars_robot.ROBOTS if k != tars_robot.KEY)
        with open(os.path.join(self.dir, f"speaking-{other}.json"), "w") as f:
            json.dump({"until": until}, f)

    def go(self, text, filler=False):
        return tars_turns.before_speaking(text, filler, clock=lambda: self.t[0], sleep=self.slept.append)

    def test_a_filler_is_dropped_while_the_other_talks(self):
        self.other_talking_until(1005.0)
        self.assertFalse(self.go("Stand by.", filler=True))
        self.assertEqual(self.slept, [])

    def test_a_reply_waits_for_the_other_to_finish(self):
        self.other_talking_until(1004.0)
        self.assertTrue(self.go("Morning, Gabe."))
        self.assertEqual(self.slept, [4.0])

    def test_nobody_talking_goes_straight_away_and_leaves_a_note(self):
        self.assertTrue(self.go("Morning, Gabe.", filler=True))
        self.assertEqual(self.slept, [])
        until = tars_turns.speaking_until(tars_robot.KEY, clock=lambda: self.t[0])
        self.assertAlmostEqual(until - 1000.0, tars_turns.line_seconds("Morning, Gabe."))

    def test_an_old_note_is_ignored(self):
        self.other_talking_until(900.0)
        self.assertTrue(self.go("Stand by.", filler=True))


if __name__ == "__main__":
    unittest.main()


class PcVoiceLeavesANoteTests(TurnTests):
    def test_a_reply_on_the_pc_speakers_leaves_a_note_too(self):
        import tars_client
        import tars_pc_voice
        import tars_voice
        spoke = []
        with mock.patch.object(tars_client, "TURNS", True), \
                mock.patch.object(tars_pc_voice, "settings", lambda: {"voice_here": True, "voice_muted": False}), \
                mock.patch.object(tars_pc_voice, "speak", lambda *a, **k: spoke.append(a[0])):
            tars_voice.Voice.speak_here(object(), "Hey Gabe, welcome back.")
        self.assertEqual(spoke, ["Hey Gabe, welcome back."])
        self.assertTrue(os.path.exists(os.path.join(self.dir, f"speaking-{tars_robot.KEY}.json")))


class ConsoleTests(unittest.TestCase):
    def test_a_word_the_log_cant_hold_doesnt_crash_him(self):
        import io
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", out):
            tars_robot._safe_console()
            print("You:    \u3053\u3093\u306b\u3061\u306f", flush=True)
        self.assertIn(b"You:    ?????", raw.getvalue())


class MovesGoToClaudeTests(unittest.TestCase):
    def test_moves_and_their_go_aheads_go_to_claude(self):
        import tars_local
        for said in ("Okay, will you take a right turn now?", "ok one right turn please", "take a left turn"):
            self.assertTrue(tars_local.needs_claude(said), said)
        self.assertFalse(tars_local.needs_claude("turn the volume down"))
        for said in ("You're clear, go ahead", "ok do it", "yes please", "go for it bud"):
            self.assertTrue(tars_local.go_ahead(said), said)
        self.assertFalse(tars_local.go_ahead("ok what's the weather like"))

    def test_saying_he_moved_without_moving_is_a_claim(self):
        import tars_local
        for reply in ("Executing a right turn now.", "I am rotating to the right now.",
                      "I am initiating the forward step now."):
            self.assertTrue(tars_local.claims_action(reply), reply)
        self.assertFalse(tars_local.claims_action("[beat] Initiating sequence."))
