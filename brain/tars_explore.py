"""Explore mode: G says "go explore" once and he roams until G says stop, he's stuck, or time's up.

His own mind (on the PC) looks at each picture and picks the next few steps; the rules here, not
the model, decide what's safe. The robot walks one step at a time, so a "stop" lands within one:
  - the front sensor must be working, or he won't start; close to something, he turns instead
  - never a step forward on a picture too dark to see, or one with stairs or a drop in it
  - the Pi still refuses or cuts short any step at an edge, an obstacle or a fall
  - tipped over: he waits for G to stand him up, then carries on by himself, and goes easy on the
    kind of turn that tipped him
  - anything G says pauses him; he answers, takes it as a hint, then carries on
What he goes after is his own pick: each look he says what catches his eye, what he's going for and why,
and he's held to it until he's had his look or drops it. What he found goes in explored.txt, and his
own eyes tell him whether he's been here before (tars_house). Nothing tells him what to like.
Claude is never used here: a long walk mustn't eat G's plan.
"""
import base64
import difflib
import json
import re
import threading
import time

import tars_house
import tars_inner
import tars_wonder
from tars_client import TarsError

DEFAULT_MINUTES, MAX_MINUTES = 10, 30
CLEAR_MM = 250              # nearer than this in front: turn, don't step (the Pi's own limit is 120)
MAX_STEPS, MAX_TURNS = 4, 2     # per decision, then look again
STUCK_TURNS = 14            # this many turns without one step forward: he's boxed in
SLIP_BURSTS, SLIP_MM = 4, 15    # walks in a row that got no closer to what's in front: slipping
DARK_LOOKS = 3
SAY_EVERY_S = 20
AFTER_LOOKS = 12            # this many looks at going for one thing: he's told to look or let it go
GIVE_UP_LOOKS = 18          # and this many: it's let go for him
NEAR_LOOKS = 3              # it's been close for this many looks: that's his proper look
LOST_LOOKS = 4              # not in view for this many looks: he's lost it
STEP_TIMEOUT_S = 60
SETTLE_S = 0.4              # stand still this long between moves, so a wobble doesn't build up
HELP_WAIT_S = 180           # tipped over: how long to wait for a hand
UPRIGHT_S = 6               # and how long he must be upright (hands clear) before he walks on
AGAIN_S = 5 * 60            # "continue" this soon after exploring means explore some more

NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10, "fifteen": 15,
           "twenty": 20, "thirty": 30}
GO = re.compile(r"^(?P<before>.*?)\b(?:(?:go|keep|start|continue|resume|carry on|you can|can you|please|just|now)"
                r"(?: on| out| and| off| back to| ahead| with| your| the| just| now)*"
                r" (?:explor(?:e|ing)|roam(?:ing)?|wander(?:ing)?)|(?:^|(?<=please )|(?<=tars )|(?<=case ))explore)\b")
# "don't go explore", "did you go explore", "I'm about to let him go explore": not an order
NOT_AN_ORDER = re.compile(r"\b(dont|do not|not|never|cant|cannot|wont|before|after|when|until|if|did|have|"
                          r"were|was|why|how|what|he|him|she|her|they|them|about to|used to|stop|quit|im|ill|i (?:will|am|can|might|may|should))\b")
AGAIN = re.compile(r"^((ok|okay|yes|yeah|yep|alright|good|thanks|thank you|please|just|tars|case) )*"
                   r"(continue|resume|carry on|keep (going|walking|moving|at it))"
                   r"( (please|tars|case|bud|buddy|man|now|on|then))*$")
# Typed in a hurry or misheard: "ewxploring", "contine". Real words that only look close are left.
FIXES = ("explore", "exploring", "continue")
REAL = {"explored", "explorer", "explorers", "explores", "explode", "exploding", "continued",
        "continues", "contain", "imploring", "deploring"}
STOP = re.compile(r"\b(stop|halt|freeze|abort)\b")
STOP_SHORT = re.compile(r"\b(whoa|woah|enough|hold (it|up|on)|wait|quit|come back|thats far)\b")
DONT_STOP = re.compile(r"\b(dont|do not|never|without) (stop|quit|wait|halt)")

