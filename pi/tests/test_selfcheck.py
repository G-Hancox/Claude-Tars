import os
import unittest

from tars import selfcheck
from tars.selfcheck import Contact, OnHisOwn, command_of, summary
from tars.wake import Heard


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


GOOD = {"ip": "192.168.50.180", "ssid": "House of Horrors", "gateway": "192.168.50.1",
        "router": True, "internet": True}


class CommandTests(unittest.TestCase):
    def test_his_commands(self):
        self.assertEqual(command_of("Fix your Wi-Fi."), "wifi")
        self.assertEqual(command_of("hey tars what's your IP address"), "address")
        self.assertEqual(command_of("check yourself"), "check")
        self.assertEqual(command_of("restart yourself please"), "restart")
        self.assertEqual(command_of("reboot"), "reboot")
        self.assertEqual(command_of("yes"), "yes")
        self.assertIsNone(command_of("tell me a joke"))
        self.assertIsNone(command_of("yes I know you're tired"))      # "yes" only on its own


class SummaryTests(unittest.TestCase):
    def test_router_fine_but_no_pc(self):
        s = summary(GOOD, 600, [])
        self.assertIn("192 dot 168 dot 50 dot 180", s)
        self.assertIn("router answers", s)
        self.assertIn("hasn't talked to me for 10 minutes", s)
        self.assertIn("PC's side", s)

    def test_router_not_answering_says_how_to_fix(self):
        s = summary({**GOOD, "router": False, "internet": False}, None, [])
        self.assertIn("router isn't answering", s)
        self.assertIn("fix your Wi-Fi", s)

    def test_not_on_wifi(self):
        self.assertIn("not on Wi-Fi at all", summary({"ip": None, "ssid": None}, None, []))

    def test_body_problems_listed(self):
        s = summary(GOOD, 5, [{"part": "camera", "state": "problem", "detail": "no picture came back"},
                              {"part": "speaker", "state": "ok", "detail": "fine"}])
        self.assertIn("The PC is talking to me fine", s)
        self.assertIn("camera, no picture came back", s)


class OnHisOwnTests(unittest.TestCase):
    def make(self, stt=None):
        self.clock, self.said, self.fixed = Clock(), [], []
        self.contact = Contact(clock=self.clock)
        self.heard = Heard()
        h = OnHisOwn(self.heard, self.said.append, lambda w: self.fixed.append(w) or None,
                     lambda: [], contact=self.contact, stt=stt, net=lambda: dict(GOOD),
                     clock=self.clock, log=lambda *_: None)
        return h

    def test_with_the_pc_here_he_leaves_it_to_the_pc(self):
        h = self.make()
        self.contact.saw()
        self.heard.add("check yourself", "text")
        h.step(wait=0)
        self.assertEqual(self.said, [])

    def test_on_his_own_he_answers_and_fixes(self):
        h = self.make()
        self.heard.add("what's your address", "text")
        h.step(wait=0)
        self.assertEqual(self.said, ["My address is 192 dot 168 dot 50 dot 180."])
        self.heard.add("anything at all", "text")
        h.step(wait=0)
        self.assertIn("hasn't talked to me since I started", self.said[-1])

    def test_reboot_needs_a_yes(self):
        h = self.make()
        self.heard.add("reboot", "text")
        h.step(wait=0)
        self.assertEqual(self.fixed, [])
        self.heard.add("yes", "text")
        h.step(wait=0)
        self.assertEqual(self.fixed, ["reboot"])

    def test_a_late_yes_doesnt_reboot(self):
        h = self.make()
        self.heard.add("reboot", "text")
        h.step(wait=0)
        self.clock.t += 60
        self.heard.add("yes", "text")
        h.step(wait=0)
        self.assertEqual(self.fixed, [])

    def test_speaks_up_once_when_the_pc_goes_quiet(self):
        h = self.make()
        self.contact.saw()
        h.step(wait=0)
        self.assertEqual(self.said, [])
        self.clock.t += 200
        h.step(wait=0)
        h.step(wait=0)
        self.assertEqual(len(self.said), 1)
        self.assertTrue(self.said[0].startswith("I've lost the PC."))
        self.contact.saw()                   # back, then gone again: says it again
        self.clock.t += 200
        h.step(wait=0)
        self.assertEqual(len(self.said), 2)

    def test_quiet_while_asleep(self):
        h = self.make()
        h.asleep = lambda: True
        self.contact.saw()
        self.clock.t += 500
        h.step(wait=0)
        self.assertEqual(self.said, [])


if __name__ == "__main__":
    unittest.main()


class MissingWifiTests(unittest.TestCase):
    def test_says_his_saved_network_is_missing(self):
        s = summary({"ip": "192.168.50.182", "ssid": None, "saved_wifi": False}, 5, [])
        self.assertIn("saved Wi-Fi network is missing", s)

    def test_fix_wifi_restarts_when_nothing_is_saved(self):
        said, fixed = [], []
        h = OnHisOwn(Heard(), said.append, lambda w: fixed.append(w), lambda: [],
                     contact=Contact(clock=Clock()), net=lambda: {"saved_wifi": False, "ssid": None},
                     log=lambda *_: None)
        h.heard.add("fix your wifi", "text")
        h.step(wait=0)
        self.assertEqual(fixed, ["restart"])
        self.assertIn("put it back", said[0])

    def test_saved_wifi_reads_nmcli(self):
        from types import SimpleNamespace
        run = lambda *a, **k: SimpleNamespace(stdout="802-3-ethernet\nloopback\n")  # noqa: E731
        self.assertIs(selfcheck.saved_wifi(run), False)
        run = lambda *a, **k: SimpleNamespace(stdout="802-11-wireless\n802-3-ethernet\n")  # noqa: E731
        self.assertIs(selfcheck.saved_wifi(run), True)


class WifiReportTests(unittest.TestCase):
    def test_logged_once_without_passwords(self):
        import contextlib
        import io
        import tempfile
        from tars.__main__ import _wifi_report
        d = tempfile.mkdtemp()
        rep, done = os.path.join(d, "r.txt"), os.path.join(d, "sent")
        with open(rep, "w") as f:
            f.write("== files ==\nHouse.nmconnection 2026-12-20\npsk=secret\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(_wifi_report(rep, done))
            self.assertFalse(_wifi_report(rep, done))
        self.assertIn("wifi-report: House.nmconnection", out.getvalue())
        self.assertNotIn("secret", out.getvalue())
