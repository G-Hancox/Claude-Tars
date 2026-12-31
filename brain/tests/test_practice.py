"""Practicing his turns, on a pretend body that wobbles like the real one and has a known best."""
import copy
import os
import random
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["TARS_PRACTICE_FOLDER"] = tempfile.mkdtemp()
import tars_practice as tp  # noqa: E402
from tars_client import TarsError  # noqa: E402

G = {"turn_left": {"speeds": [0.9, 0.9, 0.95, 0.9, 0.8, 0.8],
                   "poses": [[50, 50, 50, 50], [80, 80, 50, 50], [80, 80, 35, 65], [30, 30, 35, 65], [30, 30, 54, 47], [50, 50, 50, 50]]},
     "turn_right": {"speeds": [0.9, 0.9, 0.9, 0.9, 0.8, 0.8],
                    "poses": [[50, 50, 50, 50], [80, 80, 50, 50], [80, 80, 65, 35], [30, 30, 65, 35], [30, 30, 54, 47], [50, 50, 50, 50]]}}


def flat(n):
    """Nothing he can change makes any difference."""
    return 5.0


class Body:
    """tips(numbers) -> the lean it tends to give. Like the real one: noisy, and now and then a bad one."""

    def __init__(self, tips=flat, seed=1, bad=0.12, turns=lambda n: 20.0):
        self.saved, self.tips, self.r, self.bad, self.turns = copy.deepcopy(G), tips, random.Random(seed), bad, turns
        self.fallen, self.left, self.stops, self.balance, self.asked, self.writes = False, 0, 0, None, [], 0
        self.lost, self.up_after, self.can_try, self.tilt = False, 3, True, "ok"

    def calibration(self):
        j = {"left_leg": {"ends": [0, 600], "preset": 266}, "right_leg": {"ends": [600, 0], "preset": 308}}
        return {"joints": j, "can_try": self.can_try, "swap_turns": False,
                "timing": {m: {"now": list(n["speeds"]), "poses": copy.deepcopy(n["poses"])} for m, n in self.saved.items()}}

    def calibrate_legs(self, timing, poses):
        self.writes += 1
        self.saved[timing["move"]]["speeds"] = list(timing["speeds"])
        self.saved[poses["move"]]["poses"] = copy.deepcopy(poses["poses"])

    def status(self):
        if self.lost:
            raise TarsError("Can't reach TARS")
        self.left = max(0, self.left - 1)
        if self.fallen and self.up_after and not self.left:
            self.down += 1
            self.fallen = self.down < self.up_after
        return {"legs": {"moving": self.left > 0, "error": None, "stop_requests": self.stops, "balance": self.balance},
                "sensors": {"fallen": self.fallen, "parts": {"tilt": {"state": self.tilt}}}, "asleep": False}

    def start_move(self, name, times=1, trial=None):
        assert self.left == 0 and not self.fallen and trial
        self.asked.append((name, copy.deepcopy(trial)))
        lean = max(0.5, self.r.gauss(self.tips(trial), 1.5))
        if self.r.random() < self.bad:
            lean += self.r.uniform(12, 22)
        self.fallen, self.down, self.left = lean > 35, 0, 2
        self.balance = {"move": name, "did": "steady", "peak": lean, "part": 2, "lean": [0, 0, lean],
                        "turned": self.turns(trial) + self.r.gauss(0, 1)}

    def stop(self):
        self.stops += 1


class Mind:
    def __init__(self, reply=None):
        self.reply, self.asked = reply, []

    def ready(self):
        return self.reply is not None

    def ask(self, prompt, system="", **kw):
        self.asked.append(prompt)
        return self.reply, None


