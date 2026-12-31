"""TARS practices walking to find a fast walk and a slow one. G's idea (Dec 31), after practicing his turns.

G's own step is never changed. He works out other speeds for the same step, kept on the PC (walks.json) and
sent along when G says "walk fast" or "walk slowly"; everything else he does uses G's step.

How it goes ("practice walking", "practice walking faster" or "slower", with G there to catch him): a few of
G's steps first, then a little quicker, and a little slower, one notch at a time (NOTCHES). At each notch he
picks how: every part of the step at the new pace, or some of it left at G's speed (WAYS), because a part of a
move can need its speed to keep him up. A notch is good if he never falls in STEPS steps, rocks about as little
after landing as on G's step, and gets about as far. The last good notch has to do it again on new steps before
it's kept.

He walks up to a wall, turns round with two left turns, and comes back: no steps backward needed. Nearing the
wall, his front sensor says how far each step takes him. He can't see drops, so he never goes more than LANE
steps one way.
"""
import json
import os
import re
import statistics

import tars_inner
import tars_memory
import tars_practice as tp
from tars_client import TarsError

STEP = "step_forward_lift"
STEPS = 6                       # steps a notch gets; and G's own first
LANE, TURN_AT_MM = 6, 400       # steps one way before turning round, or this near something in front
SEES_MM = 1200                  # the front sensor's distance is good within this
ROCKS_MORE, ROCKS_SHARE = 2.0, 0.3      # degrees (or share) more rocking than G's step that still counts as steady
AS_FAR = 0.8
MOST_STEPS = 16                 # a notch gets up to this many, while it's waiting for steps he could measure
KNOWN = 3                       # steps measured with the front sensor before their distance means anything
NOTCHES = {"fast": (0.87, 0.75, 0.64), "slow": (1.25, 1.6, 2.0)}    # how long each part takes, against G's
MOST = 0.55                     # and no part's speed goes further than this from G's (the Pi allows 0.6)
PARTS = 9
# name: (what it is, which parts stay at G's speed)
WAYS = {"all": ("the whole step", ()), "swing": ("everything but the swing and catch", (2, 3)),
        "push": ("everything but the steady push", (4,)), "lift": ("everything but the lifting", (1, 6))}

PICK = """You are {name}, a two-legged robot working out a {way} walk. A step goes: 1 body up, 2 start the swing forward, 3 finish the
swing and catch yourself, 4 steady push, 5 body down flat, 6 legs lifted high, 7 legs swing forward, 8 legs down.
You need to go {way}er without falling, rocking more or stepping shorter. What you know comes only from the measurements
you're given. Pick ONE from the numbered list and give your reason from the measurements. Reply with only JSON:
{{"pick": number, "why": "your reason, one short sentence", "say": "one short spoken line telling G what you'll try, dry humor {humor} percent"}}"""

_N = r"(?P<n>\d+|a|one|two|three|four|five|six)"
_FAST = r"(?:fast(?:er)?|quick(?:er|ly)?)"
_SLOW = r"(?:slow(?:er|ly)?|careful(?:ly)?)"
ORDER = re.compile(tp.ORDER.pattern.split("(?:on |at |up on )?")[0] +
                   r"(?:on |at |up on )?(?:your |ur |the |how you |some |better )*(?:walk(?:ing)?|steps?|stepping)\b(?P<rest>.*)$")
WALK = re.compile(rf"^(?:(?:tars|case|please|now|ok|can you|could you) )*(?:walk|step|go forward) (?:forward )?(?:a (?:little |bit )?)?"
                  rf"(?:(?P<fast>{_FAST})|(?P<slow>{_SLOW}))(?: (?:for )?{_N} steps?)?(?: forward| please| now)*$")
STEPS_AT = re.compile(rf"^(?:(?:tars|case|please|now|ok|can you|could you) )*(?:walk|take|do) (?:forward )?{_N} "
                      rf"(?:(?:(?P<fast>{_FAST})|(?P<slow>{_SLOW})) steps?|steps? (?:forward )?(?:(?P<fast2>{_FAST})|(?P<slow2>{_SLOW})))(?: please| now)*$")


