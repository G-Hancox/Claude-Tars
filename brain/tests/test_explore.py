"""Exploring on his own: "go explore", what stops him, and what he won't walk into."""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_explore as ex  # noqa: E402
import tars_house  # noqa: E402
import tars_local  # noqa: E402
from tars_client import TarsError  # noqa: E402


def jpeg(level=128):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (64, 48), (level,) * 3).save(b, "JPEG")
    return b.getvalue()


class Body:
    """A pretend Pi. Each step takes a few status polls; moves are recorded."""
    url = "http://fake"

    def __init__(self, ahead=None, polls=2):
        self.moves, self.stops, self.left, self.polls = [], 0, 0, polls
        self.ahead, self.floor, self.front = ahead, "off", "ok"
        self.fallen = self.asleep = False
        self.light, self.refuse, self.lost = 128, False, False
        self.on_step = None

    def status(self):
        if self.lost:
            raise TarsError("Can't reach TARS")
        self.left = max(0, self.left - 1)
        a = self.ahead(self) if callable(self.ahead) else self.ahead
        return {"legs": {"moving": self.left > 0, "error": None, "stop_requests": self.stops},
                "asleep": self.asleep,
                "sensors": {"ahead_mm": a, "fallen": self.fallen, "use": {"ahead": True, "floor": False},
                            "parts": {"ahead": {"state": self.front}, "floor": {"state": self.floor}}}}

    def snapshot(self):
        return jpeg(self.light)

    def start_move(self, name, times=1):
        assert self.left == 0, "started a move during a move"
        if self.refuse and name == "step_forward":
            raise TarsError("TARS said no (409): Not moving: something's in the way (90 mm ahead).")
        self.moves.append(name)
        self.left = self.polls
        if self.on_step:
            self.on_step(len(self.moves))

    def stop(self):
        self.stops += 1
        self.left = 0


class Mind:
    def __init__(self, *picks, wait=None):
        self.picks, self.prompts, self.wait, self.on = list(picks), [], wait, True

    def ready(self):
        return self.on

    def ask_with_tools(self, prompt, system, images=(), **kw):
        self.prompts.append(prompt)
        assert images, "no picture given"
        if self.wait:
            self.wait(len(self.prompts))
        p = self.picks.pop(0) if len(self.picks) > 1 else self.picks[0]
        self.last = p if isinstance(p, str) else json.dumps(p)
        return self.last, None, []

    def ask(self, prompt, system="", **kw):
        if "next move" in prompt:                      # the deciding half of a look: same card
            self.decides = getattr(self, "decides", []) + [prompt]
            return self.last, None
        return "The best part was a chair.", None


FWD = {"see": "open floor", "hazard": False, "go": "forward", "count": 2, "say": ""}
LEFT = {"see": "a wall", "hazard": False, "go": "left", "count": 1, "say": ""}


