"""TARS's self-check, and speaking up when something breaks or the battery runs low."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TARS_DATA_DIR", tempfile.mkdtemp())
import tars_health  # noqa: E402


class FakeTars:
    def __init__(self):
        self.checks = [{"part": "camera", "state": "ok", "detail": "ready"},
                       {"part": "speaker", "state": "not fitted", "detail": "no sound card"},
                       {"part": "battery level", "state": "ok", "detail": "80% (12.1 V)"}]
        self.off = False

    def _request(self, method, path, body=None, timeout=5, raw=False):
        if self.off:
            raise OSError("timed out")
        return {"checks": [dict(c) for c in self.checks]}

    def set(self, part, state, detail):
        for c in self.checks:
            if c["part"] == part:
                c.update(state=state, detail=detail)


class FakeVoice:
    def __init__(self):
        self.said = []

    def speak_up(self, issue):
        self.said.append(issue)
        return issue


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.t, self.v, self.now = FakeTars(), FakeVoice(), [0.0]
        self.w = tars_health.Watch(self.v, self.t, clock=lambda: self.now[0])

    def tick(self, quiet=False):
        self.now[0] += tars_health.CHECK_EVERY_S + 1
        return self.w.tick(quiet=quiet)

    def test_report_groups_everything(self):
        text = tars_health.report(tars_health.all_checks(self.t))
        self.assertIn("Working:", text)
        self.assertIn("Not fitted yet:\n- speaker (body): no sound card", text)
        self.t.off = True
        self.assertIn("his body (the Pi) (body): can't reach it", tars_health.report(tars_health.all_checks(self.t)))

    def test_a_new_problem_is_mentioned_once(self):
        self.tick()                                        # first look: the hello covers it
        self.t.set("camera", "problem", "no picture came back")
        self.tick()
        self.assertEqual(self.v.said, ["camera: no picture came back"])
        self.tick()
        self.assertEqual(len(self.v.said), 1)              # not again
        self.t.set("camera", "ok", "ready")
        self.tick()
        self.t.set("camera", "problem", "no picture came back")
        self.tick()
        self.assertEqual(len(self.v.said), 2)              # it cleared and came back: say it again

    def test_battery_levels_and_quiet_hours(self):
        self.tick()
        self.t.set("battery level", "ok", "28% (10.7 V)")
        self.tick(quiet=True)
        self.assertEqual(self.v.said, [])                  # quiet hours: 28% can wait
        self.t.set("battery level", "problem", "4% (10.1 V)")
        self.tick(quiet=True)
        self.assertIn("battery level: down to 4%", self.v.said[-1])   # critical: said anyway
        self.tick()
        self.assertEqual(len(self.v.said), 1)

    def test_nothing_between_checks(self):
        self.tick()
        self.t.set("camera", "problem", "x")
        self.now[0] += 10
        self.assertIsNone(self.w.tick())


if __name__ == "__main__":
    unittest.main()
