"""What the gyro makes of a turn (tars.motion), and turns he tries out."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tars.motion import summarize  # noqa: E402
from tars.moves import MOVES  # noqa: E402
from test_tars import make_legs, wait_for  # noqa: E402

UPS = [(0, 0, 1), (0, -1, 0), (0.6, 0.0, 0.8)]          # the sensor can be glued in any way round


def play(up, yaw=0.0, tip=0.0, bias=(0.0, 0.0, 0.0), hz=50, shake=0.0):
    """A turn of `yaw` degrees between 1 s and 2 s, tipping `tip` degrees over and back meanwhile."""
    n = math.sqrt(sum(x * x for x in up))
    up = tuple(x / n for x in up)
    a = (1, 0, 0) if abs(up[0]) < 0.5 else (0, 1, 0)
    d = sum(x * y for x, y in zip(a, up))
    a = tuple(x - d * y for x, y in zip(a, up))
    n = math.sqrt(sum(x * x for x in a))
    a = tuple(x / n for x in a)                           # the way he tips
    ax = (up[1] * a[2] - up[2] * a[1], up[2] * a[0] - up[0] * a[2], up[0] * a[1] - up[1] * a[0])
    out = []
    for i in range(3 * hz):
        t = i / hz
        on = 1 <= t < 2
        lean = math.radians(tip) * (math.sin(math.pi * (t - 1)) if on else 0)
        rate = tip * math.pi * math.cos(math.pi * (t - 1)) if on else 0
        # he leans toward `a`, so gravity's push (which reads as up) moves toward -a in his frame
        g = tuple((math.cos(lean) * u - math.sin(lean) * v) * (1 + (shake if on else 0)) for u, v in zip(up, a))
        w = tuple((yaw if on else 0) * u + rate * x + b for u, x, b in zip(up, ax, bias))
        out.append((t, g, w))
    return out


class MotionTests(unittest.TestCase):
    ENDS = [0.9, 1.05, 1.8, 2.4, 3.0]

    def test_how_far_he_turned_whichever_way_the_sensor_faces(self):
        for up in UPS:
            for yaw in (25, -25):
                got = summarize(play(up, yaw, bias=(3.0, -2.0, 1.5)), self.ENDS, up)
                self.assertAlmostEqual(got["turned"], yaw, delta=1.0)
                self.assertLess(got["peak"], 2)

    def test_how_far_he_tipped_and_when(self):
        for up in UPS:
            for shake in (0.0, 0.5):                      # his own swinging throws gravity off: the gyro carries it
                got = summarize(play(up, 0, 20, shake=shake), self.ENDS, up)
                self.assertAlmostEqual(got["peak"], 20, delta=2.0)
                self.assertEqual((got["part"], got["tipping_from"]), (2, 2))
                self.assertAlmostEqual(got["tip_speed"], 63, delta=4)

    def test_too_little_to_go_on(self):
        self.assertIsNone(summarize([], [1.0], (0, 0, 1)))
        self.assertIsNone(summarize(play((0, 0, 1)), [], (0, 0, 1)))

    def test_the_chip(self):
        from tars.sensors import MPU6050

        class Bus:
            def read_i2c_block_data(self, a, reg, n):
                full = [0x40, 0, 0xC0, 0, 0, 0, 9, 9, 0x0C, 0xD0, 0xF3, 0x30, 0, 0]
                return full[:n]
        m = MPU6050.__new__(MPU6050)
        m._bus, m._addr = Bus(), 0x68
        self.assertEqual(m.gravity(), (1.0, -1.0, 0.0))
        g, w = m.motion()
        self.assertEqual((g, tuple(round(x) for x in w)), ((1.0, -1.0, 0.0), (100, -100, 0)))


class TryTests(unittest.TestCase):
    def trial(self, name="turn_left", part=1, by=5):
        st = MOVES[name]["steps"]
        poses = [list(x[:4]) for x in st]
        poses[part][0] += by
        return {"speeds": [x[4] for x in st], "poses": poses}

    def test_used_once_and_never_saved(self):
        legs, _, cfg = make_legs()
        frames, real = [], legs._keyframe
        legs._keyframe = lambda p, s, abortable=True: (frames.append(tuple(p)), real(p, s, abortable))[1]
        for trial in (self.trial(), None):
            legs.start("turn_left", 1, trial=trial)
            self.assertTrue(wait_for(lambda: not legs.busy()))
        self.assertEqual((frames[1][0], frames[7][0]), (75, 70))
        self.assertFalse(cfg.move_poses)

    def test_nothing_wild(self):
        legs, _, _ = make_legs()
        far, quick, short = self.trial(by=16), self.trial(), self.trial()
        quick["speeds"][2] += 0.7
        short["poses"].pop()
        nan = self.trial()
        nan["poses"][1][0] = float("nan")
        for name, trial in (("turn_left", far), ("turn_left", quick), ("turn_left", short), ("turn_left", nan),
                            ("step_forward", self.trial()), ("turn_left", {}), ("turn_left", [])):
            with self.assertRaises(ValueError):
                legs.start(name, 1, trial=trial)
            self.assertFalse(legs.busy())

    def test_a_step_tried_at_other_speeds(self):
        made = []

        class Watch:
            def __init__(self):
                self.parts = 0
                made.append(self)

            def part_done(self):
                self.parts += 1

            def finish(self):
                return {"turned": 0.0, "peak": 9.0, "part": 3, "peaks": [0, 9.0, 3.0], "tip_speed": 30, "tipping_from": None}
        legs, _, cfg = make_legs()
        legs.watch = Watch
        frames, real = [], legs._keyframe
        legs._keyframe = lambda p, s, abortable=True: (frames.append((tuple(p), s)), real(p, s, abortable))[1]

        def step(trial, times=1):
            frames.clear()
            legs.start("step_forward", times, trial=trial)
            self.assertTrue(wait_for(lambda: not legs.busy()))
            return list(frames)
        usual = step(None)
        self.assertEqual((made, legs.felt), ([], None))              # his ordinary step is just as it was
        speeds = [min(2, s + 0.1) for _, s in usual]
        got = step({"speeds": speeds})
        self.assertEqual([p for p, _ in got], [p for p, _ in usual])
        self.assertEqual([s for _, s in got], speeds)
        self.assertEqual((legs.status()["felt"]["after"], made[0].parts), (3.0, len(usual) + 2))
        self.assertEqual(len(step({"speeds": speeds}, 3)), 3 * len(usual))   # "walk fast": no stopping to feel
        self.assertEqual(len(made), 1)
        self.assertEqual(step(None), usual)
        for bad in ({"speeds": [s + 0.7 for s in speeds]}, {"speeds": speeds[:-1]}, {"speeds": speeds, "poses": [[50] * 4] * 9}):
            with self.assertRaises(ValueError):
                legs.start("step_forward", 1, trial=bad)

    def test_a_turn_says_how_it_felt_and_a_broken_sensor_doesnt_stop_it(self):
        class Watch:
            parts = 0

            def part_done(self):
                self.parts += 1

            def finish(self):
                return {"turned": 20.0, "peak": 5.0, "part": 2, "peaks": [0, 1, 5], "tip_speed": 30, "tipping_from": None}
        for made in (Watch(), None):
            legs, _, _ = make_legs()
            legs.watch = lambda: made
            legs.start("turn_left", 1)
            self.assertTrue(wait_for(lambda: not legs.busy()))
            self.assertIsNone(legs.status()["error"])
            self.assertEqual(legs.balance.get("turned"), 20.0 if made else None)
        self.assertEqual(Watch.parts, 0)


if __name__ == "__main__":
    unittest.main()
