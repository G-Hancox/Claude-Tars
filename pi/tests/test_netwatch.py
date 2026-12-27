"""The Wi-Fi watchdog: patience, a restart after a minute down, settling time, backs off but never gives up."""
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
        self.clock, self.up, self.restarted, self.logged = Clock(), [True], [], []
        self.w = NetWatch(startup_s=0, down_s=60, settle_s=90, max_gap_s=300, gateway=lambda: "192.168.50.1",
                          reach=lambda gw: self.up[0], restart=lambda: self.restarted.append(1),
                          clock=self.clock, log=self.logged.append, ping=lambda gw: 3.0,
                          describe=lambda gw, ping: f"signal -40 dBm · ping {ping}", wall=self.clock)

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

    def test_backs_off_but_never_gives_up(self):
        self.up[0] = False
        self.w.step()
        times = []
        for _ in range(4 * 60 * 2):                      # 2 hours out in the yard
            if self.tick() == "restarted":
                times.append(self.clock.t)
        gaps = [b - a for a, b in zip(times, times[1:])]
        self.assertGreater(len(times), 15)               # kept trying the whole time
        self.assertTrue(all(g <= 300 + 90 + 15 for g in gaps))   # never more than ~6.5 min apart
        self.assertGreater(gaps[-1], gaps[0])            # but waits longer while it keeps failing

    def test_back_home_resets_the_wait(self):
        self.up[0] = False
        self.w.step()
        for _ in range(100):
            self.tick()
        self.assertEqual(self.w.gap_s, 300)
        self.up[0] = True
        self.tick(90)
        self.assertEqual(self.tick(), "ok")
        self.assertEqual(self.w.gap_s, 60)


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


class DebugTests(WatchTests):
    def test_a_drop_is_logged_with_its_reading(self):
        self.w.step()
        self.up[0] = False
        self.tick()
        self.assertIn("Lost the router (signal -40 dBm · ping None)", self.logged[-1])
        self.up[0] = True
        self.tick()
        self.assertTrue(self.logged[-1].startswith("Wi-Fi is back after 15 s (signal -40 dBm · ping 3.0)"))

    def test_debug_logs_every_check_then_turns_itself_off(self):
        self.w.step()
        self.assertEqual(self.logged, [])                       # normal: quiet while all's well
        self.w.set_debug(True, hours=0.1)                       # 6 minutes
        self.assertTrue(self.w.debug_status()["on"])
        self.tick()
        self.assertIn("debug: ok · signal -40 dBm", self.logged[-1])
        self.clock.t += 7 * 60
        self.w.step()
        self.assertIn("Debug mode off", self.logged[-1])
        self.assertFalse(self.w.debug_status()["on"])
        n = len(self.logged)
        self.tick()
        self.assertEqual(len(self.logged), n)


class DebugSurvivesRestartTests(unittest.TestCase):
    def test_debug_mode_is_still_on_after_a_restart(self):
        import os
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "debug.json")
        clock, logged = Clock(), []
        make = lambda: NetWatch(gateway=lambda: "gw", reach=lambda gw: True, restart=lambda: None,
                                clock=clock, wall=clock, log=logged.append, ping=lambda gw: 1.0,
                                describe=lambda gw, ping: "ok", debug_file=path)
        make().set_debug(True, hours=1)
        clock.t += 600
        again = make()
        self.assertTrue(again.debug_status()["on"])
        self.assertIn("still on after a restart (50 min left)", logged[-1])
        again.set_debug(False)
        self.assertFalse(make().debug_status()["on"])


class StartupGraceTests(unittest.TestCase):
    def test_no_drop_logged_while_wifi_joins_after_a_boot(self):
        clock, logged = Clock(), []
        w = NetWatch(gateway=lambda: None, reach=lambda gw: False, restart=lambda: None,
                     clock=clock, wall=clock, log=logged.append, ping=lambda gw: None,
                     describe=lambda gw, ping: "x")
        self.assertEqual(w.step(), "starting")
        clock.t += 30
        self.assertEqual(w.step(), "starting")
        self.assertEqual(logged, [])
        clock.t += 40                                   # a minute in and still nothing: a drop
        self.assertEqual(w.step(), "down")
        self.assertIn("Lost the router", logged[-1])
