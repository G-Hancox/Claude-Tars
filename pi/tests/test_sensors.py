"""Edge, obstacle and fall rules, with pretend sensors."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tars.config import Config  # noqa: E402
from tars.legs import Legs  # noqa: E402
from tars.pca9685 import MockPCA9685  # noqa: E402
from tars.sensors import MockSensors, Sensors, angle_between  # noqa: E402
from tars.server import make_server  # noqa: E402


class FakeLegs:
    def __init__(self):
        self.moving, self.move, self.stops, self.releases = False, None, 0, 0

    def busy(self):
        return self.moving

    def status(self):
        return {"move": self.move}

    def stop(self):
        self.stops += 1
        self.moving = False

    def release(self):
        self.releases += 1


class FakeSpeaker:
    def __init__(self):
        self.said = []

    def say(self, text, emotion=None):
        self.said.append(text)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.fake, self.legs, self.speaker, self.clock = MockSensors(), FakeLegs(), FakeSpeaker(), Clock()
        self.cal = os.path.join(tempfile.mkdtemp(), "cal.json")
        self.s = Sensors(self.fake, self.fake, legs=self.legs, speaker=self.speaker,
                         calibration=self.cal, clock=self.clock)
        self.fake.floor_mm = 90
        self.s.calibrate(samples=3)          # flat floor at 90 mm, upright

    def test_calibration_is_saved_and_reloaded(self):
        with open(self.cal) as f:
            self.assertEqual(json.load(f)["floor_mm"], 90)
        again = Sensors(self.fake, self.fake, calibration=self.cal)
        self.assertEqual(again.floor_ref, 90)

    def test_edge_blocks_and_stops_forward_moves_only(self):
        self.fake.floor_mm = 200             # the floor dropped away
        self.s.update()
        self.assertTrue(self.s.edge())
        self.assertIn("edge", self.s.blocked("step_forward"))
        self.assertIsNone(self.s.blocked("turn_left"))   # turning away is fine
        self.legs.moving, self.legs.move = True, "walk_forward"
        self.s.update()
        self.assertEqual(self.legs.stops, 1)
        self.fake.floor_mm = None            # nothing seen at all is an edge too
        self.s.update()
        self.assertTrue(self.s.edge())

    def test_obstacle_ahead(self):
        self.fake.ahead_mm = 80
        self.s.update()
        self.assertIn("in the way", self.s.blocked("step_forward"))
        self.fake.ahead_mm = 400
        self.s.update()
        self.assertIsNone(self.s.blocked("step_forward"))

    def test_fall_stops_everything_once_and_recovers(self):
        self.fake.up = (0.0, 1.0, 0.2)       # on his side
        self.s.update()
        self.assertFalse(self.s.fallen)      # a brief lean isn't a fall
        self.clock.t += 0.6
        self.s.update()
        self.assertTrue(self.s.fallen)
        self.assertEqual((self.legs.stops, self.legs.releases), (1, 1))
        self.assertEqual(self.speaker.said, ["I've tipped over. A hand, please."])
        self.clock.t += 5
        self.s.update()
        self.assertEqual(len(self.speaker.said), 1)        # said once
        self.assertIn("tipped over", self.s.blocked("bow"))
        self.fake.up = (0.0, 0.0, 1.0)       # stood back up
        self.s.update()
        self.assertFalse(self.s.fallen)
        self.assertIsNone(self.s.blocked("bow"))

    def test_uncalibrated_means_no_edge_guessing(self):
        s = Sensors(self.fake, self.fake, calibration=os.path.join(tempfile.mkdtemp(), "none.json"))
        self.fake.floor_mm = 500
        s.update()
        self.assertFalse(s.edge())
        self.assertFalse(s.status()["calibrated"])

    def test_angle(self):
        self.assertAlmostEqual(angle_between((0, 0, 1), (0, 1, 0)), 90.0)


class ServerTests(unittest.TestCase):
    def test_move_refused_at_an_edge_and_status_shows_readings(self):
        cfg = Config()
        cfg.positions_file = ""
        legs = Legs(MockPCA9685(), cfg)
        fake = MockSensors()
        s = Sensors(fake, fake, legs=legs, calibration=os.path.join(tempfile.mkdtemp(), "c.json"))
        s.calibrate(samples=2)
        fake.floor_mm = 300
        s.update()
        server = make_server(legs, "127.0.0.1", 0, sensors=s)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            req = urllib.request.Request(url + "/move", data=b'{"name": "step_forward"}', method="POST")
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertEqual(e.exception.code, 409)
            self.assertIn("edge", json.loads(e.exception.read())["error"])
            with urllib.request.urlopen(url + "/status") as r:
                st = json.loads(r.read())["sensors"]
            self.assertTrue(st["edge"])
            self.assertEqual(st["floor_mm"], 300)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()


class RecalibrateTests(unittest.TestCase):
    def _server(self, sensors, legs=None):
        cfg = Config()
        cfg.positions_file = ""
        legs = legs or Legs(MockPCA9685(), cfg)
        server = make_server(legs, "127.0.0.1", 0, sensors=sensors)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}", legs

    def _post(self, url):
        req = urllib.request.Request(url + "/calibrate_sensors", data=b"{}", method="POST")
        return urllib.request.urlopen(req)

    def test_recalibrate_while_running_takes_effect_and_clears_a_fall(self):
        fake = MockSensors()
        s = Sensors(fake, fake, calibration=os.path.join(tempfile.mkdtemp(), "c.json"))
        s.fallen = True
        fake.floor_mm = 95
        url, _ = self._server(s)
        with self._post(url) as r:
            cal = json.loads(r.read())["calibrated"]
        self.assertEqual(cal["floor_mm"], 95)
        self.assertEqual(s.floor_ref, 95)
        self.assertFalse(s.fallen)

    def test_refused_without_sensors_or_while_moving(self):
        url, legs = self._server(None)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self._post(url)
        self.assertEqual(e.exception.code, 503)
        fake = MockSensors()
        s = Sensors(fake, fake, calibration=os.path.join(tempfile.mkdtemp(), "c.json"))
        url, legs = self._server(s)
        legs.status = lambda: {"moving": True, "move": "step_forward"}
        with self.assertRaises(urllib.error.HTTPError) as e:
            self._post(url)
        self.assertEqual(e.exception.code, 409)


class TranscriptTests(unittest.TestCase):
    def test_everything_said_and_shown_is_recorded(self):
        from tars.transcript import Transcript, record_speech

        class Speaker:
            def say(self, text, emotion=None):
                return True
        t = Transcript()
        sp = record_speech(Speaker(), t)
        sp.say("Taking a look.")
        t.add("G", "hey tars what's that", "voice")
        items = t.after(0)
        self.assertEqual([(i["who"], i["text"], i["kind"]) for i in items],
                         [("TARS", "Taking a look.", "said"), ("G", "hey tars what's that", "voice")])
        self.assertEqual(t.after(items[-1]["id"], wait=0.05), [])
