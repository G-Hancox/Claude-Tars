"""TARS practices his turns: he tries small changes to them, feels how each one went, and keeps what's better.

G's idea (Dec 31): start from the numbers G set, and when he falls let him work out what went wrong. He only
does it when G says "practice your turns", with G there to catch him.

How it goes: a few turns of G's own first, left then right (which also keeps him on the spot). Then, for each
way, one small change at a time. HE picks which change and says why; what he can pick from, the measuring and
the verdict are plain code:
- Servo play means the same turn never lands the same twice, so one good turn proves nothing. A change gets
  TRY_TURNS turns, with turns on his best numbers mixed in. If it looks better it has to do it all over again
  on SURE_TURNS new ones, judged on their own, so a lucky streak doesn't count twice.
- The gyro says how far he tipped and how far he turned (the Pi's tars.motion). A change has to tip him
  clearly less, fall no more often, and still turn him as far: the steadiest turn is one that doesn't turn.
- Numbers being tried are sent with that one turn and never saved. Only a proven one is saved on the Pi, and
  G's own are kept in turns.json: "put my turns back" restores them.
- He stays near G's numbers (KNOBS), and the Pi refuses anything far from the saved ones. Stop, the sensors
  and the fall rule work as they always do; none of them is his to change.
"""
import copy
import datetime as dt
import difflib
import json
import math
import os
import re
import statistics
import threading
import time

import tars_inner
import tars_memory
from tars_client import TarsError

DEFAULT_MINUTES, MAX_MINUTES = 10, 20
BASE_TURNS = 5          # turns on his best numbers before anything is tried
TRY_TURNS, SURE_TURNS = 5, 6
KEEP_TURNS = 24         # how many of the newest turns on his best numbers count
RECENT = 8              # how far he's turning lately: this many of his newest turns
MAX_FALLS = 6           # that's enough falling for one go
FELL = 60.0             # what a fall counts as, in degrees
FEWEST_DEG = 1.0        # better by less than this isn't worth having
LOOKS_BETTER, IS_BETTER = 1.3, 1.6      # how sure he has to be (surer) the first time, and on the new turns
CARRY_ON_H = 12         # stopped partway through a try: next time, within this many hours, he picks it up again
FURTHEST = 14.0         # no number in a position ever goes further than this from G's
TURNS_AS_FAR = 0.85     # a change has to turn him at least this much of what G's numbers do
BARELY_TURNS = 3.0      # degrees: less than this and there's nothing to compare
STEP_TIMEOUT_S, HELP_WAIT_S, UPRIGHT_S, REST_S = 30, 180, 4, 1.0
SIDES = ("turn_left", "turn_right")
PARTS = ["standing", "body going up", "legs swinging", "body coming down", "legs going back", "standing up straight"]


def _heights(parts):
    def f(n, by):
        for i in parts:
            n["poses"][i][0] += by
            n["poses"][i][1] += by
    return f


def _leg(leg):
    """Swing one leg further from (or nearer to) the middle, whichever way it goes in this turn."""
    def f(n, by):
        for i in (2, 3):
            at = n["poses"][i][leg]
            n["poses"][i][leg] = at + (by if at >= 50 else -by)
    return f


def _shift(n, by):
    for i in (2, 3):
        n["poses"][i][2] += by
        n["poses"][i][3] += by


def _tilt(n, by):
    for i in (1, 2):
        n["poses"][i][0] += by
        n["poses"][i][1] -= by


def _speed(part):
    def f(n, by):
        n["speeds"][part] += by
    return f