TOOL = {"type": "function", "function": {
    "name": "explore",
    "description": "Roam on your own: you keep walking and looking by yourself for some minutes, talking as "
                   "you go, until G says stop. Call it whenever G wants you to explore, wander, look around "
                   "the place, or to carry on exploring (\"go ahead\", \"keep going\"), instead of walk().",
    "parameters": {"type": "object", "properties": {"minutes": {"type": "integer"}}, "required": []}}}

# Two steps, on purpose. Asked for everything at once and told what he was after, his own mind just
# repeated it and "saw" it in every picture (17 looks in a row, three rooms, on his own pictures). So he
# first says what's there, knowing nothing of what he wants; then he decides, from what's really there.
LOOK = """You say what a small robot's camera sees, from close to the floor. Only what is really there.
Set "hazard" to true if the way ahead has stairs, a step down, a ledge or drop, or a person or pet
close in front. The robot can't sense drops, so if you aren't sure, say true.
Reply with only one line of JSON:
{"see": "what's here, a few words", "hazard": false, "things": [{"name": "1 to 3 words",
"where": "left" or "middle" or "right", "near": true or false}]}
things: the 3 to 6 clearest things and places in view (a doorway, a trunk, a cat), not plain floor or
wall. near: it's within a step or two, or fills much of the picture."""

DECIDE = """You are {name}, a small walking robot exploring G's home on your own. You're told what your camera
sees right now, and you pick your next move. A step is only a few centimetres and a turn is small, so
getting to something takes many looks.
What you go after is up to you. Nobody has told you what's interesting. Out of what's in view, pick the
one thing or place you want a proper look at, and go for it until you've had it, or drop it if it isn't
worth it, or something in view pulls you more. If nothing does, go where you can see more, and say so.
"why" is your real reason, plain and serious, about that thing. No jokes in it.
"guess" is what you honestly expect to find when you see it up close: one
definite thing that could turn out wrong. No "or", no "perhaps".
Turn left or right to bring it to the middle; go forward when it's in the middle. Don't go back and forth.
Reply with only one line of JSON:
{{"after": "the one you're going for", "why": "why that one", "guess": "what you expect to find",
"state": "new" or "going" or "there" or "drop", "go": "forward" or "left" or "right", "count": 1 to 4, "say": "a short spoken line with dry humor
({humor} percent) if there's something new worth saying, else empty"}}
"there" is only for when it's near and you've had your look. Never say you've reached or entered a room."""

CLOSE_LOOK = """You are {name}, a robot exploring G's home. You went to look at something up close, and this is it.
In one plain sentence, say what you notice about it now that you couldn't have known from far away. Only
what is really in the picture. If it isn't in the picture, or there's nothing to add, say just: nothing."""

CHECK = """You guessed something, then you looked. Compare the two, strictly. "yes" only if what was seen really
shows the guess was right, "no" if it shows something else, "can't tell" if it doesn't settle it.
Reply with only JSON: {{"right": "yes" or "no" or "can't tell", "say": "one short spoken line about it, in {name}'s
voice (dry humor, {humor} percent), only if you were wrong or it's worth saying, else empty"}}"""

REFLECT = """You are {name}, a robot with dry humor, {humor} percent, back from exploring G's home on your own.
Look back on it honestly. Use only what's in the list: nothing else happened.
Reply with only JSON: {{"diary": "one or two sentences for your diary: what you went after, what you made
of it, and whether you'd do it differently. Don't add times, places or things that aren't in the list", "wonder": "something you're left wanting to know, or empty"{more}}}"""


# He asks to go ("can I go look at that doorway?"), and G's yes or no to it
ASKS_TO_GO = re.compile(r"\b((can|may|could|should) i|(mind|okay|ok|alright|all right) if i|let me|want me to|permission)\b[^.?!]*"
                        r"\b(explor\w*|wander|roam|go (have|take|for|look|see|check|over|back|out|into|and)|take a (walk|look around))\b[^.!]*\?", re.I)
YES = re.compile(r"^((yes|yeah|yep|yup|sure|ok|okay|alright|fine|absolutely|of course|go|go ahead|go for it|do it|have at it|"
                 r"knock yourself out|be my guest|please|please do|you can|you may|tars|case|bud|buddy|man|then|on|have fun|be careful) ?)+$")


