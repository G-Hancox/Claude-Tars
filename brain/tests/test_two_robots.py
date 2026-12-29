"""TARS's chat window with CASE in it: one conversation in time order, routing by name."""
import os
import tempfile
import unittest

import tars_chat_app as app
import tars_robot


class TwoRobotTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.environ["TARS_SIBLINGS_HOME"] = self.home
        self.addCleanup(os.environ.pop, "TARS_SIBLINGS_HOME", None)
        self.tars_lines = ["10:00:01  G (chat): Morning", "10:00:03  TARS: Morning, G.",
                           "10:00:09  TARS: CASE is still a rumor."]
        self.case_lines = ["10:00:05  G (chat): CASE, you there?", "10:00:06  CASE: I'm here."]
        d = os.path.join(self.home, tars_robot.ROBOTS["case"]["folder"], "transcripts")
        os.makedirs(d)
        import datetime as dt
        with open(os.path.join(d, f"{dt.date.today().isoformat()}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(self.case_lines) + "\n")
        self.real_read = app.read_day
        app.read_day = lambda day=None: list(self.tars_lines)
        self.addCleanup(setattr, app, "read_day", self.real_read)

    def test_one_conversation_in_time_order(self):
        rows = app.merged_day(siblings=["case"])
        self.assertEqual([ln[10:] for _, ln in rows],
                         ["G (chat): Morning", "TARS: Morning, G.", "G (chat): CASE, you there?",
                          "CASE: I'm here.", "TARS: CASE is still a rumor."])
        self.assertEqual([k for k, _ in rows], ["tars", "tars", "case", "case", "tars"])

    def test_the_log_marks_what_was_said_to_case(self):
        chat = app.ChatApp(voice=None, tars=None)
        chat.sibling_shown = lambda key: True
        out = chat.log(None, 0, wait=0)
        said_to_case = [i for i in out["items"] if i.get("to") == "CASE"]
        self.assertEqual([i["text"] for i in said_to_case], ["CASE, you there?"])
        self.assertEqual(out["total"], 5)
        self.assertEqual(chat.log(None, 5, wait=0)["items"], [])     # nothing new after the end

    def test_who_a_message_is_for(self):
        self.assertEqual(app.addressed("CASE, what do you think?"), ["case"])
        self.assertEqual(app.addressed("hey case how's it going"), ["case"])
        self.assertEqual(app.addressed("You two, quiet down"), ["tars", "case"])
        self.assertEqual(app.addressed("in case it rains, close the door"), ["tars"])
        self.assertEqual(app.addressed("what time is it"), ["tars"])

    def test_case_message_goes_to_his_brain(self):
        sent = []
        real_on, real_json = app.sibling_on, app._local_json
        app.sibling_on = lambda key: True
        app._local_json = lambda port, path, body=None, timeout=2.0: sent.append((port, path, body)) or {"ok": True}
        try:
            chat = app.ChatApp(voice=None, tars=None)
            self.assertEqual(chat.send("CASE, status?"), {"ok": True, "via": "case"})
            self.assertEqual(sent, [(52822, "/api/send", {"text": "CASE, status?", "to": "case"})])
            app.sibling_on = lambda key: False
            self.assertFalse(chat.send("CASE, hello")["ok"])
        finally:
            app.sibling_on, app._local_json = real_on, real_json


if __name__ == "__main__":
    unittest.main()


class CaseColumnTests(unittest.TestCase):
    """CASE's column mirrors TARS's: all his panels come through, his camera and buttons too."""

    def setUp(self):
        self.real = (app.sibling_on, app._local_json, app._local_bytes)
        self.addCleanup(self._restore)
        app.sibling_on = lambda key: True

    def _restore(self):
        app.sibling_on, app._local_json, app._local_bytes = self.real

    def test_his_panel_stays_when_hes_off_saying_whether_hes_enabled(self):
        app.sibling_on = lambda key: False
        real = app.robot_enabled
        try:
            app.robot_enabled = lambda key: False
            chat = app.ChatApp(voice=None, tars=None)
            self.assertEqual(chat.siblings_state()["CASE"], {"online": False, "off": True, "enabled": False})
            app.robot_enabled = lambda key: True          # ticked in the tray, still starting
            self.assertTrue(chat.siblings_state()["CASE"]["enabled"])
        finally:
            app.robot_enabled = real

    def test_all_his_details_come_through(self):
        full = {"online": True, "asleep": False, "mode": "tars", "humor": 40, "honesty": 95,
                "sensors": {"floor_mm": 120, "ahead_mm": 800, "tilt_deg": 2},
                "photo": {"on": True, "last_photo": {"n": 3, "age_s": 12}},
                "systems": [{"part": "camera", "state": "ok", "detail": "fine"}],
                "wonders": [{"q": "Why lights?", "u": 5, "asked": False}],
                "idle_on": True, "idle_next": "15:10", "siblings": {"TARS": {}}}
        app._local_json = lambda port, path, body=None, timeout=2.0: dict(full)
        chat = app.ChatApp(voice=None, tars=None)
        chat.siblings_state()                       # asks in the background
        import time as _t
        for _ in range(50):
            if chat._sibs.get("case"):
                break
            _t.sleep(0.02)
        got = chat.siblings_state()["CASE"]
        for k in ("sensors", "photo", "systems", "wonders", "honesty", "idle_next"):
            self.assertEqual(got[k], full[k])
        self.assertNotIn("siblings", got)          # no loop back to TARS
        app._local_json = lambda *a, **k: (_ for _ in ()).throw(OSError("slow"))
        chat._sibs["case"] = (chat._sibs["case"][0] - 2, chat._sibs["case"][1])
        self.assertEqual(chat.siblings_state()["CASE"]["humor"], full["humor"])   # a slow answer keeps the panel

    def test_his_camera_and_buttons_go_to_his_brain(self):
        self.assertEqual(app.sibling_port_by_name("CASE"), 52822)
        self.assertEqual(app.sibling_port_by_name("case"), 52822)
        self.assertIsNone(app.sibling_port_by_name("TARS"))      # not a sibling of himself
        app.sibling_on = lambda key: False
        self.assertIsNone(app.sibling_port_by_name("CASE"))      # off in the tray


class ToButtonTests(unittest.TestCase):
    """The TARS / CASE / Both buttons above the box, so you don't have to type names."""

    def setUp(self):
        self.sent = []
        real = (app.sibling_on, app._local_json)
        self.addCleanup(lambda: (setattr(app, "sibling_on", real[0]), setattr(app, "_local_json", real[1])))
        app.sibling_on = lambda key: True
        self.bodies = []
        app._local_json = lambda port, path, body=None, timeout=2.0: (self.sent.append(port),
                                                                       self.bodies.append(body)) and {"ok": True}
        self.chat = app.ChatApp(voice=None, tars=None)
        self.here = []
        self.chat._send_here = lambda text, via="chat", who=None: self.here.append((text, via)) or {"ok": True, "via": "body"}

    def test_case_tab(self):
        self.assertEqual(self.chat.send("status?", to="case"), {"ok": True, "via": "case"})
        self.assertEqual((self.sent, self.here), ([52822], []))

    def test_tars_tab_stays_with_tars_even_if_case_is_named(self):
        self.chat.send("CASE is quiet today", to="tars")
        self.assertEqual((self.sent, self.here), ([], [("CASE is quiet today", "chat")]))

    def test_group_chat_no_name_is_both_tars_first(self):
        self.chat.send("lights out", to="both")
        self.assertEqual(self.sent, [52822])
        self.assertEqual(self.bodies[0]["wait_for"], "tars")       # CASE waits for TARS's answer
        self.assertEqual(self.here, [("lights out", "group")])

    def test_group_chat_by_name_only_he_answers(self):
        self.chat.send("CASE, is the door shut?", to="both")
        self.assertEqual((self.sent, self.here), ([52822], []))
        self.assertIsNone(self.bodies[0]["wait_for"])
        self.sent.clear(); self.bodies.clear()
        self.chat.send("TARS, what's the time?", to="both")
        self.assertEqual((self.sent, self.here), ([], [("TARS, what's the time?", "group")]))
        self.chat.send("y'all be quiet", to="both")
        self.assertEqual(self.sent, [52822])


class ThreadTests(unittest.TestCase):
    """Separate chats, like group chats on a phone: TARS, CASE, Both, and Live (out loud)."""

    def tag(self, rows):
        return app.threads([(k, ln) for k, ln in rows])

    def test_each_chat_keeps_its_own(self):
        rows = [("tars", "10:00:01  G (chat): hi TARS"), ("tars", "10:00:03  TARS: Hello."),
                ("case", "10:00:05  G (chat): hi CASE"), ("case", "10:00:06  CASE: Hi."),
                ("tars", "10:00:10  G (group): lights out"), ("case", "10:00:10  G (group): lights out"),
                ("tars", "10:00:12  TARS: Done."), ("case", "10:00:13  CASE: Okay."),
                ("tars", "10:01:00  G (voice): what time is it"), ("tars", "10:01:02  TARS: Ten."),
                ("tars", "10:05:00  TARS (idle moment): Chose nothing.")]
        self.assertEqual(self.tag(rows), ["tars", "tars", "case", "case", "both", "skip",
                                          "both", "both", "live", "live", "tars"])

    def test_a_switch_on_starts_fresh(self):
        rows = [("tars", "10:01:00  G (voice): hey"), ("tars", "10:02:00  PC: TARS switched on."),
                ("tars", "10:02:05  TARS: Back online.")]
        self.assertEqual(self.tag(rows), ["live", "tars", "tars"])

    def test_same_words_later_are_not_both(self):
        rows = [("tars", "10:00:01  G (chat): ok"), ("case", "10:05:00  G (chat): ok")]
        self.assertEqual(self.tag(rows), ["tars", "case"])


class AnswerAWonderTests(unittest.TestCase):
    def test_an_answer_from_the_wondering_panel_says_which_question(self):
        chat = app.ChatApp(voice=None, tars=None)
        got = {}
        chat._deliver = lambda text, chat_, via, wait_for=None, note=None, **k: got.update(
            text=text, note=note) or {"ok": True}
        chat.send("Your new TPU feet, bud.", "tars", answer_to="What's in the cardboard box?")
        self.assertEqual(got["text"], "Your new TPU feet, bud.")
        self.assertIn('answering your question "What\'s in the cardboard box?"', got["note"])
        self.assertIn('answered("What\'s in the cardboard box?")', got["note"])