# Steps are as big as they are so a real difference shows over his wobble in a handful of turns. The swing is
# never slowed: that's what made him tip (Dec 31).
# name: (what more of it is, what less of it is, how, one step, least and most away from G's number, which part)
KNOBS = {
    "swing speed": ("swing the legs quicker", "swing the legs slower", _speed(2), 0.1, 0, 0.4, 2),
    "left leg": ("swing the left leg further", "swing the left leg less far", _leg(2), 5, -6, 6, 2),
    "right leg": ("swing the right leg further", "swing the right leg less far", _leg(3), 5, -6, 6, 2),
    "lift": ("lift the body higher for the swing", "keep the body lower for the swing", _heights((1, 2)), 6, -12, 12, 2),
    "lean": ("swing both legs a little further back", "swing both legs a little further forward", _shift, 3, -6, 6, 2),
    "tilt": ("lift the left side a little higher than the right", "lift the right side a little higher than the left",
             _tilt, 3, -6, 6, 2),
    "lift speed": ("lift the body quicker", "lift the body slower", _speed(1), 0.1, -0.2, 0.3, 1),
    "drop": ("don't tuck the legs up as far when the body comes down", "tuck the legs up further when the body comes down",
             _heights((3, 4)), 6, -12, 12, 3),
    "drop speed": ("bring the body down quicker", "bring the body down slower", _speed(3), 0.1, -0.2, 0.3, 3),
}

PICK = """You are {name}, a two-legged robot learning to turn {side} without tipping over. You turn by lifting your body on both legs,
swinging the legs opposite ways, then dropping onto your base. Going too slowly in the swing made you tip more, not less.
What you know comes only from the measurements you're given. Pick ONE change to try next from the numbered list, whichever you think
will make you tip less, and give your reason from the measurements. Reply with only JSON:
{{"pick": number, "why": "your reason, one short sentence", "say": "one short spoken line telling G what you'll try, dry humor {humor} percent"}}"""

_WORDS = ("practice", "practise", "turning", "turns", "back", "reset", "original")
ORDER = re.compile(r"^(?:(?:hey|ok|okay|tars|case|please|now|so|and|then|alright|can you|could you|will you|would you|i want you to|"
                   r"you can|you should|lets|let us|go|start|begin|try to|to) )*"
                   r"(?:practi[cs](?:e|ing)|work(?:ing)? on|train(?:ing)?|learn(?:ing)? to|improve) "
                   r"(?:on |at |up on )?(?:your |ur |the |how you |some |better )*(?:turns?|turning)\b(?P<rest>.*)$")
BACK = re.compile(r"\b(?:put|set|change|switch|go) (?:\w+ ){0,3}?(?:turns?|turning)(?: \w+){0,2}? back\b"
                  r"|\b(?:put|set|change|switch|go) back (?:to )?(?:\w+ ){0,3}?(?:turns?|turning)\b"
                  r"|\breset (?:\w+ ){0,3}?(?:turns?|turning)\b")
NOT_NOW = re.compile(r"\b(dont|do not|not|never|stop|didnt|did|was|were|have you|how|when|why|what)\b")
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "fifteen": 15, "twenty": 20}


def tidy(t):
    out = []
    for w in t.split():
        near = [] if w in _WORDS or len(w) < 5 else difflib.get_close_matches(w, _WORDS, 1, 0.8)
        out.append(near[0] if near else {"trun": "turn", "truns": "turns", "tunrs": "turns", "bakc": "back"}.get(w, w))
    return " ".join(out)


def wants(t):
    """Minutes to practice for if this (lowercase, no punctuation) is G telling him to, else None."""
    m = ORDER.match(tidy(t))
    if not m or NOT_NOW.search(tidy(t)):
        return None
    n = re.search(r"\bfor (?:about |like |another )*(\d+|" + "|".join(NUMBERS) + r") (?:more )?min", m["rest"])
    if not n:
        return DEFAULT_MINUTES
    return max(1, min(MAX_MINUTES, int(n[1]) if n[1].isdigit() else NUMBERS[n[1]]))


def wants_back(t):
    t = tidy(t)
    return bool(BACK.search(t)) and not NOT_NOW.search(t)


# ---- what he's learned so far (turns.json) -------------------------------------------------------------

def _file():
    return os.path.join(os.environ.get("TARS_PRACTICE_FOLDER") or tars_memory.FOLDER, "turns.json")