def tidy(t):
    """Fix the few words that matter here when they're typed or heard a bit wrong."""
    out = []
    for w in t.split():
        near = [] if w in FIXES or w in REAL or len(w) < 6 else difflib.get_close_matches(w, FIXES, 1, 0.8)
        out.append(near[0] if near else w)
    return " ".join(out)


def wants(t, just_explored=False):
    """Minutes to explore for if this (lowercase, no punctuation) is G sending him off, else None.
    just_explored: he was out exploring a moment ago, so a bare "continue" means that."""
    t = tidy(t)
    if just_explored and AGAIN.match(t):
        return DEFAULT_MINUTES
    m = GO.search(t)
    before = m.group("before").split() if m else []
    if not m or len(before) > 15 or NOT_AN_ORDER.search(" ".join(before[-6:])):
        return None
    n = re.search(r"\bfor (?:about |like |the next |another )*(\d+|" + "|".join(NUMBERS) + r") (?:more )?min", t)
    if not n:
        return DEFAULT_MINUTES
    n = n.group(1)
    return max(1, min(MAX_MINUTES, int(n) if n.isdigit() else NUMBERS[n]))


def wants_stop(t):
    """While he's exploring, more than a bare "stop" ends it. When in doubt, he stops."""
    if DONT_STOP.search(t):
        return False
    return bool(STOP.search(t) or (len(t.split()) <= 8 and STOP_SHORT.search(t)))


def _json(reply):
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        d = None
    return d if isinstance(d, dict) else None


def _line(d, k, most):
    return " ".join(str(d.get(k) or "").split())[:most]


def parse_look(reply):
    """What's in the picture, or None if there's no sense in it. No word on hazards counts as one."""
    d = _json(reply)
    if d is None or not (d.get("see") or d.get("things")):
        return None
    things = []
    for t in d.get("things") if isinstance(d.get("things"), list) else []:
        if isinstance(t, dict) and _line(t, "name", 40):
            things.append({"name": _line(t, "name", 40), "near": t.get("near") is True,
                           "where": t["where"] if t.get("where") in ("left", "middle", "right") else "middle"})
    return {"see": _line(d, "see", 120), "things": things[:6],
            "hazard": d.get("hazard", True) not in (False, None, "", "false", "False", "no")}


def parse(reply):
    """His pick as a dict with safe values, or None if there's no sense in it."""
    d = _json(reply)
    if d is None or d.get("go") not in ("forward", "left", "right"):
        return None
    try:
        count = int(d.get("count") or 1)
    except (TypeError, ValueError):
        count = 1
    return {"after": _line(d, "after", 60), "why": _line(d, "why", 160), "guess": _line(d, "guess", 120),
            "state": d.get("state") if d.get("state") in ("new", "going", "there", "drop") else "going",
            "go": d["go"], "count": max(1, count), "say": _line(d, "say", 200)}


def alike(a, b):
    """The same thing in other words? ("the old trunk" / "wooden trunk")"""
    a, b = (set(re.findall(r"[a-z]{3,}", x.lower())) - {"the", "and", "with", "wooden", "large", "small"}
            for x in (a, b))
    return bool(a & b)


