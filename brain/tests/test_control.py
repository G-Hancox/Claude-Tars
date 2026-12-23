"""The Control Center: its training progress, its buttons and its little server."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_control  # noqa: E402


class FakeState:
    def __init__(self):
        self.calls, self.message, self.power, self.mode = [], None, "awake", "tars"
        self.on_robots = {"tars": True, "case": False}

    def __getattr__(self, name):          # any action: record it
        if name.startswith("_"):
            raise AttributeError(name)
        def call(*a, **k):
            for v in k.values():
                if callable(v):
                    v("question?")        # the page asked already: answers are pre-filled
            self.calls.append((name, a))
            self.message = name
        return call

    def robot_on(self, key):
        return self.on_robots[key]

    def people_list(self):
        return ["Gabe"]

    def idle_enabled(self):
        return True

    def chat_on_power_on(self):
        return False

    def gaming(self):
        return False

    def refresh(self):
        return self.power


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.dir = os.path.join(self.home, ".claude_case", "voice-training")
        os.makedirs(os.path.join(self.dir, "dataset"))
        with open(os.path.join(self.dir, "dataset", "metadata.csv"), "w") as f:
            f.write("a|hi\nb|there\n")
        tars_control._rates.clear()

    def log(self, text):
        with open(os.path.join(self.dir, "train.log"), "w") as f:
            f.write(text)
        return os.path.getmtime(os.path.join(self.dir, "train.log"))

    def test_nothing_yet(self):
        t = tars_control.training("case", home=self.home)
        self.assertFalse(t["running"])
        self.assertIsNone(t["epoch"])
        self.assertEqual(t["clips"], 2)

    def test_running_with_time_left(self):
        m = self.log("Up to 3000 epochs. Watch it\nEpoch 10: 100%|###| 20/20\rEpoch 11:  50%|#| 10/20")
        t = tars_control.training("case", now=m + 5, home=self.home)
        self.assertTrue(t["running"])
        self.assertEqual((t["epoch"], t["epochs"]), (11, 3000))
        self.log("Up to 3000 epochs.\nEpoch 21: 5%")
        t = tars_control.training("case", now=m + 105, home=self.home)
        self.assertEqual(t["left_s"], (3000 - 21) * 10)      # 10 rounds in 100 s

    def test_stopped_when_quiet(self):
        m = self.log("Up to 3000 epochs.\nEpoch 40: 5%")
        t = tars_control.training("case", now=m + 600, home=self.home)
        self.assertFalse(t["running"])
        self.assertEqual(t["epoch"], 40)

    def test_finished(self):
        m = self.log("Up to 3000 epochs.\nEpoch 2999: 100%\nDone: C:\\x\\CASE.onnx and sample.wav.")
        t = tars_control.training("case", now=m + 5, home=self.home)
        self.assertTrue(t["finished"])
        self.assertFalse(t["running"])


class ButtonTests(unittest.TestCase):
    def test_simple_and_risky(self):
        s = FakeState()
        self.assertTrue(tars_control.do(s, {"action": "sleep"})["ok"])
        tars_control.do(s, {"action": "shutdown"})
        tars_control.do(s, {"action": "voice_train", "robot": "case"})
        names = [c[0] for c in s.calls]
        self.assertEqual(names, ["sleep", "body_action", "voice_job"])
        self.assertEqual(s.calls[1][1], ("tars", "shutdown"))
        tars_control.do(s, {"action": "reboot", "robot": "case"})       # CASE: the same buttons
        self.assertEqual(s.calls[-1], ("body_action", ("case", "reboot")))
        self.assertEqual(s.calls[2][1], ("train.sh", "case"))

    def test_people_need_names(self):
        s = FakeState()
        self.assertFalse(tars_control.do(s, {"action": "learn_new"})["ok"])
        self.assertFalse(tars_control.do(s, {"action": "rename", "name": "Gabe"})["ok"])
        self.assertTrue(tars_control.do(s, {"action": "rename", "name": "Gabe", "to": "G"})["ok"])
        self.assertEqual(s.calls[-1], ("rename_someone", ("Gabe",)))

    def test_tars_brain_cant_be_switched_off(self):
        self.assertFalse(tars_control.do(FakeState(), {"action": "robot_toggle", "robot": "tars"})["ok"])

    def test_unknown(self):
        self.assertFalse(tars_control.do(FakeState(), {"action": "launch_missiles"})["ok"])


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.state, self.opened = FakeState(), []
        self.server = tars_control.make_server(self.state, port=0, opener=lambda: self.opened.append(1))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()

    def req(self, path, body=None, origin=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                   data=None if body is None else json.dumps(body).encode())
        if origin:
            r.add_header("Origin", origin)
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.read()

    def test_page_and_state(self):
        self.assertIn(b"TARS // CTRL", self.req("/"))
        st = json.loads(self.req("/api/control/state"))
        self.assertEqual(st["power"], "awake")
        self.assertIn("case", st["training"])
        self.assertFalse(st["robots"]["case"]["brain"])

    def test_buttons_and_gear(self):
        out = json.loads(self.req("/api/control/do", {"action": "wake"}))
        self.assertTrue(out["ok"])
        self.req("/api/control/open", {}, origin="http://127.0.0.1:47812")   # the chat window's gear
        self.assertEqual(self.opened, [1])

    def test_other_websites_refused(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.req("/api/control/do", {"action": "shutdown"}, origin="https://evil.example")
        self.assertNotIn(("shut_down", ()), self.state.calls)


if __name__ == "__main__":
    unittest.main()
