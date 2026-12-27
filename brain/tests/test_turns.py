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


class HisOwnMindMovesTests(unittest.TestCase):
    def test_moves_are_his_own_minds_now(self):
        import tars_local
        import tars_local_tools
        for said in ("Okay, will you take a right turn now?", "take a step forward"):
            self.assertFalse(tars_local.needs_claude(said), said)
        self.assertIn("move", tars_local_tools.LOCAL_TOOLS)

    def test_never_moves_in_an_idle_moment(self):
        import tars_local_tools
        text, _ = tars_local_tools.run("move", {"name": "turn_right"}, idle=True)
        self.assertIn("no moving in an idle moment", text)

    def test_saying_he_moved_without_moving_is_a_claim(self):
        import tars_local
        for reply in ("Executing a right turn now.", "I am rotating to the right now.",
                      "I am initiating the forward step now."):
            self.assertTrue(tars_local.claims_action(reply), reply)
        self.assertFalse(tars_local.claims_action("[beat] Initiating sequence."))


class HearsTheOtherRobotTests(unittest.TestCase):
    ROWS = ["20:44:08  CASE (group): That would be a more accurate description of the data you provide. "
            "I will note that classification for my records.",
            "19:40:22  CASE (group): I will ensure my performance meets Gabe's expectations for both "
            "reliability and effectiveness. I have no further comments on this topic at this time."]

    def heard(self, text, hms):
        import datetime as dt
        import tars_voice
        return tars_voice.Voice.heard_other_robot(object(), text, rows=self.ROWS,
                                                  now=dt.datetime(2026, 12, 26, *hms))

    def test_case_on_the_speakers_isnt_g(self):
        self.assertEqual(self.heard("classification for my records", (20, 44, 23)), "CASE")
        self.assertEqual(self.heard("meets Gabe Now's expectations for both reliability and effectiveness, "
                                    "but I have no further comments on this topic at this time.", (19, 40, 35)), "CASE")

    def test_g_is_still_g(self):
        self.assertIsNone(self.heard("Hey TARS, what time is it", (20, 44, 23)))
        self.assertIsNone(self.heard("yes", (20, 44, 10)))                       # too short to tell
        self.assertIsNone(self.heard("classification for my records", (20, 50, 0)))  # too long ago

    def test_noise_made_into_words(self):
        import tars_voice
        self.assertTrue(tars_voice.babble("I hear you, I hear you, I hear you, I hear you,"))
        self.assertTrue(tars_voice.babble("the living room, totally not in yet, no, no, no, no, no, no, no"))
        self.assertFalse(tars_voice.babble("no no I said turn left"))
        self.assertFalse(tars_voice.babble("Thank you very much, thank you very much."))


class SayingNowTests(TurnTests):
    def test_the_other_robots_own_note_says_what_hes_saying(self):
        import tars_turns
        other = next(k for k in tars_robot.ROBOTS if k != tars_robot.KEY)
        with open(os.path.join(self.dir, f"speaking-{other}.json"), "w") as f:
            json.dump({"until": 1010.0, "text": "I will note that classification for my records.",
                       "who": "CASE"}, f)
        self.assertEqual(tars_turns.saying_now(clock=lambda: 1020.0),
                         [("CASE", "I will note that classification for my records.")])
        self.assertEqual(tars_turns.saying_now(clock=lambda: 1040.0), [])        # long finished

    def test_his_note_carries_his_words(self):
        self.go("Morning, Gabe.")
        with open(os.path.join(self.dir, f"speaking-{tars_robot.KEY}.json")) as f:
            note = json.load(f)
        self.assertEqual((note["text"], note["who"]), ("Morning, Gabe.", tars_robot.NAME))


class StartingUpLineTests(unittest.TestCase):
    def test_refused_means_his_program_is_starting(self):
        import tars_voice
        line = tars_voice.starting_up_line("Can't reach TARS at http://x ([WinError 10061] No connection "
                                           "could be made because the target machine actively refused it)")
        self.assertIn("starting up", line)
        self.assertIn("timed out", tars_voice.starting_up_line("Can't reach TARS (timed out)"))


class BackupAddressTests(unittest.TestCase):
    def test_uses_the_backup_only_while_his_main_address_wont_answer(self):
        import tars_client
        t = [0.0]
        said = []
        tars = tars_client.Tars("http://192.168.50.180:8080", backups=["http://192.168.50.181:8080"],
                                clock=lambda: t[0], log=said.append)
        up = {"http://192.168.50.180:8080": False, "http://192.168.50.181:8080": True}

        def at(url, *a, **k):
            if not up[url]:
                raise tars_client._Unreachable(f"Can't reach TARS at {url}")
            return {"at": url}
        tars._request_at = at
        self.assertEqual(tars.status(), {"at": "http://192.168.50.181:8080"})
        self.assertEqual(tars.url, "http://192.168.50.181:8080")
        self.assertIn("reached him at http://192.168.50.181:8080", said[-1])
        up["http://192.168.50.180:8080"] = True
        self.assertEqual(tars.status()["at"], "http://192.168.50.181:8080")    # not checked yet
        t[0] += 200
        self.assertEqual(tars.status()["at"], "http://192.168.50.180:8080")    # back on his main
        self.assertEqual(tars.url, "http://192.168.50.180:8080")

    def test_neither_answering_is_still_a_plain_error(self):
        import tars_client
        tars = tars_client.Tars("http://a:8080", backups=["http://b:8080"], log=lambda *_: None)
        tars._request_at = lambda url, *a, **k: (_ for _ in ()).throw(tars_client._Unreachable("no " + url))
        with self.assertRaises(tars_client.TarsError):
            tars.status()

    def test_no_backup_set_means_the_main_address_only(self):
        import tars_client
        with mock.patch.dict(os.environ, {"TARS_URL_BACKUP": ""}):
            self.assertEqual(tars_client.Tars("http://a:8080").backups, [])


class BackupIsOnlyTarsTests(unittest.TestCase):
    def test_cases_brain_never_uses_tars_backup(self):
        import tars_client
        env = {"TARS_URL": "http://case.local:8080", "TARS_URL_BACKUP": "http://192.168.50.182:8080",
               "TARS_ROBOT": "case"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(tars_client.backup_env(), "CASE_URL_BACKUP")
            self.assertEqual(tars_client.Tars("http://case.local:8080").backups, [])
        env["TARS_ROBOT"] = "tars"
        env["TARS_URL"] = "http://192.168.50.180:8080"
        with mock.patch.dict(os.environ, env):
            self.assertEqual(tars_client.Tars().backups, ["http://192.168.50.182:8080"])
