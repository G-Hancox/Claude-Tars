"""Sleep mode on the Pi: camera off, screen dark, limp; wakes on use or the wake word."""
import json
import os
import sys
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tars.sleep import Sleeper, SwitchableCamera  # noqa: E402
from tars.camera import MockCamera  # noqa: E402
from tars.config import Config  # noqa: E402
from tars.legs import Legs  # noqa: E402
from tars.pca9685 import MockPCA9685  # noqa: E402
from tars.server import make_server  # noqa: E402


class FakeDisplay:
    def __init__(self):
        self.paused = False

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False


class FakeLegs:
    released = 0

    def release(self):
        self.released += 1


class SleeperTests(unittest.TestCase):
    def setUp(self):
        self.made = []
        self.cam = SwitchableCamera(lambda: self.made.append(MockCamera()) or self.made[-1])
        self.display, self.legs = FakeDisplay(), FakeLegs()
        self.unused, self.busy = [0.0], [False]
        self.s = Sleeper(self.legs, self.cam, self.display, sleep_after_minutes=30,
                         unused_for=lambda: self.unused[0], busy=lambda: self.busy[0])

    def tearDown(self):
        self.cam.close()

    def test_sleep_turns_things_off_and_wake_turns_them_on(self):
        self.assertTrue(self.s.sleep())
        self.assertTrue(self.cam.closed)
        self.assertTrue(self.made[0].closed)           # the real camera is shut, not just hidden
        self.assertTrue(self.display.paused)
        self.assertEqual(self.legs.released, 1)
        self.assertFalse(self.s.sleep())               # already asleep
        self.assertTrue(self.s.wake())
        self.assertFalse(self.cam.closed)
        self.assertEqual(len(self.made), 2)            # a fresh camera
        self.assertFalse(self.display.paused)

    def test_dozes_off_after_a_while_unused_but_not_while_busy(self):
        self.unused[0] = 29 * 60
        self.assertFalse(self.s.check())
        self.unused[0] = 31 * 60
        self.busy[0] = True
        self.assertFalse(self.s.check())
        self.busy[0] = False
        self.assertTrue(self.s.check())
        self.assertTrue(self.s.asleep)

    def test_zero_means_never(self):
        s = Sleeper(self.legs, sleep_after_minutes=0, unused_for=lambda: 10**9)
        self.assertFalse(s.check())


class ServerTests(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.positions_file = ""
        self.legs = Legs(MockPCA9685(), cfg)
        self.cam = SwitchableCamera(MockCamera)
        self.display = FakeDisplay()
        self.sleeper = Sleeper(self.legs, self.cam, self.display)
        self.server = make_server(self.legs, "127.0.0.1", 0, camera=self.cam, sleeper=self.sleeper)
        self.sleeper.unused_for = self.server.unused_for
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.cam.close()

    def call(self, path, body=None, idle=False):
        headers = {"X-TARS-Idle": "1"} if idle else {}
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(),
                                     method="GET" if body is None else "POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def status(self):
        return json.loads(self.call("/status")[1])

    def test_sleep_then_any_use_wakes_him(self):
        self.assertEqual(self.call("/sleep", {})[0], 200)
        self.assertTrue(self.status()["asleep"])
        self.assertTrue(self.display.paused)
        self.assertEqual(self.call("/snapshot.jpg", idle=True)[0], 503)   # his own idle look doesn't wake him
        self.assertTrue(self.status()["asleep"])
        code, body = self.call("/snapshot.jpg")                          # someone looking does
        self.assertEqual(code, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))
        self.assertFalse(self.status()["asleep"])

    def test_wake_endpoint(self):
        self.call("/sleep", {})
        self.call("/wake", {})
        self.assertFalse(self.status()["asleep"])
        self.assertFalse(self.display.paused)


if __name__ == "__main__":
    unittest.main()


class RestartTests(unittest.TestCase):
    def test_restart_replies_then_restarts(self):
        cfg = Config()
        cfg.positions_file = ""
        restarted = threading.Event()
        server = make_server(Legs(MockPCA9685(), cfg), "127.0.0.1", 0, restart=restarted.set)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/restart",
                                         data=b"{}", method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 202)
            self.assertTrue(restarted.wait(5))
        finally:
            server.shutdown()
            server.server_close()