def wants(t):
    """(minutes, which walks) if this (lowercase, no punctuation) is G telling him to practice walking, else None."""
    t = " ".join({"wlaking": "walking", "walkin": "walking", "wakling": "walking"}.get(w, w) for w in tp.tidy(t).split())
    m = ORDER.match(t)
    if not m or tp.NOT_NOW.search(t) or re.search(r"\bback", m["rest"]):       # his backward step: not yet
        return None
    n = re.search(r"\bfor (?:about |like |another )*(\d+|" + "|".join(tp.NUMBERS) + r") (?:more )?min", m["rest"])
    minutes = tp.DEFAULT_MINUTES if not n else max(1, min(tp.MAX_MINUTES, int(n[1]) if n[1].isdigit() else tp.NUMBERS[n[1]]))
    fast, slow = re.search(rf"\b{_FAST}\b", t), re.search(rf"\b{_SLOW}\b", t)
    return minutes, tuple(w for w, on in (("fast", fast), ("slow", slow)) if on) or ("fast", "slow")


def wants_walk(t):
    """("fast" or "slow", steps) if G wants him to walk that way now, else None."""
    m = WALK.match(t) or STEPS_AT.match(t)
    if not m:
        return None
    g = m.groupdict()
    n = g.get("n") or "3"
    return "fast" if g.get("fast") or g.get("fast2") else "slow", max(1, min(5, int(n) if n.isdigit() else tp.NUMBERS[n]))


# ---- the two walks (walks.json) ------------------------------------------------------------------------

def _file():
    return os.path.join(os.environ.get("TARS_PRACTICE_FOLDER") or tars_memory.FOLDER, "walks.json")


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


def his_step(cal):
    return [round(float(x), 3) for x in cal["timing"][STEP]["now"]]


def walk(tars, way, steps):
    """Take a few steps at his fast or slow walk. Returns what to say."""
    got = load().get(way) or {}
    if not got.get("speeds"):
        return f"I haven't worked out a {way} walk yet. Say practice walking and I'll find one."
    try:
        if his_step(tars.calibration()) != got["from"]:
            return f"You've changed my step since I worked out my {way} walk. I'd have to practice it again."
        tars.start_move("step_forward", steps, trial={"speeds": got["speeds"]})
    except TarsError as e:
        return f"I can't. {e}"
    return "Picking up the pace." if way == "fast" else "Taking it slow."


def at_pace(speeds, times, keep=()):
    """The step's speeds with each part taking `times` as long (legs._keyframe's own arithmetic), except the
    parts in keep. Part 0 is him standing there."""
    out = []
    for i, s in enumerate(speeds):
        if i and i not in keep:
            t = (0.026 * (1 - s) + 0.004 if s <= 1 else 0.004 / s) * times
            new = 1 - (t - 0.004) / 0.026 if t >= 0.004 else 0.004 / t
            s = max(s - MOST, min(s + MOST, max(0.05, min(2.0, new))))
        out.append(round(s, 3))
    return out


def good(base, new):
    """(as steady and as far as G's own step?, why). Lists of steps."""
    if tp.falls(new):
        return False, "fell"
    was, now = tp.typical(base), tp.typical(new)
    if now > was + max(ROCKS_MORE, ROCKS_SHARE * was):
        return False, f"rocked {now:.0f} degrees after landing, against {was:.0f}"
    a, b = ([s["went"] for s in x if s["went"] is not None] for x in (base, new))
    if len(a) >= KNOWN and len(b) >= KNOWN and statistics.median(b) < AS_FAR * statistics.median(a):
        return False, "stepped shorter"
    return True, "steady"