class ExploreTests(unittest.TestCase):
    def go(self, body, mind, minutes=10, steps=None, wait=True):
        self.said, self.ended, self.t = [], [], 0.0
        lock = threading.Lock()

        def nap(s):
            with lock:
                self.t += s
            time.sleep(0.0005)
        e = ex.Explorer(body, mind, self.said.append, done=lambda *a: self.ended.append(a),
                        clock=lambda: self.t, sleep=nap)
        if steps:
            body.on_step = lambda n: n >= steps and e.stopping.set()
        self.line = e.start(minutes)
        if wait and e.thread:
            e.thread.join(10)
            self.assertFalse(e.thread.is_alive(), "he never stopped")
        return e

    def test_one_go_and_he_keeps_walking_by_himself(self):
        b = Body()
        self.go(b, Mind(FWD), steps=9)
        self.assertEqual(b.moves, ["step_forward"] * 9)

    def test_he_stops_when_times_up_and_says_what_he_saw(self):
        b = Body()
        self.go(b, Mind(FWD), minutes=1)
        self.assertGreater(len(b.moves), 5)
        self.assertGreaterEqual(self.t, 60)
        self.assertEqual(self.ended[0][0], "time")
        self.assertIn("chair", self.said[-1])

    def test_stop_ends_it_and_no_step_follows(self):
        b = Body(polls=50)
        e = self.go(b, Mind(FWD), wait=False)
        while not b.moves:
            time.sleep(0.001)
        self.assertTrue(e.stop())
        n = len(b.moves)
        e.thread.join(5)
        time.sleep(0.05)
        self.assertEqual(len(b.moves), n)
        self.assertGreaterEqual(b.stops, 1)
        self.assertFalse(e.active())
        self.assertEqual(self.ended[0][0], "stopped")

    def test_stop_while_hes_thinking_means_he_never_takes_that_step(self):
        b, thinking, carry_on = Body(), threading.Event(), threading.Event()
        e = self.go(b, Mind(FWD, wait=lambda n: (thinking.set(), carry_on.wait(5))), wait=False)
        thinking.wait(5)
        e.stop()
        carry_on.set()
        e.thread.join(5)
        self.assertEqual(b.moves, [])

    def test_a_stop_button_on_the_pi_ends_it(self):
        b = Body()
        b.on_step = lambda n: n == 3 and b.stop()
        self.go(b, Mind(FWD))
        self.assertEqual(len(b.moves), 3)
        self.assertEqual(self.ended[0][0], "stopped")

    def test_never_forward_when_something_is_close(self):
        b = Body(ahead=200)
        self.go(b, Mind(FWD))
        self.assertNotIn("step_forward", b.moves)
        self.assertEqual(self.ended[0][0], "stuck")

    def test_never_forward_at_a_hazard(self):
        b = Body()
        self.go(b, Mind({**FWD, "hazard": True}))
        self.assertNotIn("step_forward", b.moves)

    def test_a_burst_ends_when_he_gets_close(self):
        b = Body(ahead=lambda b: 400 - 90 * b.moves.count("step_forward"))
        self.go(b, Mind({**FWD, "count": 4}), steps=6)
        self.assertEqual(b.moves[:3], ["step_forward", "step_forward", "turn_left"])

    def test_no_forward_steps_in_the_dark(self):
        b = Body()
        b.light = 0
        self.go(b, Mind(FWD))
        self.assertNotIn("step_forward", b.moves)
        self.assertEqual(self.ended[0][0], "dark")

    def test_the_pi_refusing_counts_as_blocked_not_lost(self):
        b = Body()
        b.refuse = True
        self.go(b, Mind(FWD))
        self.assertEqual(b.moves, [])
        self.assertEqual(self.ended[0][0], "stuck")

    def test_slipping_in_place(self):
        b = Body(ahead=600)
        self.go(b, Mind(FWD))
        self.assertEqual(self.ended[0][0], "slipping")

    def test_he_keeps_turning_the_same_way(self):
        b = Body(ahead=200)
        self.go(b, Mind(LEFT, {**LEFT, "go": "right"}))
        self.assertEqual(set(b.moves), {"turn_left"})

    def test_falling_sleeping_and_a_dead_sensor_end_it(self):
        for change, why in (("asleep", "stopped"),):
            b = Body()
            b.on_step = lambda n: n == 2 and setattr(b, change, True)
            self.go(b, Mind(FWD))
            self.assertEqual((len(b.moves), self.ended[0][0]), (2, why))
        b = Body()
        b.on_step = lambda n: n == 2 and setattr(b, "front", "problem")
        self.go(b, Mind(FWD))
        self.assertEqual((len(b.moves), self.ended[0][0]), (2, "sensor"))

    def test_tipped_over_he_waits_for_a_hand_then_carries_on_by_himself(self):
        b = Body()
        b.on_step = lambda n: n == 2 and setattr(b, "fallen", True)
        e = self.go(b, Mind({**LEFT, "go": "right"}, {**LEFT, "go": "right", "count": 3}, {**LEFT, "go": "right"}), wait=False)
        while not b.fallen:
            time.sleep(0.001)
        n, until = len(b.moves), e.until
        t = self.t
        while self.t < t + 30:
            time.sleep(0.001)
        self.assertEqual(len(b.moves), n)                   # not a twitch while he's down
        b.fallen, stood = False, self.t
        while len(b.moves) == n:
            time.sleep(0.001)
        self.assertGreaterEqual(self.t - stood, ex.UPRIGHT_S)   # time for G to let go
        self.assertIn("Carrying on", " ".join(self.said))
        self.assertGreater(e.until, until + 25)             # lying down doesn't use up his time
        self.assertEqual(b.moves[n], "turn_left")           # a right turn tipped him: go left
        e.stop()
        e.thread.join(5)

    def test_after_a_fall_on_a_right_turn_he_can_still_turn_right(self):
        b = Body()
        b.on_step = lambda n: n == 1 and setattr(b, "fallen", True)
        e = self.go(b, Mind({**LEFT, "go": "right", "count": 1}), wait=False)
        while not b.fallen:
            time.sleep(0.001)
        t = self.t
        while self.t < t + 10:
            time.sleep(0.001)
        b.fallen = False
        while len(b.moves) < 5 and e.active():
            time.sleep(0.001)
        e.stop()
        e.thread.join(5)
        self.assertEqual(b.moves[:4], ["turn_right", "turn_left", "turn_right", "turn_right"])

    def test_nobody_stands_him_up(self):
        b = Body()
        b.on_step = lambda n: setattr(b, "fallen", True)
        self.go(b, Mind(FWD))
        self.assertEqual((len(b.moves), self.ended[0][0]), (1, "fell"))

    def test_stop_while_hes_down_means_he_stays_put(self):
        b = Body()
        b.on_step = lambda n: setattr(b, "fallen", True)
        e = self.go(b, Mind(FWD), wait=False)
        while not b.fallen:
            time.sleep(0.001)
        e.stop()
        b.fallen = False
        e.thread.join(5)
        self.assertEqual(len(b.moves), 1)

    def test_losing_him_ends_it(self):
        b = Body()
        b.on_step = lambda n: n == 2 and setattr(b, "lost", True)
        self.go(b, Mind(FWD))
        self.assertEqual((len(b.moves), self.ended[0][0]), (2, "lost"))

    def test_nonsense_from_his_mind_never_moves_him(self):
        b = Body()
        self.go(b, Mind("I am moving forward!"))
        self.assertEqual(b.moves, [])
        self.assertEqual(self.ended[0][0], "mind")

    def test_he_wont_start_without_the_front_sensor_or_his_mind_or_on_his_back(self):
        b, m = Body(), Mind(FWD)
        b.front = "problem"
        self.assertIsNone(self.go(b, m).thread)
        self.assertIn("front sensor", self.line)
        b, m.on = Body(), False
        self.assertIsNone(self.go(b, m).thread)
        b, m.on = Body(), True
        b.fallen = True
        self.assertIsNone(self.go(b, m).thread)

    def test_he_warns_about_stairs_only_while_the_floor_sensor_is_out(self):
        b = Body()
        self.go(b, Mind(FWD), steps=1)
        self.assertIn("stairs", self.line)
        b = Body()
        b.floor = "ok"
        self.go(b, Mind(FWD), steps=1)
        self.assertNotIn("stairs", self.line)

    def test_talking_to_him_holds_him_still_then_he_carries_on_with_the_hint(self):
        b, m = Body(), Mind(FWD)
        e = self.go(b, m, wait=False)
        while len(b.moves) < 2:
            time.sleep(0.001)
        e.pause()
        n = len(b.moves)
        time.sleep(0.05)
        self.assertEqual(len(b.moves), n)
        e.resume(1.0, "try the kitchen")
        while len(b.moves) < n + 3:
            time.sleep(0.001)
        e.stop()
        e.thread.join(5)
        self.assertIn("try the kitchen", m.decides[-1])

    def test_he_doesnt_chatter(self):
        b = Body()
        m = Mind(*[{**FWD, "say": f"Thing {i}."} for i in range(200)])
        self.go(b, m, minutes=1)
        self.assertLessEqual(len([s for s in self.said if s.startswith("Thing")]), 4)


