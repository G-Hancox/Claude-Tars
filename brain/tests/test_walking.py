"""Practicing a fast and a slow walk, on a pretend body in a pretend hallway."""
import os
import random
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TARS_PRACTICE_FOLDER", tempfile.mkdtemp())
import tars_practice as tp  # noqa: E402
import tars_walking as tw  # noqa: E402
from tars_client import TarsError  # noqa: E402
from test_practice import Mind  # noqa: E402

G = [1.0, 1.0, 1.0, 1.0, 0.4, 1.0, 1.0, 1.0, 1.0]


def time_of(s):
    return 0.026 * (1 - s) + 0.004 if s <= 1 else 0.004 / s


class Hall:
    """1 m from a wall, facing it. tips(speeds) -> (chance of falling, rocking after landing, mm a step)."""

    def __init__(self, tips=lambda s: (0, 4.0, 60), seed=1):
        self.g, self.tips, self.r = list(G), tips, random.Random(seed)
        self.at, self.facing, self.turned, self.fallen, self.left, self.stops = 1000, 1, 0, False, 0, 0
        self.felt, self.balance, self.moves, self.front, self.can_try, self.down = None, None, [], "ok", True, 0
        self.saves, self.nearest = 0, 9999

    def calibration(self):
        return {"can_try": True, "can_try_steps": self.can_try, "timing": {tw.STEP: {"now": list(self.g)}}}

    def calibrate_legs(self, **k):
        self.saves += 1

    def status(self):
        self.left = max(0, self.left - 1)
        if self.fallen and not self.left:
            self.down += 1
            self.fallen = self.down < 3
        ahead = int(self.at + self.r.gauss(0, 4)) if self.facing == 1 and self.at < 1900 else None
        return {"legs": {"moving": self.left > 0, "error": None, "stop_requests": self.stops, "felt": self.felt, "balance": self.balance},
                "asleep": False, "sensors": {"fallen": self.fallen, "ahead_mm": ahead, "use": {"ahead": True},
                                             "parts": {"tilt": {"state": "ok"}, "ahead": {"state": self.front}}}}

    def start_move(self, name, times=1, trial=None):
        assert not self.left and not self.fallen
        self.moves.append((name, trial and tuple(trial["speeds"])))
        self.left = 20
        if name == "turn_left":
            assert trial is None
            self.turned += 1
            if self.turned % 2 == 0:
                self.facing = -self.facing
            self.balance = {"move": name, "peak": 5.0}
            return
        assert name == "step_forward" and set(trial) == {"speeds"}
        sp = trial["speeds"]
        assert all(abs(a - b) <= 0.6 and 0.05 <= a <= 2 for a, b in zip(sp, self.g)), "the Pi would refuse that"
        fall, rock, mm = self.tips(sp)
        self.at -= self.facing * self.r.gauss(mm, 5)
        self.nearest = min(self.nearest, self.at)
        self.fallen, self.down = self.r.random() < fall, 0
        rock = max(0.5, self.r.gauss(rock, 0.8))
        self.felt = {"move": tw.STEP, "after": rock, "peak": 90 if self.fallen else 20, "took": round(sum(map(time_of, sp[1:])) * 60, 2)}

    def stop(self):
        self.stops += 1


def pace(s):
    """How long the moving parts take, against G's."""
    return sum(map(time_of, s[1:])) / sum(map(time_of, G[1:]))