class Walking(tp.Practice):
    MOVES = "steps"
    OPENING = ("Practicing walking for {}, starting with your step. Point me at a wall with clear floor behind me. "
               "I can't see drops, so no stairs. Stay close, and say stop any time.")
    ways = ("fast", "slow")

    def _set_up(self, sensors):
        if not self.cal.get("can_try_steps"):
            return "My body needs its update before I can practice walking."
        if ((sensors.get("parts") or {}).get("ahead") or {}).get("state") != "ok" or not (sensors.get("use") or {}).get("ahead", True):
            return "My front sensor isn't working, so I'd be walking into walls. Not until that's fixed."
        self.speeds = his_step(self.cal)
        if len(self.speeds) != PARTS:
            return "My step isn't the one I know how to practice."
        d = load()
        if d.get("from") != self.speeds:            # G changed the step: start over
            d = {"from": self.speeds}
        self.notes, self.base, self.lane, self.count, self.turn = d, [], 0, 0, 0
        self.now = {}                               # way: what he's trying at the moment
        self.finished = {w for w in self.ways if (d.get(w) or {}).get("done")} if len(self.ways) > 1 else set()
        if self.finished == set(self.ways):         # both worked out: go over them again from the top
            self.finished = set()
        for w in self.ways:
            if w not in self.finished and (d.get(w) or {}).get("done"):
                d[w] = {k: v for k, v in d[w].items() if k not in ("done", "passed", "failed")}
        return None

    def _put_away(self):
        save(self.notes)

    def _jobs(self):
        left = [w for w in self.ways if w not in self.finished]
        return [lambda: self._one_step(left)] if left else []

    def _one_step(self, left):
        """One step: G's, or one of what he's trying. The fast and the slow take turns, notch by notch."""
        ahead = (self.tars.status().get("sensors") or {}).get("ahead_mm")
        if self.lane >= LANE or ahead is not None and ahead <= TURN_AT_MM:
            return self._turn_round()
        way = trying = None
        if len(self.base) >= STEPS:
            way = left[self.turn % len(left)]
            trying = self.now.get(way) or self._next(way)
            self.count += 1
            if trying is None or self.count % 4 == 0:       # every fourth is G's own, to compare
                trying = None
        step = self._step({"speeds": trying["speeds"] if trying else self.speeds}, ahead)
        if step is None:
            return None
        if trying:
            trying["steps"].append(step)
            return self._judge_pace(way, trying)
        self.base = (self.base + [step])[-20:]
        if len(self.base) == STEPS:
            print(f"(practice: his usual step: {self._tell_steps(self.base)})", flush=True)

    def _step(self, trial, before):
        st, fell = self._move("step_forward", trial, lambda legs: (legs.get("felt") or {}).get("peak"))
        if st is None:
            return None
        self.turns += 1
        self.lane += 1
        f = (st.get("legs") or {}).get("felt") or {}
        after = (st.get("sensors") or {}).get("ahead_mm")
        went = before - after if before is not None and after is not None and max(before, after) <= SEES_MM else None
        self._rest(fell)
        if fell:
            self.lane = LANE                # stood back up facing who knows where: turn round before going on
            return {"fell": True, "peak": tp.FELL, "went": None, "took": None}
        if f.get("after") is None:
            return None
        return {"fell": False, "peak": f["after"], "went": went, "took": f.get("took")}

    def _turn_round(self):
        for _ in range(2):
            if not self._wait():
                return
            st, fell = self._move("turn_left", None, lambda legs: (legs.get("balance") or {}).get("peak"))
            if st is None:
                return
            self._rest(fell)
        self.lane = 0

    def _next(self, way):
        """The next notch, done the way he picks. None once this walk is worked out."""
        d = self.notes.setdefault(way, {})
        passed, failed = d.setdefault("passed", []), d.setdefault("failed", [])
        notch = len(passed)
        used = [f[1] for f in failed if f[0] == notch]
        out, seen = [], [at_pace(self.speeds, NOTCHES[way][notch], WAYS[f][1]) for f in used] if notch < len(NOTCHES[way]) else []
        if notch < len(NOTCHES[way]) and len(used) < 2:     # two ways of doing it failed: that's his limit
            for k, (what, keep) in WAYS.items():
                sp = at_pace(self.speeds, NOTCHES[way][notch], keep)
                if sp not in seen and sp != self.speeds:
                    out.append((k, what, sp))
                    seen.append(sp)
        if not out:
            if not passed:
                return self._done_with(way)
            k = passed[-1]                  # his best so far has to do it again, on new steps
            self.now[way] = {"way": k, "notch": notch - 1, "speeds": at_pace(self.speeds, NOTCHES[way][notch - 1], WAYS[k][1]),
                             "steps": [], "proving": True, "what": WAYS[k][0]}
            return self.now[way]
        pace = f"{abs(round((1 - NOTCHES[way][notch]) * 100))} percent {'less' if way == 'fast' else 'more'} time"
        facts = [f"Your usual step: {self._tell_steps(self.base)}."] + \
                [f"Already tried, {t['what']}: {t['result']}." for t in d.get("tries", [])[-8:]] + \
                [f"Next, each part takes {pace} than usual. You can change:"] + [f"{i}. {o[1]}" for i, o in enumerate(out, 1)]
        got, why, say = self._ask(facts, PICK.format(name=self.name, way=way, humor=self.humor), len(out))
        k, what, sp = out[got - 1] if got else out[0]
        self.now[way] = {"way": k, "notch": notch, "speeds": sp, "steps": [], "proving": False, "what": what}
        print(f"(practice: {way} walk, notch {notch + 1}, {what}. Why: {why or 'the simplest first'})", flush=True)
        self._say(say or f"{'Quicker' if way == 'fast' else 'Slower'} now: {what}.")
        return self.now[way]

    def _judge_pace(self, way, trying):
        fine, why = good(self.base, trying["steps"])
        n, seen = len(trying["steps"]), sum(s["went"] is not None for s in trying["steps"])
        if why != "fell" and (n < STEPS or fine and seen < KNOWN and n < MOST_STEPS):
            return                          # not enough yet, or steady but no telling if it gets him anywhere
        d, notch = self.notes[way], trying["notch"]
        told = self._tell_steps(trying["steps"])
        print(f"(practice: {way} walk, notch {notch + 1}, {trying['what']}: {told}: {'good' if fine else 'no'}, {why}"
              f"{' (again)' if trying['proving'] else ''})", flush=True)
        d["tries"] = (d.get("tries") or [])[-30:] + [{"what": f"{trying['what']}, notch {notch + 1}", "result": f"{why}; {told}", "good": fine}]
        self.now.pop(way)
        self.turn += 1
        if trying["proving"]:
            if fine:
                d.update(speeds=trying["speeds"], **{"from": self.speeds})
                self.kept.append((way, trying["steps"]))
                tars_inner.felt(f"worked out a {way} walk", 1.5)
                self._say(f"That's my {way} walk. Say walk {'fast' if way == 'fast' else 'slowly'} and I'll use it.")
                self._done_with(way)
            else:                           # it was luck: back to the notch before
                d["passed"].pop()
                d["failed"] += [[notch, k] for k in WAYS if [notch, k] not in d["failed"]]
        elif fine:
            d["passed"].append(trying["way"])
        else:
            d["failed"].append([notch, trying["way"]])
        save(self.notes)

    def _done_with(self, way):
        self.finished.add(way)
        self.notes[way]["done"] = True
        return None

    @staticmethod
    def _tell_steps(steps):
        up = [s for s in steps if not s["fell"]]
        took, went = [s["took"] for s in up if s["took"]], [s["went"] for s in up if s["went"] is not None]
        return (f"{len(steps)} steps, {tp.falls(steps)} falls" + (f", usually rocked {tp.typical(up):.1f} degrees after landing" if up else "")
                + (f", {statistics.median(took):.1f} seconds each" if took else "")
                + (f", {statistics.median(went):.0f} mm each" if len(went) >= KNOWN else ""))

    def _sum_up(self):
        lines = []
        usual = [s["took"] for s in self.base if s["took"]]
        for way, steps in self.kept:
            took = statistics.median(s["took"] for s in steps if s["took"])
            lines.append(f"I've got a {way} walk: {took:.1f} seconds a step, against {statistics.median(usual):.1f} for yours." if usual
                         else f"I've got a {way} walk.")
            if sum(s["went"] is not None for s in steps) < KNOWN:
                lines.append("I couldn't measure how far it takes me, so watch that it does.")
        for way in self.ways:
            if way in [w for w, _ in self.kept]:
                continue
            if way in self.finished:
                lines.append(f"I couldn't find a {way} walk I can stay up on." if not (self.notes.get(way) or {}).get("speeds")
                             else f"My {way} walk hasn't changed.")
            elif len(self.base) >= STEPS:
                lines.append(f"I'm not done with the {way} one. I'll pick up there next time.")
        if len(self.base) < STEPS:
            lines.append("I didn't get enough steps in to learn anything.")
        return lines + ["Your own step is just as you left it."]