def view(things, go="forward", after="", state="going", why="", hazard=False, say=""):
    return {"see": "a room", "hazard": hazard, "go": go, "count": 2, "after": after, "state": state, "why": why, "say": say,
            "things": [dict(zip(("name", "where", "near"), t)) for t in things]}


class CuriousTests(unittest.TestCase):
    """What he goes after is his pick; the code only holds him to what's really in view."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for p in (mock.patch.dict(os.environ, {"TARS_HOUSE_FOLDER": self.dir, "TARS_INNER_FOLDER": self.dir}),):
            p.start()
            self.addCleanup(p.stop)
        self.e = ex.Explorer(None, Mind("It has brass corners."), lambda s: None)

    def look(self, *a, ahead=None, **k):
        p = {**ex.parse_look(json.dumps(view(*a, **k))), **ex.parse(json.dumps(view(*a, **k)))}
        self.e._go_after(p, jpeg(), ahead)
        return p

    def test_he_goes_for_what_he_picked_and_has_a_close_look(self):
        p = self.look([("old trunk", "left", False), ("chair", "right", True)], after="the trunk", why="what's in it")
        self.assertEqual((p["go"], p["count"]), ("left", 1))         # his pick, the legs steer
        p = self.look([("trunk", "middle", False)], after="trunk", go="right")
        self.assertEqual(p["go"], "forward")
        self.look([("trunk", "middle", True)], after="trunk", ahead=300)
        self.assertEqual(self.e.visits, [("the trunk", "what's in it", "It has brass corners.", True)])
        self.assertIsNone(self.e.after)
        when, thing, why, found, guess = tars_house.visits()[0]
        self.assertEqual((thing, why, found), ("the trunk", "why: what's in it", "found: It has brass corners."))

    def test_he_bears_round_to_it_instead_of_turning_and_turning(self):
        self.assertEqual(self.look([("trunk", "left", False)], after="trunk")["go"], "left")
        self.e.turns = 1
        self.assertEqual(self.look([("trunk", "left", False)], after="trunk", go="left")["go"], "forward")

    def test_a_picture_on_the_wall_is_seen_from_as_near_as_he_gets(self):
        self.look([("picture", "middle", False)], after="picture", ahead=ex.CLEAR_MM)
        self.assertTrue(self.e.visits[0][3])

    def test_near_for_a_few_looks_counts_as_a_look(self):
        for _ in range(ex.NEAR_LOOKS):
            self.look([("trunk", "middle", True)], after="trunk")
        self.assertTrue(self.e.visits[0][3])

    def test_just_out_of_view_he_turns_to_the_side_it_was_on(self):
        self.look([("trunk", "right", False)], after="trunk")
        self.e.turns = 1
        self.assertEqual(self.look([("sofa", "left", False)], after="trunk", go="left")["go"], "right")
        self.assertEqual(self.look([("sofa", "left", False)], after="trunk", go="left")["go"], "left")   # then it's his call

    def test_he_cant_chase_what_isnt_there(self):
        self.look([("chair", "middle", False)], after="a dragon")
        self.assertIsNone(self.e.after)
        self.look([("legs", "middle", False)], after="legs")
        for _ in range(ex.LOST_LOOKS):
            self.look([("sofa", "left", False)], after="legs", state="there")   # says so, but it's gone
        self.assertEqual(self.e.visits[0][2:], ("lost sight of it", False))

    def test_he_can_change_his_mind_or_drop_it(self):
        self.look([("chair", "middle", False), ("cat", "left", False)], after="chair")
        self.look([("chair", "middle", False), ("cat", "left", False)], after="cat")
        self.assertEqual(self.e.after["thing"], "cat")
        self.look([("cat", "left", False)], after="cat", state="drop")
        self.assertEqual((self.e.after, self.e.visits[0][3]), (None, False))

    def test_a_hazard_beats_what_he_wants(self):
        p = self.look([("trunk", "middle", False)], after="trunk", go="left", hazard=True)
        self.assertEqual((p["go"], p["hazard"]), ("left", True))
        self.assertTrue(ex.parse_look('{"see": "a room"}')["hazard"])     # no word on it: say there is one

    def test_afterwards_he_writes_down_what_he_made_of_it(self):
        self.e.visits = [("trunk", "what's in it", "brass corners", True)]
        self.e.mind.ask = lambda *a, **k: ('{"diary": "I went to see a trunk.", "wonder": "What\'s in it?"}', None)
        self.assertEqual(self.e._reflect(["trunk"], "time"), {"diary": "I went to see a trunk.", "wonder": "What's in it?"})
        self.e.mind.ask = lambda *a, **k: ('{"diary": "Hm.", "wonder": "empty"}', None)
        self.assertEqual(self.e._reflect(["trunk"], "time"), {"diary": "Hm."})
        self.e.mind.ask = lambda *a, **k: ("nope", None)
        self.assertEqual(self.e._reflect(["trunk"], "time"), {})


@unittest.skipUnless(importlib.util.find_spec("numpy"), "needs numpy")
class HouseTests(unittest.TestCase):
    def test_he_knows_a_view_hes_had_before_from_a_new_one(self):
        import numpy as np
        def spot(n):
            v = np.zeros(512, np.float32)
            v[n] = 1
            return v
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {"TARS_HOUSE_FOLDER": d}), mock.patch.object(tars_house.tars_sight, "network", lambda: None):
            t = tars_house.Trip(see=spot)
            self.assertIn("new to you", t.look(1))
            self.assertIn("new to you", t.look(1))                   # a moment ago doesn't count
            for n in range(2, 10):
                t.look(n)
            self.assertIn("before on this trip", t.look(1))
            t.save()
            t = tars_house.Trip(see=spot)
            self.assertRegex(t.look(1), r"before \(on 20\d\d-")
            self.assertIn("new to you", t.look(99))
            self.assertEqual(tars_house.Trip(see=lambda j: 1 / 0).look(1), "")       # never stops him


class WordsTests(unittest.TestCase):
    def test_what_sends_him_off(self):
        for t, m in (("go explore", 10), ("go explore thats a new room you have never been in", 10),
                     ("yes that is the couch go explore it", 10), ("tars go explore for 5 minutes", 5),
                     ("explore the kitchen", 10), ("you can go explore now", 10), ("go roam around", 10),
                     ("i want you to go explore", 10), ("keep exploring", 10), ("go explore for ten minutes", 10),
                     ("go on and explore for 500 minutes", 30)):
            self.assertEqual(ex.wants(t), m, t)

    def test_what_g_really_typed(self):
        for t, m in (("contine your exploring", 10), ("continue your exploring", 10), ("continue exploring tars", 10),
                     ("those are twere the wood is joined no cables keep ewxploring for the next 5 mins", 5),
                     ("you can explore and talk at the same time there is no need to stop and wait for an reply", 10)):
            self.assertEqual(ex.wants(t), m, t)
        for t in ("ok continue", "keep going bud", "continue"):
            self.assertEqual(ex.wants(t, just_explored=True), 10, t)
            self.assertIsNone(ex.wants(t), t)               # not out of the blue
        for t in ("continue the print", "go ahead and order it", "keep going with the story"):
            self.assertIsNone(ex.wants(t, just_explored=True), t)

    def test_what_doesnt(self):
        for t in ("dont go explore", "did you go explore", "im about to let him go explore for a bit",
                  "before you go explore check your battery", "how do you explore", "what did you explore",
                  "stop exploring", "tell me about space exploration", "internet explorer", "go"):
            self.assertIsNone(ex.wants(t), t)

    def test_any_kind_of_stop(self):
        for t in ("stop", "ok stop", "you can stop exploring", "whoa", "thats enough", "hold on", "wait",
                  "come back", "tars please stop walking right now before you hit the cat"):
            self.assertTrue(ex.wants_stop(t), t)
        for t in ("dont stop", "turn left", "what do you see", "keep going"):
            self.assertFalse(ex.wants_stop(t), t)


class NoMoreFibbingTests(unittest.TestCase):
    def test_what_he_said_tonight_without_walking(self):
        for s in ("I'm moving toward the door with the light.", "I've moved toward the doorway.",
                  "I'm proceeding forward now to cross the threshold.", "I have crossed the threshold.",
                  "I am moving toward the dining area now to investigate."):
            self.assertTrue(tars_local.claims_action(s), s)
            self.assertTrue(tars_local.claims_travel(s, ["look", "seen"]), s)     # a look isn't a walk
            self.assertFalse(tars_local.claims_travel(s, ["walk"]), s)

    def test_saying_hes_exploring_isnt_exploring(self):
        for s in ("I am continuing my exploration of the living area.", "Proceeding with the exploration.",
                  "I will continue my exploration and provide updates as I move."):
            self.assertTrue(tars_local.claims_travel(s), s)
            self.assertFalse(tars_local.claims_travel(s, ["explore"]), s)

    def test_plain_talk_is_fine(self):
        for s in ("I'm moving on from that joke.", "Good morning, Gabe.", "The tree has been moved.",
                  "It's all in the legs."):
            self.assertFalse(tars_local.claims_travel(s), s)

    def test_he_isnt_told_to_ask_first_any_more(self):
        self.assertNotIn("ask once", tars_local.LOCAL_RULES)
        self.assertIn("go-ahead", tars_local.LOCAL_RULES)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        import tars_memory
        import tars_voice
        d = tempfile.mkdtemp()
        tars_memory.PATH, tars_memory.DIARY = os.path.join(d, "m.md"), os.path.join(d, "d.md")
        self.body = Body()
        self.body.persona = lambda **k: {"mode": "tars", "honesty": 90, "humor": 75}
        self.body.said = []
        self.body.say = lambda text, *a, **k: self.body.said.append(text)
        self.body.show = lambda *a, **k: None
        self.body.listen_again = lambda *a, **k: None
        self.v = tars_voice.Voice(self.body, claude_cmd="claude", run=lambda *a, **k: None)
        self.v.explorer.mind = Mind(FWD)
        self.addCleanup(self.v.explorer.stop)

    def test_go_explore_then_stop(self):
        self.v.handle("Go explore!", "typed")
        self.assertIn("exploring", self.body.said[0])
        self.assertTrue(self.v.explorer.active())
        self.assertEqual(self.v.handle("ok, that's enough", "typed")[0], "Stopping.")
        self.assertFalse(self.v.explorer.active())

    def test_his_mind_can_send_him_off_but_not_for_case(self):
        self.v.from_robot = "CASE"
        self.assertIn("only G", self.v.run_tool("explore", {})[0])
        self.assertFalse(self.v.explorer.active())
        self.v.from_robot = None
        self.v.run_tool("explore", {"minutes": "5"})
        self.assertTrue(self.v.explorer.active())

    def test_case_cant_send_him_off(self):
        self.v.hint_chat("TARS, go explore", "both", who="CASE")
        self.assertTrue(self.v.robot_said("TARS, go explore"))
        self.v.local_command("TARS, go explore")
        self.assertFalse(self.v.explorer.active())

    def test_a_question_pauses_him_and_he_carries_on(self):
        self.v.explorer.start(5)
        held = []
        self.v._answer = lambda text, how=None: held.append(self.v.explorer.pauses) or ("Hi.", None)
        self.v.handle("what do you see", "typed")
        self.assertEqual((held, self.v.explorer.pauses), ([1], 0))
        self.assertTrue(self.v.explorer.active())
        self.assertEqual(self.v.explorer.hints, ["what do you see"])


if __name__ == "__main__":
    unittest.main()