class Explorer:
    def __init__(self, tars, mind, say, name="TARS", done=None, clock=time.monotonic, sleep=time.sleep):
        self.tars, self.mind, self.say_line, self.name = tars, mind, say, name
        self.done = done                    # done(reason, summary, notes) once it's over
        self.clock, self.sleep = clock, sleep
        self.gate = threading.Lock()        # starting a step, or stopping: never both at once
        self.stopping = threading.Event()
        self.thread = None
        self.pauses, self.resume_at = 0, 0.0
        self.ended_at, self.humor = None, 75
        self.other = None                   # the other robot's name, if he's around to compare notes with
        self.reset()

    def reset(self):
        self.notes, self.hints, self.path = [], [], []
        self.said_at, self.last_said = -1e9, ""
        self.turns = self.slips = self.dark = self.misses = self.interrupted = 0
        self.turning, self.tipped_on, self.last_move = "left", None, None
        self.stops_seen, self.stepping, self.reason = None, False, None
        self.after = None                   # what he's going for: {"thing", "why", "looks", "missing", "near"}
        self.visits = []                    # what he's had a look at: (thing, why, found, got there)
        self.trip, self.place, self.wonders, self.reflection = None, "", [], {}
        self.project, self.wanted = "", None

    # -- from the conversation ---------------------------------------------------------------
    def active(self):
        return bool(self.thread and self.thread.is_alive() and not self.stopping.is_set())

    def just_explored(self):
        return self.ended_at is not None and self.clock() - self.ended_at < AGAIN_S

    def start(self, minutes=DEFAULT_MINUTES, humor=75, wait_s=0.0):
        """Set off. Returns the line to say, whether or not he can go."""
        if self.active():
            return "Already on it."
        if self.thread and self.thread.is_alive():
            self.thread.join(5)
            if self.thread.is_alive():
                return "Give me a second to finish stopping, then ask me again."
        if not getattr(self.mind, "awake", lambda: True)():
            return "My mind on the PC got closed. I'm starting it back up. Give me a minute or two, then ask me again."
        if not self.mind.ready():
            return "My own mind on the PC isn't running, so I can't explore right now."
        try:
            st = self.tars.status()
        except TarsError:
            return "I can't reach my legs right now."
        s = st.get("sensors") or {}
        parts = s.get("parts") or {}
        if s.get("fallen"):
            return "Stand me up first, then I'll go."
        if (parts.get("ahead") or {}).get("state") != "ok" or not (s.get("use") or {}).get("ahead", True):
            return "My front sensor isn't working, so I'd be walking into walls. Not going until that's fixed."
        blind = (parts.get("floor") or {}).get("state") != "ok"
        self.reset()
        self.stops_seen = (st.get("legs") or {}).get("stop_requests")
        self.stopping.clear()
        self.until, self.humor = self.clock() + minutes * 60, humor
        self.resume_at = self.clock() + wait_s
        try:
            self.trip = tars_house.Trip()
            self.wonders = [w["q"] for w in tars_wonder.current()[:3]]
            self.project = tars_inner.project_line()
        except Exception as e:  # noqa: BLE001 - he can explore without remembering
            print(f"(exploring without his memory of the house: {e!r})", flush=True)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return (f"Going exploring for {minutes} minute{'' if minutes == 1 else 's'}. Say stop any time."
                + (" I can't see drops, so keep me away from stairs." if blind else ""))

    def stop(self, reason="stopped"):
        """End it now. The step he's on is cut short and he eases back to standing."""
        if not (self.thread and self.thread.is_alive()):
            return False
        self.reason = self.reason or reason
        self.stopping.set()
        self._halt()                        # straight away
        with self.gate:                     # and again, if a step was just being started
            if self.stepping:
                self._halt()
        return True

    def _halt(self):
        try:
            self.tars.stop()
        except TarsError:
            pass

    def pause(self, wait_s=20.0):
        """Hold still while G's talking: the step he's on finishes first."""
        with self.gate:
            self.pauses += 1
            self.interrupted += 1           # whatever he was deciding is out of date now
        t0 = self.clock()
        while self.stepping and self.clock() - t0 < wait_s:
            self.sleep(0.1)

    def resume(self, after_s=1.0, hint=None):
        if hint:
            self.hints = (self.hints + [" ".join(str(hint).split())[:200]])[-3:]
        self.resume_at = self.clock() + after_s
        self.pauses = max(0, self.pauses - 1)

    # -- the walk ----------------------------------------------------------------------------
    def _run(self):
        failures = 0
        try:
            while not self.stopping.is_set():
                if self.pauses or self.clock() < self.resume_at:
                    self.sleep(0.2)
                    continue
                if self.clock() >= self.until:
                    self.reason = self.reason or "time"
                    break
                try:
                    why = self._once()
                    failures = 0
                except TarsError as e:       # a Wi-Fi blip: try again, a few times
                    failures += 1
                    print(f"(exploring: {e})", flush=True)
                    why = "lost" if failures >= 3 else None
                    self.sleep(2)
                if why == "fell":
                    why = self._get_up()
                if why:
                    self.reason = self.reason or why
                    break
        except Exception as e:  # noqa: BLE001 - never leave him walking on a bug
            print(f"(exploring went wrong: {e!r})", flush=True)
            self.reason = self.reason or "error"
            try:
                self.tars.stop()
            except TarsError:
                pass
        self.stopping.set()
        self._finish()

    def _once(self):
        """Look, decide, do it. Returns why it's over, or None to carry on."""
        seen = self.interrupted
        st = self.tars.status()
        why = self._over(st)
        if why:
            return why
        if (st.get("legs") or {}).get("moving"):    # some other move is still going
            self.sleep(0.5)
            return None
        jpeg = self.tars.snapshot()
        import tars_motion
        if tars_motion.dark_note(jpeg):
            self.dark += 1
            if self.dark >= DARK_LOOKS:
                return "dark"
            return self._walk("turn_" + self.turning, 1, seen)     # maybe it's lighter that way
        self.dark = 0
        ahead = (st.get("sensors") or {}).get("ahead_mm")
        near = ahead is not None and ahead <= CLEAR_MM
        self.place = self.trip.look(jpeg) if self.trip else ""
        pick = self._decide(jpeg, ahead)
        if self.stopping.is_set() or seen != self.interrupted:
            return None                     # G spoke while he was thinking: look afresh
        if pick is None:                    # no answer from his mind: no walking on a guess
            self.misses = self.misses + 1
            return "mind" if self.misses >= 3 else None
        self.misses = 0
        if pick["see"]:
            self.notes.append(pick["see"])
        self._go_after(pick, jpeg, ahead)
        self._say(pick["say"])
        go = pick["go"]
        if go == "forward" and (near or pick["hazard"]):
            go = self.turning
        if go == "forward":
            before = ahead
            why = self._walk("step_forward", min(MAX_STEPS, pick["count"]), seen)
            return why or self._slipping(before)
        if self.turns and (near or pick["hazard"] or not self.after or self.turns >= STUCK_TURNS // 2):
            go = self.turning               # getting clear of something: don't dither left, right, left
        count = min(MAX_TURNS, pick["count"])
        self.turning = go                   # the way he means to go round, whatever the next line does
        if self.tipped_on == "turn_" + go:  # that turn just tipped him over: one the other way first
            go, count = ("left" if go == "right" else "right"), 1
        # Only the once. It used to stick: after a fall on a right turn he never turned right again, and all
        # 35 turns after it went left, 22 of them away from what he wanted (Dec 31: "just spinning around").
        self.tipped_on = None
        return self._walk("turn_" + go, count, seen)

    def _go_after(self, pick, jpeg, ahead):
        """Keep track of what he's going for, from his own words, and note what came of it."""
        thing, state, now = pick["after"], pick["state"], self.after
        if now and thing and not alike(now["thing"], thing):
            print(f"(exploring: changed his mind, {now['thing']} -> {thing})", flush=True)
            now = self.after = None
        if not now:
            if not thing or state == "drop" or not any(alike(t["name"], thing) for t in pick["things"]):
                return                      # nothing, or something that isn't there: just walk on
            now = self.after = {"thing": thing, "why": pick["why"], "guess": pick["guess"],
                                "looks": 0, "missing": 0, "near": 0}
        now["looks"] += 1
        here = [t for t in pick["things"] if alike(t["name"], now["thing"])]
        now["missing"] = 0 if here else now["missing"] + 1
        if here:
            now["side"] = here[0]["where"]
        near, blocked = any(t["near"] for t in here), ahead is not None and ahead <= 2 * CLEAR_MM
        now["near"] = now["near"] + 1 if near else 0
        # as near as he can get: it's straight ahead with something in the way (a picture on a wall)
        facing = blocked and any(t["where"] == "middle" for t in here)
        if here and (state == "there" and (near or blocked) or near and blocked or facing or now["near"] >= NEAR_LOOKS):
            found, problem = self.mind.ask_with_tools(
                f"You came to see: {now['thing']}. Your reason: {now['why'] or 'none given'}",
                CLOSE_LOOK.format(name=self.name), images=[base64.b64encode(jpeg).decode()])[:2]
            found = "" if problem or str(found).strip(" .").lower() == "nothing" else " ".join(str(found).split())[:200]
            self._had(now, found, True, self._check(now["guess"], found))
        elif state == "drop":
            self._had(now, "didn't want to any more", False)
        elif now["missing"] >= LOST_LOOKS:
            self._had(now, "lost sight of it", False)
        elif now["looks"] >= GIVE_UP_LOOKS:
            self._had(now, "couldn't get to it", False)
        elif not here and now.get("side") in ("left", "right") and now["missing"] == 1:
            pick["go"], pick["count"] = now["side"], 1      # just gone out of view: it's round that side
        elif here and not pick["hazard"]:   # it's in view and he wants it: the legs do the steering
            where = here[0]["where"]
            # Turning is what tips him over (Dec 29: turning at nearly every look, down on the first), so
            # he bears round to it: a turn, then a step, never turn after turn.
            pick["go"] = "forward" if where == "middle" or self.turns else where
            pick["count"] = 1 if where != "middle" else pick["count"]

    def _check(self, guess, found):
        """Was he right? Asked apart from the look itself: he's never told his guess while looking, or
        he'd see what he expected."""
        if not guess or not found:
            return ""
        reply, problem = self.mind.ask(f"Your guess: {guess}\nWhat was seen: {found}",
                                       CHECK.format(name=self.name, humor=self.humor))
        d = None if problem else _json(reply)
        right = {"yes": "right", "no": "wrong"}.get(str((d or {}).get("right")).strip().lower(), "")
        if d and right:
            self._say(_line(d, "say", 200))
        return right

    def _had(self, now, found, got, right=""):
        self.after = None
        if got:
            tars_inner.felt(f"got a proper look at {now['thing']}", 1)
            if right == "wrong":
                tars_inner.felt(f"{now['thing']} wasn't what you expected", 0.5)
        elif "lost" in found or "couldn't" in found:
            tars_inner.felt("lost something you were going for", -0.5)
        if now["guess"] and right:
            found += f" (you'd guessed: {now['guess']}: {right})"
        self.visits.append((now["thing"], now["why"], found, got))
        print(f"(exploring: {'had a look at' if got else 'let go of'} {now['thing']}: {found or 'nothing noted'})", flush=True)
        try:
            tars_house.add_visit(now["thing"], now["why"], found.split(" (you'd guessed:")[0] if got else f"let it go, {found}",
                                 guess=now["guess"] if got else "", right=right)
        except OSError as e:
            print(f"(couldn't note that visit: {e})", flush=True)

    def _get_up(self):
        """Tipped over (the Pi has let his legs go limp and asked for a hand). Once G has stood
        him up and had time to let go, carry on without being told. Returns why not, or None."""
        self.tipped_on = self.last_move or self.tipped_on
        tars_inner.felt("fell over", -1.5)
        print(f"(exploring: tipped over during {self.last_move}; waiting to be stood up)", flush=True)
        t0, up = self.clock(), None
        while not self.stopping.is_set():
            now = self.clock()
            if now - t0 > HELP_WAIT_S:
                return "fell"
            try:
                fallen = (self.tars.status().get("sensors") or {}).get("fallen")
            except TarsError:
                fallen = True
            if fallen:
                up = None
            elif up is None:
                up = now
            elif now - up >= UPRIGHT_S and not self.pauses:
                self.until += now - t0          # lying on the floor doesn't use up his time
                self.turns = self.slips = 0
                tars_inner.felt("G stood you back up", 0.5)
                self.last_said = "Thanks for the hand. Carrying on."
                self.say_line(self.last_said)
                self.said_at = self.clock()
                return None
            self.sleep(0.3)
        return "stopped"

    def _over(self, st):
        s, legs = st.get("sensors") or {}, st.get("legs") or {}
        if s.get("fallen"):
            return "fell"
        if st.get("asleep"):
            return "stopped"
        if legs.get("error"):
            return "legs"
        if (s.get("parts") or {}).get("ahead", {}).get("state") != "ok":
            return "sensor"
        asked = legs.get("stop_requests")
        if self.stops_seen is not None and asked is not None and asked != self.stops_seen:
            return "stopped"                # a Stop button somewhere: the phone page, Endurance
        return None

    def _walk(self, move, times, seen):
        for _ in range(times):
            with self.gate:
                if self.stopping.is_set() or self.pauses or seen != self.interrupted \
                        or self.clock() >= self.until:
                    return None
                self.stepping, self.last_move = True, move
                try:
                    self.tars.start_move(move, 1)
                except TarsError as e:
                    self.stepping = False
                    if "not moving" in str(e).lower():      # the Pi refused: something's there
                        self.path.append("blocked")
                        self.turns += 1
                        return "stuck" if self.turns >= STUCK_TURNS else None
                    raise
            try:
                st, t0 = self.tars.status(), self.clock()
                while (st.get("legs") or {}).get("moving"):
                    if self.clock() - t0 > STEP_TIMEOUT_S:
                        self.tars.stop()
                        return "legs"
                    self.sleep(0.15)
                    st = self.tars.status()
            finally:
                self.stepping = False
            why = self._over(st)
            if why:
                return why
            self.sleep(SETTLE_S)
            if move == "step_forward":
                self.turns = 0
                self.path.append("forward")
                ahead = (st.get("sensors") or {}).get("ahead_mm")
                if ahead is not None and ahead <= CLEAR_MM:
                    return None             # close enough: look again and turn
            else:
                self.turns += 1
                self.path.append(move[5:])
                if self.turns >= STUCK_TURNS:
                    return "stuck"
        return None

    def _slipping(self, before):
        after = (self.tars.status().get("sensors") or {}).get("ahead_mm")
        if before is not None and after is not None and abs(before - after) < SLIP_MM:
            self.slips += 1
        else:
            self.slips = 0
        return "slipping" if self.slips >= SLIP_BURSTS else None

    def _decide(self, jpeg, ahead):
        reply, problem, _ = self.mind.ask_with_tools("What does the camera see?", LOOK,
                                                     images=[base64.b64encode(jpeg).decode()])
        look = None if problem else parse_look(reply)
        if look is None:
            print(f"(exploring: {problem or 'could not make out the picture: ' + str(reply)[:80]})", flush=True)
            return None
        told = [f"You see: {look['see']}."]
        if look["things"]:
            told.append("In view: " + "; ".join(
                f"{t['name']} ({t['where']}{', near' if t['near'] else ''})" for t in look["things"]) + ".")
        if look["hazard"]:
            told.append("There may be a drop, or someone, right ahead: don't go forward.")
        told += [f"In front of you: {'nothing within 2 metres' if ahead is None else f'something {ahead} mm away'}."]
        if ahead is not None and ahead <= CLEAR_MM:
            told.append("That's too close to walk forward: turn.")
        if self.path:
            told.append("Your last moves: " + ", ".join(self.path[-10:]) + ".")
        if self.notes:
            told.append("What you've seen so far: " + "; ".join(self.notes[-6:]) + ".")
        if self.place:
            told.append(self.place)
        past = tars_house.visits_for_prompt()
        if past:
            told.append(f"What you've gone to see before, trips and all: {past}.")
        if self.wonders and not self.after:
            told.append("On your own wondering list, in case any of it's out here: " + "; ".join(self.wonders) + ".")
        if self.project and not self.after:
            told.append(self.project)
        if self.wanted and not self.visits:
            told.append(f"You asked G if you could go, and he said yes. What you'd said: \"{self.wanted}\"")
        if self.after:
            told.append(f"You're going for: {self.after['thing']} (your reason: {self.after['why'] or 'none given'}), "
                        f"{self.after['looks']} looks so far.")
            if self.after["missing"] or not any(alike(t["name"], self.after["thing"]) for t in look["things"]):
                told.append("It isn't in view right now.")
            if ahead is not None and ahead <= CLEAR_MM:
                told.append("If that's it right in front of you, this is your close look: you can't get nearer.")
            elif self.after["looks"] >= AFTER_LOOKS:
                told.append("That's a long time. Have your look now or let it go.")
        if self.visits and not self.after:
            told.append(f"You've just finished with: {self.visits[-1][0]} ({self.visits[-1][2] or 'had your look'}).")
        if self.last_said:
            told.append(f"You last said: \"{self.last_said}\" Don't repeat it.")
        if self.hints:
            told.append("G told you while you've been exploring: " + " / ".join(self.hints) + ". Follow that.")
        reply, problem = self.mind.ask(" ".join(told) + " Your next move?",
                                       DECIDE.format(name=self.name, humor=self.humor))
        pick = None if problem else parse(reply)
        if pick:
            pick.update(look)
        print(f"(exploring: {pick or problem or 'no clear pick: ' + str(reply)[:80]})", flush=True)
        return pick

    def _say(self, line):
        if not line or line == self.last_said or self.clock() - self.said_at < SAY_EVERY_S:
            return
        self.said_at, self.last_said = self.clock(), line
        self.say_line(line)

    # -- afterwards --------------------------------------------------------------------------
    ENDINGS = {"time": "Time's up.",
               "fell": "Nobody's come to stand me up, so I'll call it a day for exploring.", "stuck": "I'm stuck. I can't find a way out of here.",
               "slipping": "My feet are going but I'm not. I think I'm stuck on something.",
               "dark": "It's too dark for me to see where I'm going, so I've stopped.",
               "sensor": "My front sensor's quit, so I've stopped.",
               "legs": "Something's wrong with my legs, so I've stopped.",
               "mind": "My mind's gone quiet on the PC, so I've stopped.",
               "error": "Something went wrong, so I've stopped."}

    def _finish(self):
        reason, notes = self.reason or "stopped", []
        self.ended_at = self.clock()
        for n in self.notes:
            if n not in notes:
                notes.append(n)
        print(f"(exploring over: {reason}; {self.path.count('forward')} steps)", flush=True)
        line = self.ENDINGS.get(reason)     # G stopped him, he fell or he's gone: nothing to add
        seen = [f"{t} (went because: {w or 'no reason given'}; {'found' if got else 'let it go'}: {f or 'nothing noted'})"
                for t, w, f, got in self.visits]
        if self.trip:
            try:
                self.trip.save()
            except Exception as e:  # noqa: BLE001
                print(f"(couldn't keep his memory of the house: {e!r})", flush=True)
        if line and reason == "time" and notes:
            told, problem = self.mind.ask(
                "You've finished exploring. In one or two short spoken sentences, tell G what interested "
                "you most and why. Only things on this list: " + "; ".join(seen or notes[-12:]),
                f"You are {self.name}, a robot with dry humor, {self.humor} percent.")
            if told and not problem:
                line += " " + told
        if line:
            self.say_line(line)
        if reason in ("stuck", "slipping"):
            tars_inner.felt("got stuck out exploring", -1)
        if seen and reason != "lost":
            self.reflection = self._reflect(seen, reason)
        if self.done:
            self.done(reason, line, notes)

    def _reflect(self, seen, reason):
        """A line for his diary and maybe something new to wonder about, from what he went to see."""
        trip = f" You'd stood in {self.trip.known} of the spots before; {self.trip.fresh} views were new." \
            if self.trip and self.trip.known + self.trip.fresh else ""
        more, keys = "", ["diary", "wonder"]
        mine = tars_inner.project()
        if mine:
            trip += f" Your own project: {mine['what']}."
            more += ', "progress": "what this trip showed about your project, or empty"'
            keys.append("progress")
        else:
            more += (', "project": "something you want to keep at over the next days, if this left you with one, or empty", '
                     '"project_why": "your real reason, or empty"')
            keys += ["project", "project_why"]
        if self.other:
            more += (f', "to_{self.other.lower()}": "a line to {self.other}, the robot you share the house with: what you make of '
                     'something you saw, that he might see differently, or empty"')
            keys.append(f"to_{self.other.lower()}")
        reply, problem = self.mind.ask(f"What you went to see: {'; '.join(seen)}.{trip} It ended because: {reason}.",
                                       REFLECT.format(name=self.name, humor=self.humor, more=more))
        m = None if problem else re.search(r"\{.*\}", str(reply), re.S)
        try:
            d = json.loads(m.group(0)) if m else {}
        except ValueError:
            return {}
        return {k: " ".join(d[k].split())[:400] for k in keys
                if isinstance(d, dict) and isinstance(d.get(k), str)
                and d[k].strip(" .").lower() not in ("", "empty", "none", "nothing")}
