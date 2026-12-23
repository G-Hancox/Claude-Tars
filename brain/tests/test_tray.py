"""The tray icon's brains: what it shows and what its menu does (no real tray needed)."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_idle  # noqa: E402
from tars_client import TarsError  # noqa: E402
import tars_tray  # noqa: E402
from tars_tray import TrayState, icon_image  # noqa: E402


class FakeTars:
    url = "http://192.168.50.180:8080"

    def __init__(self):
        self.st = {"asleep": False, "persona": {"mode": "tars"}}
        self.off = False
        self.calls = []

    def status(self):
        if self.off:
            raise TarsError("can't reach TARS")
        return dict(self.st)

    def persona(self):
        return self.st["persona"]

    def sleep(self):
        self.calls.append("sleep")
        self.st["asleep"] = True

    def wake(self):
        self.calls.append("wake")
        self.st["asleep"] = False

    def restart(self):
        self.calls.append("restart")

    def shutdown(self):
        self.calls.append("shutdown")

    def calibrate_sensors(self):
        self.calls.append("calibrate")

    def reboot(self):
        self.calls.append("reboot")


class FakeBrain:
    restarted = 0

    def restart(self):
        self.restarted += 1


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.tars, self.brain = FakeTars(), FakeBrain()
        self.data = tempfile.mkdtemp()
        tars_idle.FOLDER = self.data
        self.launched, self.opened = [], []
        self.t = TrayState(self.tars, self.brain, self.data, launch=self.launched.append,
                           open_path=self.opened.append)

    def test_status_follows_his_power(self):
        self.assertEqual(self.t.refresh(), "awake")
        self.assertEqual(self.t.status_text(), "TARS is on · TARS mode")
        self.tars.st["asleep"] = True
        self.assertEqual(self.t.refresh(), "asleep")
        self.tars.off = True
        self.assertEqual(self.t.refresh(), "off")
        self.assertEqual(self.t.status_text(), "TARS is switched off")
        self.assertFalse(self.t.on)

    def test_sleep_wake_restart(self):
        self.t.refresh()
        self.t.sleep()
        self.assertEqual(self.t.power, "asleep")
        self.t.wake()
        self.assertEqual(self.t.power, "awake")
        self.t.restart_tars()
        self.assertEqual(self.tars.calls, ["sleep", "wake", "restart"])

    def test_shut_down_asks_first(self):
        self.t.shut_down(ask=lambda q: False)
        self.assertNotIn("shutdown", self.tars.calls)
        self.t.shut_down(ask=lambda q: True)
        self.assertIn("shutdown", self.tars.calls)

    def test_case_switches_on_and_off_and_is_remembered(self):
        started, saved = [], []

        class FakeBrain:
            _stopping = False

            def stop(self):
                self._stopping = True
        import tars_start
        real = tars_start.load_settings
        tars_start.load_settings = lambda: {"robots": saved[-1]["robots"] if saved else ["tars"]}
        try:
            self.assertFalse(self.t.robot_on("case"))
            self.assertTrue(self.t.robot_on("tars"))
            self.t.toggle_robot("case", start=lambda k: started.append(k) or FakeBrain(),
                                save=saved.append)
            self.assertEqual(started, ["case"])
            self.assertTrue(self.t.robot_on("case"))
            self.assertEqual(saved[-1], {"robots": ["tars", "case"]})
            self.t.toggle_robot("case", save=saved.append)
            self.assertFalse(self.t.robot_on("case"))
            self.assertEqual(saved[-1], {"robots": ["tars"]})
        finally:
            tars_start.load_settings = real

    def test_reboot_asks_first(self):
        self.t.reboot_pi(ask=lambda q: False)
        self.assertNotIn("reboot", self.tars.calls)
        self.t.refresh()
        self.t.reboot_pi(ask=lambda q: True)
        self.assertIn("reboot", self.tars.calls)
        self.assertIn("rebooting", self.t.status_text())

    def test_recalibrate_sensors_asks_first(self):
        asked = []
        self.t.recalibrate_sensors(ask=lambda q: asked.append(q) or False)
        self.assertNotIn("calibrate", self.tars.calls)
        self.assertIn("upright", asked[0])
        self.t.refresh()
        self.t.recalibrate_sensors(ask=lambda q: True)
        self.assertIn("calibrate", self.tars.calls)
        self.assertIn("sensors recalibrated", self.t.status_text())

    def test_errors_show_in_the_status_instead_of_crashing(self):
        def broken():
            raise TarsError("timed out")
        self.tars.restart = broken
        self.t.refresh()
        self.t.restart_tars()
        self.assertIn("couldn't: timed out", self.t.status_text())

    def test_idle_moments_toggle(self):
        tars_idle.save_settings(dict(tars_idle.DEFAULTS, enabled=True))
        self.t.toggle_idle()
        self.assertFalse(self.t.idle_enabled())
        self.t.toggle_idle()
        self.assertTrue(self.t.idle_enabled())

    def test_brain_tidy_log_and_folder(self):
        self.t.restart_brain()
        self.assertEqual(self.brain.restarted, 1)
        self.t.tidy_memory()
        self.assertEqual(self.launched[0][-1], "dream")
        self.t.open_log()
        self.t.open_memory()
        self.assertEqual(self.opened, [os.path.join(self.data, "brain.log"), self.data])

    def test_icon_has_a_light_for_each_state(self):
        colors = {p: icon_image(p).getpixel((100, 100))[:3] for p in ("awake", "asleep", "off")}
        self.assertEqual(len(set(colors.values())), 3)


if __name__ == "__main__":
    unittest.main()


class RelaunchAfterUpdateTests(unittest.TestCase):
    def test_an_update_restarts_everything_not_just_the_brain(self):
        import io

        class Proc:
            def __init__(self, code):
                self.code = code

            def wait(self):
                return self.code

            def poll(self):
                return self.code
        runs, relaunched = [], []

        def popen(cmd, **kw):
            runs.append(cmd)
            return Proc(3)                          # "new code installed"
        brain = tars_tray.Brain(io.StringIO(), popen=popen, sleep=lambda s: None,
                                relaunch=lambda: relaunched.append(True))
        brain.run(max_runs=5)
        self.assertEqual(len(runs), 1)              # didn't just loop the brain
        self.assertEqual(relaunched, [True])


import io  # noqa: E402


class AlreadyRunningTests(unittest.TestCase):
    def test_old_copy_still_closing_is_retried_and_a_stopped_brain_counts_as_off(self):
        codes = [4, 4, 0]

        class Proc:
            def __init__(self, code):
                self.code = code

            def wait(self):
                return self.code

            def poll(self):
                return self.code
        brain = tars_tray.Brain(io.StringIO(), popen=lambda cmd, **kw: Proc(codes.pop(0)),
                                sleep=lambda s: None)
        brain.run(max_runs=5)
        self.assertEqual(codes, [])                  # tried again until it really started
        self.assertTrue(brain.finished)
        state = tars_tray.TrayState.__new__(tars_tray.TrayState)
        state.others = {"case": brain}
        self.assertFalse(state.robot_on("case"))     # shows off, so one click turns him on


class UpdateNudgeTests(unittest.TestCase):
    def test_says_once_per_new_version_and_clears_when_current(self):
        class S:
            pass
        s = S()
        self.assertEqual(tars_tray.check_for_update(s, lambda: "new1", lambda: "old"), "new1")
        self.assertIsNone(tars_tray.check_for_update(s, lambda: "new1", lambda: "old"))   # no repeat
        self.assertEqual(s.update_ready, "new1")
        self.assertEqual(tars_tray.check_for_update(s, lambda: "new2", lambda: "old"), "new2")
        self.assertIsNone(tars_tray.check_for_update(s, lambda: "new2", lambda: "new2"))
        self.assertIsNone(s.update_ready)
        self.assertIsNone(tars_tray.check_for_update(s, lambda: None, lambda: "old"))     # offline
