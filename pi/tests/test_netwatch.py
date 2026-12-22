"""The Wi-Fi watchdog: patience, a restart after a minute down, settling time, hourly limit."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tars.netwatch import NetWatch, default_gateway, restart_wifi  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.up, self.restarted = Clock(), [True], []
        self.w = NetWatch(down_s=60, settle_s=90, max_per_hour=2, gateway=lambda: "192.168.50.1",
                          reach=lambda gw: self.up[0], restart=lambda: self.restarted.append(1),
                          clock=self.clock, log=lambda m: None)

    def tick(self, s=15):
        self.clock.t += s
        return self.w.step()

    def test_waits_a_minute_then_restarts_then_lets_it_settle(self):
        self.assertEqual(self.w.step(), "ok")
        self.up[0] = False
        self.assertEqual(self.w.step(), "down")
        for _ in range(3):
            self.assertEqual(self.tick(), "down")        # 45 s: still patient
        self.assertEqual(self.tick(), "restarted")       # 60 s
        self.assertEqual(len(self.restarted), 1)
        self.assertEqual(self.tick(), "waiting")         # gives Wi-Fi time to rejoin
        self.up[0] = True
        self.assertEqual(self.tick(90), "ok")

    def test_a_blip_doesnt_restart(self):
        self.up[0] = False
        self.w.step()
        self.tick()
        self.up[0] = True
        self.assertEqual(self.tick(), "ok")
        self.up[0] = False
        for _ in range(3):
            self.tick()
        self.assertEqual(self.restarted, [])

    def test_hourly_limit(self):
        self.up[0] = False
        results = [self.tick() for _ in range(60)]       # 15 minutes down
        self.assertEqual(len(self.restarted), 2)
        self.assertIn("limit", results)


class CommandTests(unittest.TestCase):
    def test_gateway_from_ip_route(self):
        class R:
            stdout = "default via 192.168.50.1 dev wlan0 proto dhcp src 192.168.50.180 metric 600\n"
        self.assertEqual(default_gateway(run=lambda *a, **k: R()), "192.168.50.1")

        class Empty:
            stdout = ""
        self.assertIsNone(default_gateway(run=lambda *a, **k: Empty()))

    def test_restart_turns_wifi_off_then_on(self):
        ran = []

        class R:
            returncode, stdout, stderr = 0, "", ""
        restart_wifi(run=lambda cmd, **k: ran.append(cmd) or R(), sleep=lambda s: None)
        self.assertEqual([c[-1] for c in ran], ["off", "on"])
        self.assertTrue(all(c[:3] == ["sudo", "-n", "/usr/bin/nmcli"] for c in ran))


if __name__ == "__main__":
    unittest.main()
