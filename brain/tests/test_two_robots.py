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
            self.assertEqual(sent, [(47822, "/api/send", {"text": "CASE, status?"})])
            app.sibling_on = lambda key: False
            self.assertFalse(chat.send("CASE, hello")["ok"])
        finally:
            app.sibling_on, app._local_json = real_on, real_json


if __name__ == "__main__":
    unittest.main()
