"""TARS's own chat window: the little web app the brain serves on 127.0.0.1."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_chat_app  # noqa: E402
import tars_transcript  # noqa: E402
from tars_client import TarsError  # noqa: E402


class FakeTars:
    url = "http://192.168.50.180:8080"

    def __init__(self):
        self.off, self.asleep, self.mode, self.calls = False, False, "tars", []
        self.last = b"\xff\xd8lastpicture"
        self.snaps = 0

    def _check(self):
        if self.off:
            raise TarsError("can't reach TARS")

    def status(self):
        self._check()
        return {"asleep": self.asleep, "busy": False, "camera": True, "sensors": None,
                "persona": {"mode": self.mode, "humor": 75, "honesty": 90}}

    def persona(self, **changes):
        self._check()
        if "mode" in changes:
            self.mode = changes["mode"]
        return {"mode": self.mode, "humor": 75, "honesty": 90}

    def _request(self, method, path, body=None, **kw):
        self._check()
        self.calls.append((method, path, body))
        if path == "/last.jpg":
            return self.last
        if path == "/heard" and isinstance(body, dict):
            tars_transcript.write("G", body["text"], body.get("via", "phone"))
        return {"id": 1}

    def snapshot(self):
        self._check()
        self.snaps += 1
        self.last = b"\xff\xd8new%d" % self.snaps
        return self.last

    def listen(self, seconds):
        self._check()
        return b"RIFFfake"

    def sleep(self):
        self._check()
        self.asleep = True

    def wake(self):
        self.asleep = False

    def stop(self):
        self.calls.append(("POST", "/stop", None))

    def shutdown(self):
        self.calls.append(("POST", "/shutdown", None))


class FakeVoice:
    thinking = False
    idle = None

    def __init__(self):
        self.offline = []
        self.fresh = 0

    def offline_reply(self, text, via="chat", who=None):
        self.offline.append(text)
        tars_transcript.write("G", text, "chat")
        tars_transcript.write("TARS", "Body's off, but I'm here.", "pc")

    def new_conversation(self):
        self.fresh += 1


class ChatAppTests(unittest.TestCase):
    def setUp(self):
        tars_transcript.FOLDER = tempfile.mkdtemp()
        self.tars, self.voice = FakeTars(), FakeVoice()
        self.app = tars_chat_app.start(self.voice, self.tars, port=0)
        self.port = self.app.server.server_address[1]

    def tearDown(self):
        self.app.server.shutdown()
        self.app.server.server_close()

    def get(self, path, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read(), r.headers.get("Content-Type")

    def post(self, path, body, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **(headers or {})})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def test_fixing_a_misheard_line(self):
        import tars_hearing
        d = tempfile.mkdtemp()
        tars_hearing.FILE = os.path.join(d, "hearing.json")
        tars_hearing.CORRECTIONS = os.path.join(d, "corrections.jsonl")
        out = self.post("/api/fix", {"heard": "is jemma answering", "meant": "is Gemma answering"})
        self.assertEqual(out["learned"], [["jemma", "Gemma"]])
        self.assertNotIn("sent", out)
        self.assertEqual(tars_hearing.apply_fixes("jemma"), "Gemma")
        out = self.post("/api/fix", {"heard": "self cake", "meant": "self check", "ask": True})
        self.assertEqual(out["sent"]["ok"], True)                      # asked again, as typed
        self.assertIn(("POST", "/heard", {"text": "self check", "via": "chat"}), self.tars.calls)
        self.assertFalse(self.post("/api/fix", {"heard": "", "meant": "x"})["ok"])

    def test_serves_the_page_and_his_state(self):
        page, ctype = self.get("/")
        self.assertIn(b"Talk to TARS", page)
        self.assertTrue(ctype.startswith("text/html"))
        st = json.loads(self.get("/api/state")[0])
        self.assertTrue(st["online"])
        self.assertEqual(st["mode"], "tars")
        self.assertTrue(self.app.is_open())          # the page asked: it counts as open
        self.tars.off = True
        self.app.state_at = -1e9
        st = json.loads(self.get("/api/state")[0])
        self.assertTrue(st["online"] and st["shaky"])       # one missed check: a blip, not off
        self.app.last_ok -= 60                              # nothing for a minute: he's off
        self.app.state_at = -1e9
        self.assertFalse(json.loads(self.get("/api/state")[0])["online"])

    def test_thinking_shows_even_from_the_cache(self):
        self.assertFalse(self.app.status()["thinking"])
        self.voice.thinking = True                 # the status is still cached from just now
        self.assertTrue(self.app.status()["thinking"])

    def test_typed_message_goes_through_his_body_when_hes_on(self):
        self.assertEqual(self.post("/api/send", {"text": "  how's the print?  "}), {"ok": True, "via": "body"})
        self.assertIn(("POST", "/heard", {"text": "how's the print?", "via": "chat"}), self.tars.calls)
        log = json.loads(self.get("/api/log?after=0&wait=0")[0])
        self.assertEqual(log["items"][0]["who"], "G")
        self.assertEqual(log["items"][0]["label"], "chat")
        self.assertEqual(self.post("/api/send", {"text": "   "})["ok"], False)

    def test_pc_answers_when_his_body_is_off(self):
        self.tars.off = True
        self.app.state_at = -1e9
        self.app.last_ok = -1e9
        self.assertEqual(self.post("/api/send", {"text": "you there?"})["via"], "pc")
        for _ in range(100):
            items = json.loads(self.get("/api/log?after=0&wait=0")[0])["items"]
            if len(items) == 2:
                break
            time.sleep(0.05)
        self.assertEqual(self.voice.offline, ["you there?"])
        self.assertEqual(items[-1]["label"], "PC, body off")

    def test_log_waits_for_new_lines_and_skips_thinking_dots(self):
        tars_transcript.write("TARS", "…", "screen")
        tars_transcript.write("TARS", "First.", "said")
        first = json.loads(self.get("/api/log?after=0&wait=0")[0])
        self.assertEqual([i["text"] for i in first["items"]], ["First."])
        threading.Timer(0.5, tars_transcript.write, ("TARS", "Second.", "idle")).start()
        t0 = time.monotonic()
        nxt = json.loads(self.get(f"/api/log?after={first['total']}&wait=5")[0])
        self.assertLess(time.monotonic() - t0, 4)
        self.assertEqual(nxt["items"][0]["label"], "idle moment")

    def test_buttons(self):
        self.assertTrue(self.post("/api/action", {"name": "mode"})["ok"])
        self.assertEqual(self.tars.mode, "claude")
        self.assertTrue(self.post("/api/action", {"name": "sleep"})["ok"])
        self.assertTrue(self.tars.asleep)
        self.assertFalse(self.post("/api/action", {"name": "shutdown"})["ok"])   # needs the yes
        self.assertNotIn(("POST", "/shutdown", None), self.tars.calls)
        self.assertTrue(self.post("/api/action", {"name": "shutdown", "confirmed": True})["ok"])
        self.assertIn(("POST", "/shutdown", None), self.tars.calls)
        self.assertTrue(self.post("/api/action", {"name": "look"})["ok"])
        self.assertEqual(self.tars.calls[-1][2]["text"], tars_chat_app.LOOK)
        self.assertFalse(self.post("/api/action", {"name": "selfdestruct"})["ok"])
        jpg, ctype = self.get("/api/camera.jpg")
        self.assertEqual(ctype, "image/jpeg")
        self.assertEqual(jpg, b"\xff\xd8lastpicture")     # the last picture: no new one taken
        self.assertEqual(self.tars.snaps, 0)
        self.assertTrue(self.post("/api/action", {"name": "snap"})["ok"])
        self.assertEqual(self.get("/api/camera.jpg")[0], b"\xff\xd8new1")

    def test_other_websites_cant_use_it(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.post("/api/send", {"text": "hi"}, {"Origin": "https://evil.example"})
        self.assertEqual(e.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/api/state", {"Host": "attacker.example"})
        self.assertEqual(self.tars.calls, [])

    def test_parse(self):
        self.assertEqual(tars_chat_app.parse("14:02:11  TARS (idle moment): Looked. (why: quiet)"),
                         {"time": "14:02:11", "who": "TARS", "label": "idle moment",
                          "text": "Looked. (why: quiet)"})
        self.assertEqual(tars_chat_app.parse("09:00:00  PC: TARS switched on.")["label"], "")


if __name__ == "__main__":
    unittest.main()