class WalkingTests(unittest.TestCase):
    def setUp(self):
        tw.save({})
        self.t, self.said, self.lock = 0.0, [], threading.Lock()

    def go(self, hall, minutes=20, ways=("fast", "slow"), mind=None):
        def nap(s):
            with self.lock:
                self.t += s
        p = tw.Walking(hall, mind or Mind(), self.said.append, clock=lambda: self.t, sleep=nap)
        p.ways = ways
        self.line = p.start(minutes)
        if p.thread:
            p.thread.join(20)
            self.assertFalse(p.thread.is_alive())
        return p

    def test_he_finds_how_far_he_can_go_each_way(self):
        # falls when it's quicker than 0.7 of G's time, or slower than 1.4
        hall = Hall(lambda s: (0.9 if pace(s) < 0.7 or pace(s) > 1.4 else 0, 4.0, 60))
        self.go(hall)
        d = tw.load()
        self.assertTrue(0.7 <= pace(d["fast"]["speeds"]) < 0.95, pace(d["fast"]["speeds"]))
        self.assertTrue(1.05 < pace(d["slow"]["speeds"]) <= 1.4, pace(d["slow"]["speeds"]))
        self.assertEqual((hall.g, hall.saves), (G, 0))              # G's step: never touched
        self.assertIn("I've got a fast walk", self.said[-1])

    def test_a_part_that_needs_its_speed_keeps_it(self):
        # slowing the swing tips him, as it did in his turns
        hall = Hall(lambda s: (0.9 if s[2] < 0.97 or s[3] < 0.97 else 0, 4.0, 60))
        self.go(hall, ways=("slow",))
        sp = tw.load()["slow"]["speeds"]
        self.assertEqual(sp[2:4], [1.0, 1.0])
        self.assertLess(sp[1], 1.0)

    def test_quick_steps_that_go_nowhere_dont_count(self):
        hall = Hall(lambda s: (0, 4.0, 60 if pace(s) > 0.97 else 15))
        self.go(hall, ways=("fast",))
        self.assertNotIn("speeds", tw.load()["fast"])
        self.assertIn("couldn't find a fast walk", self.said[-1])

    def test_he_never_reaches_the_wall_or_goes_far(self):
        for seed in range(5):
            tw.save({})
            hall = Hall(seed=seed, tips=lambda s: (0.03, 4.0, 60))
            self.go(hall)
            self.assertGreater(hall.nearest, 250)
            run = most = 0
            for m, _ in hall.moves:
                run = run + 1 if m == "step_forward" else 0
                most = max(most, run)
            self.assertLessEqual(most, tw.LANE)
        self.assertFalse(any("back" in m for m, _ in hall.moves))

    def test_your_step_first_and_he_picks_up_where_he_stopped(self):
        hall = Hall()
        self.go(hall, minutes=1.2)
        steps = [s for m, s in hall.moves if m == "step_forward"]
        self.assertEqual(steps[:tw.STEPS], [tuple(G)] * tw.STEPS)
        for _ in range(12):
            self.go(hall, minutes=4)
        d = tw.load()
        self.assertTrue(d["fast"].get("speeds") and d["slow"].get("speeds"), d)
        hall.g[4] = 0.5                                              # G changes his step: start over
        self.go(hall, minutes=0.2)
        self.assertNotIn("speeds", tw.load().get("fast") or {})

    def test_enough_falls_is_enough(self):
        p = self.go(Hall(lambda s: (1, 4.0, 60)))
        self.assertEqual((p.reason, p.falls), ("falls", tp.MAX_FALLS))
        self.assertIn("just as you left it", self.said[-1])

    def test_he_picks_how(self):
        mind = Mind('{"pick": 3, "why": "the push steadies me", "say": "Quick legs, patient push."}')
        self.go(Hall(), minutes=5, ways=("fast",), mind=mind)
        self.assertIn("Quick legs, patient push.", self.said)
        self.assertIn("usually rocked", mind.asked[0])

    def test_he_wont_start_blind(self):
        hall = Hall()
        hall.front = "problem"
        self.go(hall)
        self.assertIn("front sensor", self.line)
        hall = Hall()
        hall.can_try = False
        self.go(hall)
        self.assertIn("update", self.line)
        self.assertEqual(hall.moves, [])

    def test_walk_fast(self):
        hall = Hall()
        self.assertIn("haven't worked out", tw.walk(hall, "fast", 3))
        tw.save({"fast": {"speeds": tw.at_pace(G, 0.75), "from": G}})
        self.assertIn("pace", tw.walk(hall, "fast", 3))
        self.assertEqual(hall.moves[-1][0], "step_forward")
        hall.g[1] = 0.8
        self.assertIn("changed my step", tw.walk(hall, "fast", 3))
        self.assertEqual(len(hall.moves), 1)
        hall.start_move = lambda *a, **k: (_ for _ in ()).throw(TarsError("something's in the way"))
        hall.g[1] = 1.0
        self.assertIn("in the way", tw.walk(hall, "fast", 3))

    def test_the_words(self):
        both = ("fast", "slow")
        for t, w in (("practice walking", (10, both)), ("practice walking faster", (10, ("fast",))), ("pratice walking slower for 5 minutes", (5, ("slow",))),
                     ("tars practice walking fast and slow", (10, both)), ("practice your steps", (10, both)), ("work on your walking", (10, both)),
                     ("can you practice your walk for fifteen minutes", (15, both))):
            self.assertEqual(tw.wants(t), w, t)
            self.assertIsNone(tp.wants(t), t)
        for t in ("practice your turns", "did you practice walking", "dont practice walking", "walk to the wall", "practice walking backward",
                  "practice walking backwards", "lets go for a walk"):
            self.assertIsNone(tw.wants(t), t)
        for t, w in (("walk fast", ("fast", 3)), ("walk slowly", ("slow", 3)), ("walk fast 4 steps", ("fast", 4)), ("tars walk slower for two steps", ("slow", 2)),
                     ("take 3 fast steps", ("fast", 3)), ("walk two steps slowly", ("slow", 2)), ("walk a little faster", ("fast", 3)), ("take 20 quick steps", ("fast", 5))):
            self.assertEqual(tw.wants_walk(t), w, t)
        for t in ("walk 3 steps", "practice walking fast", "talk slower", "how fast can you walk", "you walk fast", "take a quick look", "walk to the fast food place"):
            self.assertIsNone(tw.wants_walk(t), t)


if __name__ == "__main__":
    unittest.main()