class PracticeTests(unittest.TestCase):
    def setUp(self):
        tp.save({})
        self.t, self.said, self.lock = 0.0, [], threading.Lock()

    def go(self, body, minutes=20, mind=None, wait=True, real=0.0):
        def nap(s):
            with self.lock:
                self.t += s
            if real:
                time.sleep(real)
        p = tp.Practice(body, mind or Mind(), self.said.append, clock=lambda: self.t, sleep=nap)
        self.line = p.start(minutes)
        if wait and p.thread:
            p.thread.join(20)
            self.assertFalse(p.thread.is_alive())
        return p

    def test_he_finds_a_real_improvement_and_saves_only_that(self):
        # a shorter left leg swing is what this body needs when turning right
        body = Body(lambda n: 5 + 1.2 * max(0, n["poses"][2][2] - 59), seed=3, bad=0.0)
        self.go(body)
        self.assertLess(body.saved["turn_right"]["poses"][2][2], 65)
        self.assertEqual(body.saved["turn_right"]["poses"][3][2], body.saved["turn_right"]["poses"][2][2])
        d = tp.load()["turn_right"]
        self.assertEqual(d["base"], tp.tidy_numbers(G["turn_right"]))
        self.assertEqual(d["kept"], tp.tidy_numbers(body.saved["turn_right"]))
        self.assertIn("what helped", self.said[-1])
        # and G's come back when he asks
        self.assertIn("Your numbers are back", tp.put_back(body))
        self.assertEqual(body.saved["turn_right"], tp.tidy_numbers(G["turn_right"]))
        self.assertIn("already", tp.put_back(body))

    def test_luck_doesnt_fool_him(self):
        kept = tried = 0
        for seed in range(40):
            tp.save({})
            kept += len(self.go(Body(seed=seed)).kept)
            tried += sum(len(d["tries"]) for d in tp.load().values())
        self.assertGreater(tried, 200)
        self.assertLess(kept / tried, 0.03, (kept, tried))      # nothing made a difference: hardly ever thinks so

    def test_the_steadiest_turn_isnt_one_that_doesnt_turn(self):
        size = lambda n: abs(n["poses"][2][2] - 50)  # noqa: E731
        body = Body(lambda n: size(n) * 0.8, bad=0.0, turns=lambda n: 20 * (size(n) / 15) ** 2)
        self.go(body)
        self.assertGreaterEqual(size({"poses": body.saved["turn_left"]["poses"]}), 13)

    def test_distance_is_judged_against_lately(self):
        turn = lambda lean, far: {"fell": False, "peak": lean, "part": 2, "turned": far}  # noqa: E731
        r = random.Random(2)
        best = [turn(9 + r.random(), 79 - 2 * i) for i in range(12)]          # shrinking as he goes
        self.assertTrue(tp.verdict(best, [turn(3 + r.random(), 58)] * 6, 1.6)[0])
        self.assertFalse(tp.verdict(best, [turn(3 + r.random(), 40)] * 6, 1.6)[0])
        self.assertFalse(tp.verdict(best, [turn(3 + r.random(), 58)] * 6, 1.6, share=0.8)[0])   # no shrinking bit by bit

    def test_first_your_numbers_left_then_right(self):
        body = Body(bad=0.0)
        self.go(body, minutes=2)
        self.assertEqual([m for m, _ in body.asked[:4]], ["turn_left", "turn_right"] * 2)
        for move, n in body.asked[:2 * tp.BASE_TURNS]:
            self.assertEqual(n, tp.tidy_numbers(G[move]))

    def test_everything_he_tries_is_close_to_your_numbers(self):
        body = Body(lambda n: 30 - n["poses"][1][0] / 4 - n["speeds"][2] * 5, bad=0.0)   # more is always better
        for _ in range(6):
            self.go(body)
        for move, n in body.asked:
            for i, (a, b) in enumerate(zip(n["poses"], G[move]["poses"])):
                self.assertTrue(all(abs(x - y) <= 15 for x, y in zip(a, b)), (move, i, a, b))
            self.assertTrue(all(abs(x - y) <= 0.41 for x, y in zip(n["speeds"], G[move]["speeds"])))
            self.assertEqual((n["poses"][0], n["poses"][5]), ([50] * 4, [50] * 4))

    def test_he_picks_and_says_why(self):
        mind = Mind('{"pick": 4, "why": "the left leg swings further this way", "say": "Shorter left leg. For science."}')
        self.go(Body(bad=0.0), minutes=4, mind=mind)
        self.assertIn("Shorter left leg. For science.", self.said)
        self.assertIn("You tip most in this part: legs swinging", mind.asked[0])
        self.assertIn("left 81, right 92. Turning right, they swing: left 100, right 89", mind.asked[0])
        self.assertIn("the left leg swings further this way", str(tp.load()))

    def test_the_same_swing_both_ways_is_the_first_idea(self):
        body = Body(lambda n: 5 + 1.5 * max(0, n["poses"][2][2] - 62), bad=0.0)
        self.go(body, minutes=2)
        right = tp.load()["turn_right"]["tries"][0]
        self.assertEqual(right["numbers"]["poses"][2][2:], [62.1, 34.6])       # 81 and 92 units, as turning left
        self.assertTrue(right["kept"])
        self.assertEqual(tp.load()["turn_right"]["off"], {"left leg": -2.9, "right leg": 0.4})

    def test_he_picks_up_where_he_stopped(self):
        body = Body(bad=0.0)
        self.go(body, minutes=0.35)
        was = tp.load()["turn_left"]["partway"]
        n = len(body.asked)
        self.go(body, minutes=0.05)
        self.assertGreaterEqual(len(was["best"]), tp.BASE_TURNS)
        self.assertNotEqual(body.asked[n:][0][1], None)
        now = tp.load()["turn_left"]["partway"]
        self.assertGreaterEqual(len(now["best"]) + len((now["new"] or {}).get("turns", [])), len(was["best"]))
        self.assertEqual(now["first"], was["first"])

    def test_nonsense_from_his_mind_and_he_still_practices(self):
        for reply in ("purple", '{"pick": 99}', '{"pick": "all of them"}'):
            tp.save({})
            self.go(Body(bad=0.0), minutes=6, mind=Mind(reply))
            self.assertTrue(tp.load()["turn_left"]["tries"])

    def test_enough_falls_is_enough(self):
        body = Body(lambda n: 60)
        p = self.go(body)
        self.assertEqual((p.falls, p.reason, body.writes), (tp.MAX_FALLS, "falls", 0))

    def test_nobody_stands_him_up(self):
        body = Body(lambda n: 60)
        body.up_after = 0
        p = self.go(body)
        self.assertEqual((len(body.asked), p.reason), (1, "fell"))

    def test_stop_and_a_stop_button(self):
        body = Body()
        p = self.go(body, wait=False, real=0.0005)
        while len(body.asked) < 4:
            time.sleep(0.001)
        p.stop()
        n = len(body.asked)
        p.thread.join(5)
        self.assertLessEqual(len(body.asked), n + 1)
        self.assertEqual((p.reason, body.writes), ("stopped", 0))
        body = Body()
        p = self.go(body, wait=False, real=0.0005)
        while len(body.asked) < 4:
            time.sleep(0.001)
        body.stops += 1
        p.thread.join(5)
        self.assertEqual((p.thread.is_alive(), p.reason), (False, "stopped"))

    def test_he_holds_still_while_you_talk(self):
        body = Body()
        p = self.go(body, wait=False, real=0.0005)
        while len(body.asked) < 3:
            time.sleep(0.001)
        p.pause()
        n = len(body.asked)
        time.sleep(0.1)
        self.assertEqual(len(body.asked), n)
        p.resume(0)
        while len(body.asked) < n + 2:
            time.sleep(0.001)
        p.stop()
        p.thread.join(5)

    def test_he_wont_start_when_he_cant_do_it_right(self):
        for change, words in ((dict(can_try=False), "update"), (dict(tilt="off"), "tilt sensor"),
                              (dict(lost=True), "reach"), (dict(fallen=True, up_after=0, down=0), "Stand me up")):
            body = Body()
            for k, v in change.items():
                setattr(body, k, v)
            self.go(body)
            self.assertIn(words, self.line)
            self.assertEqual(body.asked, [])

    def test_your_new_numbers_are_the_new_start(self):
        body = Body(bad=0.0)
        self.go(body, minutes=2)
        body.saved["turn_left"]["poses"][1][:2] = [75, 75]
        self.go(body, minutes=2)
        self.assertEqual(tp.load()["turn_left"]["base"]["poses"][1], [75, 75, 50, 50])
        self.assertIn("already", tp.put_back(body))            # and he never undoes what G set by hand
        self.assertEqual(body.saved["turn_left"]["poses"][1][:2], [75, 75])

    def test_the_words(self):
        for t, m in (("practice your turns", 10), ("tars practice your turns for 5 minutes", 5), ("pratice ur turns", 10),
                     ("can you practice turning for fifteen minutes", 15), ("go work on your turns", 10),
                     ("practise your turning for 90 min", 20), ("ok lets practice your truns", 10)):
            self.assertEqual(tp.wants(t), m, t)
        for t in ("did you practice your turns", "how did practice go", "dont practice your turns", "turn left",
                  "practice your jokes", "why do you practice your turns", "he should turn back", "we took turns"):
            self.assertIsNone(tp.wants(t), t)
        for t in ("put my turns back", "put your turns back", "put the turns back to my numbers", "reset your turns",
                  "go back to my turns", "set your turns back please"):
            self.assertTrue(tp.wants_back(t), t)
        for t in ("turn back", "turn around and go back", "practice your turns", "dont reset your turns", "put the couch back"):
            self.assertFalse(tp.wants_back(t), t)


if __name__ == "__main__":
    unittest.main()
