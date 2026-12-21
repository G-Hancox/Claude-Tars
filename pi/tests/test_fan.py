"""The cooling fan: speed curve, spin-up kick, sleep cap, and the sysfs PWM files."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from tars.config import Config  # noqa: E402
from tars import health  # noqa: E402
from tars.fan import Fan, SysfsPWM  # noqa: E402


class FakePWM:
    def __init__(self):
        self.sets = []

    def set(self, pct):
        self.sets.append(pct)


class CurveTests(unittest.TestCase):
    def setUp(self):
        self.t = [40.0]
        self.asleep = [False]
        self.pwm = FakePWM()
        self.fan = Fan(self.pwm, temp=lambda: self.t[0], asleep=lambda: self.asleep[0],
                       sleep=lambda s: None)

    def test_off_when_cool_ramps_up_and_full_when_hot(self):
        self.assertEqual(self.fan.step(), 0)
        self.t[0] = 45
        self.assertEqual(self.fan.step(), 30)
        self.assertEqual(self.pwm.sets[-2:], [100, 30])      # kicked, then settled
        self.t[0] = 57.5
        self.assertEqual(self.fan.step(), 65)
        self.t[0] = 75
        self.assertEqual(self.fan.step(), 100)

    def test_stays_on_until_three_degrees_cooler(self):
        self.t[0] = 46
        self.fan.step()
        self.t[0] = 43
        self.assertEqual(self.fan.step(), 30)               # still on: no flicker at the line
        self.t[0] = 41.5
        self.assertEqual(self.fan.step(), 0)

    def test_asleep_is_quieter_unless_hot(self):
        self.asleep[0] = True
        self.t[0] = 62
        self.assertEqual(self.fan.step(), 50)
        self.t[0] = 68
        self.assertGreater(self.fan.step(), 50)

    def test_unknown_temperature_runs_full(self):
        self.t[0] = None
        self.assertEqual(self.fan.step(), 100)


class SysfsTests(unittest.TestCase):
    def test_exports_and_sets_period_and_duty(self):
        base = tempfile.mkdtemp()
        chip = os.path.join(base, "pwmchip0")
        os.makedirs(os.path.join(chip, "pwm1"))                # as if the kernel already made it
        pwm = SysfsPWM(0, 1, 25000, base=base)
        read = lambda n: open(os.path.join(chip, "pwm1", n)).read()  # noqa: E731
        self.assertEqual(read("period"), "40000")
        self.assertEqual(read("enable"), "1")
        pwm.set(50)
        self.assertEqual(read("duty_cycle"), "20000")

    def test_waits_for_the_files_to_be_handed_over(self):
        base = tempfile.mkdtemp()
        chip = os.path.join(base, "pwmchip0")
        os.makedirs(os.path.join(chip, "pwm1"))
        tries = []
        real = SysfsPWM._write

        def flaky(path, value):
            if path.endswith("duty_cycle") and len(tries) < 3:
                tries.append(path)
                raise PermissionError(13, "Permission denied")
            real(path, value)
        SysfsPWM._write = staticmethod(flaky)
        try:
            SysfsPWM(0, 1, base=base, settle=0.01)
        finally:
            SysfsPWM._write = staticmethod(real)
        self.assertEqual(len(tries), 3)
        self.assertEqual(open(os.path.join(chip, "pwm1", "enable")).read(), "1")

    def test_says_how_to_set_it_up(self):
        with self.assertRaises(RuntimeError) as e:
            SysfsPWM(0, 1, base=tempfile.mkdtemp())
        self.assertIn("pwm-2chan", str(e.exception))


class HealthTests(unittest.TestCase):
    def _fan_line(self, **kw):
        return [c for c in health.checks(Config(), kw.pop("startup", {}), **kw)
                if c["part"] == "cooling fan"]

    def test_reports_temperature_and_speed(self):
        fan = Fan(FakePWM(), temp=lambda: 52.0, sleep=lambda s: None)
        fan.step()
        (line,) = self._fan_line(fan=fan)
        self.assertEqual(line["state"], "ok")
        self.assertIn("52.0 °C", line["detail"])

    def test_not_set_up_is_a_problem(self):
        (line,) = self._fan_line(startup={"Fan": "fan speed control isn't set up: add ..."})
        self.assertEqual(line["state"], "problem")


if __name__ == "__main__":
    unittest.main()