def load():
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(d):
    os.makedirs(os.path.dirname(_file()), exist_ok=True)
    with open(_file() + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(_file() + ".tmp", _file())


def tidy_numbers(n):
    return {"speeds": [round(float(x), 2) for x in n["speeds"]],
            "poses": [[round(float(x), 1) for x in p] for p in n["poses"]]}


def saved_on_him(cal, move):
    t = cal["timing"][move]
    return tidy_numbers({"speeds": t["now"], "poses": t["poses"]})


def store_on_him(tars, move, numbers):
    """Save a turn's numbers on the Pi, the same way the Legs page does, and check they took."""
    tars.calibrate_legs(timing={"move": move, "speeds": numbers["speeds"]},
                        poses={"move": move, "poses": numbers["poses"]})
    if saved_on_him(tars.calibration(), move) != tidy_numbers(numbers):
        raise TarsError("the new numbers didn't save")


def put_back(tars):
    """G's own numbers again. Returns what to say."""
    d, done = load(), []
    try:
        cal = tars.calibration()
        for move in SIDES:
            mine = d.get(move) or {}
            now = saved_on_him(cal, move)
            if mine.get("kept") and now == mine["kept"] and now != mine["base"]:
                store_on_him(tars, move, mine["base"])
                done.append(move[5:])
                d[move] = {"base": mine["base"], "kept": None, "tries": []}
    except TarsError as e:
        return f"I couldn't put them back: {e}"
    finally:
        if done:
            save(d)
    if not done:
        return "My turns are already on your numbers. Nothing to put back."
    return f"Your numbers are back for turning {' and '.join(done)}."


# ---- measuring ------------------------------------------------------------------------------------------

def score(turn):
    return FELL if turn["fell"] else min(FELL, turn["peak"])


def falls(turns):
    return sum(t["fell"] for t in turns)


def turned(turns):
    """How far he gets round, on the turns he finished."""
    done = [t["turned"] for t in turns if not t["fell"]]
    return statistics.mean(done) if done else None


def typical(turns):
    """The middle one: a single wild turn doesn't move it, the way it would an average."""
    return statistics.median(score(t) for t in turns)


def surer(best, new):
    """How surely the new turns tip him less, counting only which of each pair is steadier (a rank test):
    0 is a coin toss, 1.3 is about 1 in 10 by luck, 1.6 about 1 in 20."""
    a, b = [score(t) for t in best], [score(t) for t in new]
    wins = sum((x > y) + 0.5 * (x == y) for x in a for y in b)
    n, m = len(a), len(b)
    return (wins - n * m / 2) / math.sqrt(n * m * (n + m + 1) / 12)


def verdict(best, new, sure, share=1.0):
    """(better?, why). best and new: lists of turns; sure: see surer; share: how far his best turns him, of what
    G's own numbers did. Distance is judged against his other turns from the same stretch: on Dec 31 his right
    turns shrank from 79 to 60 degrees as he went, on numbers that hadn't changed."""
    if falls(new) / len(new) > falls(best) / len(best):
        return False, "fell more"
    got, far = turned(new), turned(best[-RECENT:])
    if got is None or far and (abs(got) * share < TURNS_AS_FAR * abs(far) or got * far < 0):
        return False, "didn't turn me as far"
    gain = typical(best) - typical(new)
    if gain < 0:
        return False, "tipped me more"
    if gain < FEWEST_DEG or surer(best, new) < sure:
        return False, "no real difference"
    return True, f"usually tips me {gain:.0f} degree{'' if round(gain) == 1 else 's'} less"


def options(base, best, tried):
    """The small changes he can make from here: [(knob, +1 or -1, what it is, the numbers)]."""
    out = []
    for knob, (more, less, how, step, low, high, _) in KNOBS.items():
        for way, words in ((1, more), (-1, less)):
            n = copy.deepcopy(best["numbers"])
            how(n, way * step)
            n = tidy_numbers(n)
            off = best["off"].get(knob, 0) + way * step
            ok = low - 1e-6 <= off <= high + 1e-6 and all(0.05 <= s <= 2 for s in n["speeds"]) \
                and all(1 <= x <= 100 and abs(x - g) <= FURTHEST for p, q in zip(n["poses"], base["poses"]) for x, g in zip(p, q))
            if ok and n not in tried:
                out.append((knob, way, words, n))
    return out


def reach(cal, move, numbers):
    """How far each leg really swings in a turn, in servo units: the same percent isn't the same distance
    each way, because standing isn't in the middle of a servo's range. (left leg, right leg)"""
    out = []
    for joint, i in (("left_leg", 2), ("right_leg", 3)):
        j = cal["joints"][joint]
        (lo, hi), mid, p = j["ends"], j["preset"], numbers["poses"][2][i]
        out.append(round(abs((mid - lo) * (50 - p) / 49 if p <= 50 else (hi - mid) * (p - 50) / 50)))
    return tuple(out)


def match(cal, move, numbers, other):
    """The same turn with each leg swinging as far as it does in the other one (reach), or None if they
    already do, near enough. G's two turns mirror each other in percent but not on the servos: turning
    right swung the left leg 100 units, turning left only 81, and right is the way he fell (Dec 31)."""
    n = copy.deepcopy(numbers)
    for joint, i, want in zip(("left_leg", "right_leg"), (2, 3), reach(cal, SIDES[1 - SIDES.index(move)], other)):
        j, p = cal["joints"][joint], numbers["poses"][2][i]
        (lo, hi), mid = j["ends"], j["preset"]
        to = 50 - want * 49 / max(1, abs(mid - lo)) if p <= 50 else 50 + want * 50 / max(1, abs(hi - mid))
        by = to - p
        if abs(by) > 6:                     # as far as he may take one leg (KNOBS)
            return None
        for part in (2, 3):
            n["poses"][part][i] += by
    n = tidy_numbers(n)
    return None if max(abs(n["poses"][2][i] - numbers["poses"][2][i]) for i in (2, 3)) < 1 else n


class Practice:
    def __init__(self, tars, mind, say, name="TARS", done=None, clock=time.monotonic, sleep=time.sleep):
        self.tars, self.mind, self.say_line, self.name, self.done = tars, mind, say, name, done
        self.clock, self.sleep = clock, sleep
        self.stopping, self.gate = threading.Event(), threading.Lock()
        self.still = threading.Event()      # set once he's done moving and saving, before he sums up
        self.thread, self.pauses, self.resume_at, self.moving = None, 0, 0.0, False
        self.reason, self.humor, self.falls, self.turns, self.kept = None, 75, 0, 0, []

    def active(self):
        return bool(self.thread and self.thread.is_alive() and not self.stopping.is_set())

    # -- from the conversation ---------------------------------------------------------------
    def start(self, minutes=DEFAULT_MINUTES, humor=75):
        """Begin. Returns the line to say, whether or not he can."""
        if self.active():
            return "Already on it."
        if self.thread and self.thread.is_alive():
            self.thread.join(5)
            if self.thread.is_alive():
                return "Give me a second to finish stopping, then ask me again."
        try:
            st, cal = self.tars.status(), self.tars.calibration()
        except TarsError:
            return "I can't reach my legs right now."
        s = st.get("sensors") or {}
        if s.get("fallen"):
            return "Stand me up first, then I'll practice."
        if ((s.get("parts") or {}).get("tilt") or {}).get("state") != "ok":
            return "My tilt sensor isn't working, so I couldn't tell a good turn from a bad one."
        self.cal = cal
        problem = self._set_up(s)
        if problem:
            return problem
        self.reason, self.falls, self.turns, self.humor = None, 0, 0, humor
        self.pauses, self.stops_seen = 0, (st.get("legs") or {}).get("stop_requests")
        self.kept = []
        self.stopping.clear()
        self.still.clear()
        self.resume_at = self.clock() + 4   # let him finish saying so
        self.until = self.resume_at + minutes * 60
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self.OPENING.format(f"{minutes} minute{'' if minutes == 1 else 's'}")

    OPENING = ("Practicing my turns for {}, starting with your numbers. "
               "Stay close, I'll probably fall some. Say stop any time.")

    def _set_up(self, sensors):
        """Get ready to start. Returns why he can't, or None."""
        if not self.cal.get("can_try"):
            return "My body needs its update before I can practice."
        self.notes = load()
        self.sides = {m: self._side(m) for m in SIDES}
        try:
            save(self.notes)                # G's numbers are safe before anything moves
        except OSError as e:
            return f"I can't save a copy of your numbers, so I'm not touching them. {e}"
        return None

    def _side(self, move):
        """Where he is with one turn. If G has changed the numbers since, G's new ones are the start."""
        now, d = saved_on_him(self.cal, move), self.notes.get(move) or {}
        if not d.get("base") or now != (d.get("kept") or d["base"]):
            d = {"base": now, "kept": None, "tries": []}
        self.notes[move] = d
        side = {"best": {"numbers": now, "off": dict(d.get("off") or {}), "turns": []}, "new": None, "far": None,
                "count": 0, "out": False, "first": None}
        was = d.pop("partway", None)        # where he stopped last time, if that was today
        try:
            if was and 0 <= time.time() - was["t"] < CARRY_ON_H * 3600:
                side["best"]["turns"] = was["best"]
                side.update({k: was[k] for k in ("new", "far", "count", "first")})
        except (KeyError, TypeError):
            pass
        return side

    def stop(self, reason="stopped"):
        if not (self.thread and self.thread.is_alive()):
            return False
        self.reason = self.reason or reason
        self.stopping.set()
        self._halt()
        with self.gate:                     # and again, if a turn was just being started
            if self.moving:
                self._halt()
        return True

    def _halt(self):
        try:
            self.tars.stop()
        except TarsError:
            pass

    def pause(self, wait_s=20.0):
        with self.gate:
            self.pauses += 1
        t0 = self.clock()
        while self.moving and self.clock() - t0 < wait_s:
            self.sleep(0.1)

    def resume(self, after_s=1.0, hint=None):
        self.resume_at = self.clock() + after_s
        self.pauses = max(0, self.pauses - 1)

    # -- practicing --------------------------------------------------------------------------
    def _run(self):
        misses = 0
        try:
            while not self.stopping.is_set():
                if self.clock() >= self.until:
                    self.reason = self.reason or "time"
                    break
                jobs = self._jobs()
                if not jobs:
                    self.reason = "nothing left to try"
                    break
                for job in jobs:
                    if not self._wait() or self.clock() >= self.until:
                        break
                    try:
                        job()
                        misses = 0
                    except TarsError as e:
                        print(f"(practice: {e})", flush=True)
                        misses += 1
                        if misses >= 3:
                            self.stop("lost")
                        self.sleep(2)
        except Exception as e:  # noqa: BLE001 - never leave him turning on a bug
            print(f"(practice went wrong: {e!r})", flush=True)
            self.reason = self.reason or "error"
            self._halt()
        self.stopping.set()
        try:
            self._put_away()
        except Exception as e:  # noqa: BLE001
            print(f"(practice: couldn't save where he got to: {e!r})", flush=True)
        self.still.set()
        self._finish()

    def _jobs(self):
        """What to do next, in order: one turn each way. Empty once there's nothing left to try."""
        if all(s["out"] for s in self.sides.values()):
            return []
        return [lambda m=m, s=s: self._one(m, s) for m, s in self.sides.items()]

    def _put_away(self):
        for move, side in self.sides.items():
            if side["far"] is not None and not side["out"]:
                self.notes[move]["partway"] = {"t": time.time(), "best": side["best"]["turns"],
                                               **{k: side[k] for k in ("new", "far", "count", "first")}}
        save(self.notes)

    def _wait(self):
        """Hold while G's talking. False once it's over."""
        while not self.stopping.is_set() and (self.pauses or self.clock() < self.resume_at):
            self.sleep(0.2)
        return not self.stopping.is_set()

    def _one(self, move, side):
        """One turn that way: his best numbers, or what he's trying. Then judge it, if there's enough."""
        best, new = side["best"], side["new"]
        if new is None and len(best["turns"]) >= BASE_TURNS and not side["out"]:
            new = self._next(move, side)
        side["count"] += 1
        use = new if new and side["count"] % 3 else best       # every third turn is on his best, to compare
        turn = self._turn(move, use["numbers"])
        if turn is None:
            return
        use["turns"].append(turn)
        best["turns"] = best["turns"][-KEEP_TURNS:]
        if best["turns"] and side["far"] is None and len(best["turns"]) >= BASE_TURNS:
            side["far"] = turned(best["turns"])
            side["first"] = list(best["turns"])
            print(f"(practice: {move} on the numbers he started with: {self._tell(best['turns'])})", flush=True)
            if side["far"] is not None and abs(side["far"]) < BARELY_TURNS:
                side["out"] = True          # he's hardly turning: nothing to learn from
        if use is new:
            self._judge(move, side)

    def _judge(self, move, side):
        best, new, d = side["best"], side["new"], self.notes[move]
        n = len(new["turns"])
        hopeless = falls(new["turns"]) >= 2 and falls(new["turns"]) / n > falls(best["turns"]) / len(best["turns"])
        if n < (SURE_TURNS if new["again"] else TRY_TURNS) and not hopeless:
            return
        better, why = (False, "fell more") if hopeless else verdict(
            best["turns"], new["turns"], IS_BETTER if new["again"] else LOOKS_BETTER, d.get("share", 1.0))
        if better and not new["again"]:
            new["again"], new["turns"] = new["turns"], []       # it looks better: make sure it wasn't luck
            return
        new["turns"] = (new["again"] or []) + new["turns"]
        n = len(new["turns"])
        print(f"(practice: {move}, {new['what']}: {self._tell(new['turns'])}, against {self._tell(best['turns'])}: "
              f"{'KEPT' if better else 'no'}, {why})", flush=True)
        note = {"t": dt.datetime.now().isoformat(timespec="minutes"), "what": new["what"], "why": new["why"],
                "turns": n, "falls": falls(new["turns"]), "lean": round(typical(new["turns"]), 1), "result": why, "kept": better,
                "numbers": new["numbers"]}
        side["new"] = None
        if better:
            store_on_him(self.tars, move, new["numbers"])
            was = turned(best["turns"][-RECENT:])
            if was:
                d["share"] = round(min(1.0, d.get("share", 1.0) * abs(turned(new["turns"]) / was)), 3)
            off = {**best["off"], new["knob"]: round(best["off"].get(new["knob"], 0) + new["by"], 3)}
            if new["knob"] == "both legs":  # it counts toward how far each leg may go from G's number
                off.pop("both legs")
                for leg, i in (("left leg", 2), ("right leg", 3)):
                    off[leg] = round(abs(new["numbers"]["poses"][2][i] - 50) - abs(d["base"]["poses"][2][i] - 50), 1)
            side["best"] = {"numbers": new["numbers"], "off": off, "turns": new["turns"]}
            d.update(kept=new["numbers"], off=off)
            self.kept.append((move, new["what"], why))
            tars_inner.felt(f"found a steadier way to turn {move[5:]}", 1.5)
            self._say(f"That works. When I {new['what']}, turning {move[5:]} {why}. Keeping it.")
        d["tries"] = (d["tries"] + [note])[-60:]
        save(self.notes)

    def _next(self, move, side):
        """He picks what to try, from the changes that are left, with what he's measured in front of him."""
        best, d = side["best"], self.notes[move]
        tried = [t["numbers"] for t in d["tries"]] + [best["numbers"], d["base"]]
        left = options(d["base"], best, tried)
        same = match(self.cal, move, best["numbers"], self.sides[SIDES[1 - SIDES.index(move)]]["best"]["numbers"])
        if same and same not in tried and not best["off"]:
            left.insert(0, ("both legs", 1, f"swing each leg exactly as far as when I turn {SIDES[1 - SIDES.index(move)][5:]}", same))
        if not left:
            side["out"] = True
            return None
        worst = self._worst(best["turns"])
        l, r = reach(self.cal, move, best["numbers"])
        other = SIDES[1 - SIDES.index(move)]
        ol, orr = reach(self.cal, other, self.sides[other]["best"]["numbers"])
        facts = [f"Turning {move[5:]} now: {self._tell(best['turns'])}.",
                 f"You tip most in this part: {PARTS[worst]}.",
                 f"How far your legs swing: left {l}, right {r}. Turning {other[5:]}, they swing: left {ol}, right {orr}, "
                 f"and there: {self._tell(self.sides[other]['best']['turns']) if self.sides[other]['best']['turns'] else 'not tried yet'}."]
        facts += [f"Already tried: {t['what']}: {t['result']}{', kept' if t['kept'] else ''}." for t in d["tries"][-10:]]
        facts += ["You can try:"] + [f"{i}. {o[2]}" for i, o in enumerate(left, 1)]
        n, why, say = self._ask(facts, PICK.format(name=self.name, side=move[5:], humor=self.humor), len(left))
        pick = left[n - 1] if n else None
        if pick is None:                    # no word from his mind: the first one about his worst part
            pick = next((o for o in left if o[0] not in KNOBS or KNOBS[o[0]][6] == worst), left[0])
            why = f"I tip most with my {PARTS[worst]}"
        knob, way, what, numbers = pick
        side["new"] = {"knob": knob, "by": way * KNOBS[knob][3] if knob in KNOBS else 0, "what": what, "why": why, "numbers": numbers, "turns": [],
                       "again": None}
        side["count"] = 0
        print(f"(practice: {move}, trying: {what}. Why: {why})", flush=True)
        self._say(say or f"Turning {move[5:]}, I'll try this: {what}.")
        return side["new"]

    def _ask(self, facts, system, most):
        """His pick from a numbered list: (number, why, what to say), or (0, "", "") without a sensible one."""
        try:
            if self.mind and self.mind.ready():
                reply, problem = self.mind.ask("\n".join(facts), system)[:2]
                m = None if problem else re.search(r"\{.*\}", str(reply), re.S)
                got = json.loads(m.group(0)) if m else {}
                n = int(got.get("pick") or 0)
                if 1 <= n <= most:
                    return (n, *(" ".join(str(got.get(k) or "").split())[:200] for k in ("why", "say")))
        except Exception as e:  # noqa: BLE001 - he can still practice without his mind on it
            print(f"(practice: couldn't think it over: {e!r})", flush=True)
        return 0, "", ""

    @staticmethod
    def _worst(turns):
        by = {}
        for t in turns:
            by[t["part"]] = by.get(t["part"], 0) + score(t)
        return max(by, key=by.get) if by else 2

    @staticmethod
    def _tell(turns):
        got = turned(turns)
        return (f"{len(turns)} turns, {falls(turns)} falls, usually tipped {typical(turns):.1f} degrees"
                + (f", turned {abs(got):.0f}" if got is not None else ""))

    def _turn(self, move, numbers):
        """Turn once and say how it went, or None if it can't be counted."""
        asked = move
        if self.cal.get("swap_turns"):      # on this build "turn left" is done with the right turn's numbers
            asked = SIDES[1 - SIDES.index(move)]
        st, fell = self._move(asked, numbers, lambda legs: (legs.get("balance") or {}).get("peak"))
        if st is None:
            return None
        self.turns += 1
        b, turn = (st.get("legs") or {}).get("balance") or {}, None
        if b.get("move") == move and b.get("peak") is not None and b.get("did") != "called it off":
            turn = {"fell": fell, "peak": b["peak"], "part": b.get("part") or 0, "turned": b.get("turned") or 0.0}
        elif fell:
            turn = {"fell": True, "peak": FELL, "part": 2, "turned": 0.0}
        elif b.get("did") == "called it off":   # leaning before the swing: a bad start is this turn's doing too
            turn = {"fell": False, "peak": max([x for x in b.get("lean") or [] if x is not None] or [20.0]), "part": 1,
                    "turned": 0.0}
        self._rest(fell)
        return turn

    def _rest(self, fell):
        if fell:
            self._fell()
        elif not self.stopping.is_set():
            self.sleep(REST_S)

    def _move(self, asked, trial, peak):
        """One move, waited for: (his status after it, whether he fell), or (None, False) if it's not to be counted."""
        with self.gate:
            if self.stopping.is_set() or self.pauses:
                return None, False
            self.moving = True
            try:
                self.tars.start_move(asked, 1, trial=trial)
            except TarsError as e:
                self.moving = False
                if "tipped over" in str(e).lower():
                    self._fell()
                    return None, False
                raise
        try:
            t0, st = self.clock(), self.tars.status()
            while (st.get("legs") or {}).get("moving"):
                if self.clock() - t0 > STEP_TIMEOUT_S:
                    self.stop("legs")
                    return None, False
                self.sleep(0.15)
                st = self.tars.status()
        finally:
            self.moving = False
        legs = st.get("legs") or {}
        fell = bool((st.get("sensors") or {}).get("fallen"))
        if not fell and (peak(legs) or 0) > 30 and not self.stopping.is_set():
            self.sleep(1.0)                 # the Pi takes half a second to be sure he's down
            fell = bool((self.tars.status().get("sensors") or {}).get("fallen"))
        if legs.get("error"):
            self.stop("legs")
            return None, False
        if st.get("asleep") or legs.get("stop_requests") != self.stops_seen:
            self.stop("stopped")            # a Stop button somewhere
            return None, False
        return st, fell

    def _fell(self):
        """Down. Wait to be stood up; lying there doesn't use up the time."""
        self.falls += 1
        tars_inner.felt("fell over practicing", -0.5)
        t0, up = self.clock(), None
        if self.falls >= MAX_FALLS:
            self.stop("falls")
        while not self.stopping.is_set():
            now = self.clock()
            if now - t0 > HELP_WAIT_S:
                self.stop("fell")
                return
            try:
                fallen = (self.tars.status().get("sensors") or {}).get("fallen")
            except TarsError:
                fallen = True
            up = None if fallen else up if up is not None else now
            if up is not None and now - up >= UPRIGHT_S:
                self.until += now - t0
                return
            self.sleep(0.3)

    # -- done --------------------------------------------------------------------------------
    def _finish(self):
        """Say how it went, in plain numbers. What he was partway through trying is just forgotten."""
        lines = [{"falls": f"That's {self.falls} falls. Enough for one day.", "fell": "Nobody picked me up, so I'm done.",
                  "lost": "I lost touch with my body, so I stopped.", "legs": "Something's wrong with my legs, so I stopped.",
                  "error": "Something went wrong, so I stopped.", "nothing left to try": "I've tried everything I'm allowed to.",
                  }.get(self.reason, "Done practicing.")]
        lines += self._sum_up()
        line = " ".join(lines)
        print(f"(practice over: {self.reason}; {self.turns} {self.MOVES}, {self.falls} falls, {len(self.kept)} kept)", flush=True)
        if self.done:
            try:
                self.done(self.reason, line)
            except Exception as e:  # noqa: BLE001
                print(f"(couldn't note the practice: {e!r})", flush=True)
        self._say(line)

    MOVES = "turns"

    def _sum_up(self):
        lines = []
        for move, side in self.sides.items():
            what = [w for m, w, _ in self.kept if m == move]
            if what:
                lines.append(f"Turning {move[5:]}, what helped: {', then '.join(what)}. I usually tipped "
                             f"{typical(side['first']):.0f} degrees before and {typical(side['best']['turns']):.0f} now.")
            elif side["first"]:
                lines.append(f"Turning {move[5:]}, nothing I've tried so far beat your numbers.")
        if self.kept:
            lines.append("Say put my turns back if you want yours.")
        elif not any(s["first"] for s in self.sides.values()):
            lines.append("I didn't get enough turns in to learn anything.")
        return lines

    def _say(self, line):
        if line:
            try:
                self.say_line(line)
            except Exception as e:  # noqa: BLE001
                print(f"(practice: couldn't say that: {e!r})", flush=True)
