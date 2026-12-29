"""Explore mode: G says "go explore" once and he roams until G says stop, he's stuck, or time's up.

His own mind (on the PC) looks at each picture and picks the next few steps; the rules here, not
the model, decide what's safe. The robot walks one step at a time, so a "stop" lands within one:
  - the front sensor must be working, or he won't start; close to something, he turns instead
  - never a step forward on a picture too dark to see, or one with stairs or a drop in it
  - the Pi still refuses or cuts short any step at an edge, an obstacle or a fall
  - tipped over: he waits for G to stand him up, then carries on by himself, and goes easy on the
    kind of turn that tipped him
  - anything G says pauses him; he answers, takes it as a hint, then carries on
Claude is never used here: a long walk mustn't eat G's plan.
"""
import base64
import difflib
import json
import re
import threading
import time

from tars_client import TarsError

DEFAULT_MINUTES, MAX_MINUTES = 10, 30
CLEAR_MM = 250              # nearer than this in front: turn, don't step (the Pi's own limit is 120)
MAX_STEPS, MAX_TURNS = 4, 3     # per decision, then look again
STUCK_TURNS = 14            # this many turns without one step forward: he's boxed in
SLIP_BURSTS, SLIP_MM = 4, 15    # walks in a row that got no closer to what's in front: slipping
DARK_LOOKS = 3
SAY_EVERY_S = 20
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

SYSTEM = """You are {name}, a small walking robot exploring G's home on your own. {mood}
Each time you get what your camera sees right now, and pick your next move. A step is only a few
centimetres and a turn is small. Be curious: head for open floor, doorways and things you
haven't seen. Don't go back and forth.
Set "hazard" to true if the way ahead has stairs, a step down, a ledge or drop, or a person or
pet close in front. You can't sense drops, so if you aren't sure, say true.
Reply with only one line of JSON:
{{"see": "what's here, a few words", "hazard": false, "go": "forward" or "left" or "right",
"count": 1 to 4, "say": "a short spoken line, only if there's something new worth saying, else empty"}}
Only describe what is really in the picture. Never say in "say" that you've reached or entered somewhere."""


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


def parse(reply):
    """His pick as a dict with safe values, or None if there's no sense in it."""
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or d.get("go") not in ("forward", "left", "right"):
        return None
    try:
        count = int(d.get("count") or 1)
    except (TypeError, ValueError):
        count = 1
    hazard = d.get("hazard")
    return {"go": d["go"], "count": max(1, count),
            "hazard": hazard not in (False, None, "", "false", "False", "no"),
            "see": " ".join(str(d.get("see") or "").split())[:120],
            "say": " ".join(str(d.get("say") or "").split())[:200]}


class Explorer:
    def __init__(self, tars, mind, say, name="TARS", done=None, clock=time.monotonic, sleep=time.sleep):
        self.tars, self.mind, self.say_line, self.name = tars, mind, say, name
        self.done = done                    # done(reason, summary, notes) once it's over
        self.clock, self.sleep = clock, sleep
        self.gate = threading.Lock()        # starting a step, or stopping: never both at once
        self.stopping = threading.Event()
        self.thread = None
        self.pauses, self.resume_at = 0, 0.0
        self.ended_at = None
        self.reset()

    def reset(self):
        self.notes, self.hints, self.path = [], [], []
        self.said_at, self.last_said = -1e9, ""
        self.turns = self.slips = self.dark = self.misses = self.interrupted = 0
        self.turning, self.tipped_on, self.last_move = "left", None, None
        self.stops_seen, self.stepping, self.reason = None, False, None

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
        pick = self._decide(jpeg, ahead)
        if self.stopping.is_set() or seen != self.interrupted:
            return None                     # G spoke while he was thinking: look afresh
        if pick is None:                    # no answer from his mind: no walking on a guess
            self.misses = self.misses + 1
            return "mind" if self.misses >= 3 else None
        self.misses = 0
        if pick["see"]:
            self.notes.append(pick["see"])
        self._say(pick["say"])
        go = pick["go"]
        if go == "forward" and (near or pick["hazard"]):
            go = self.turning
        if go == "forward":
            before = ahead
            why = self._walk("step_forward", min(MAX_STEPS, pick["count"]), seen)
            return why or self._slipping(before)
        if self.turns:                      # already turning: don't dither left, right, left
            go = self.turning
        count = min(MAX_TURNS, pick["count"])
        if self.tipped_on == "turn_" + go:  # that turn tipped him over: go round the other way
            go, count = ("left" if go == "right" else "right"), 1
        self.turning = go
        return self._walk("turn_" + go, count, seen)

    def _get_up(self):
        """Tipped over (the Pi has let his legs go limp and asked for a hand). Once G has stood
        him up and had time to let go, carry on without being told. Returns why not, or None."""
        self.tipped_on = self.last_move or self.tipped_on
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
        told = [f"In front of you: {'nothing within 2 metres' if ahead is None else f'something {ahead} mm away'}."]
        if ahead is not None and ahead <= CLEAR_MM:
            told.append("That's too close to walk forward: turn.")
        if self.path:
            told.append("Your last moves: " + ", ".join(self.path[-10:]) + ".")
        if self.notes:
            told.append("What you've seen so far: " + "; ".join(self.notes[-6:]) + ".")
        if self.last_said:
            told.append(f"You last said: \"{self.last_said}\" Don't repeat it.")
        if self.hints:
            told.append("G told you while you've been exploring: " + " / ".join(self.hints) + ". Follow that.")
        system = SYSTEM.format(name=self.name, mood=f"Dry humor, {self.humor} percent.")
        reply, problem, _ = self.mind.ask_with_tools(" ".join(told) + " Where next?", system,
                                                     images=[base64.b64encode(jpeg).decode()])
        pick = None if problem else parse(reply)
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
        if line and reason == "time" and notes:
            told, problem = self.mind.ask(
                "You've finished exploring. In one or two short spoken sentences, tell G the most "
                "interesting thing you saw. Only things on this list: " + "; ".join(notes[-12:]),
                f"You are {self.name}, a robot with dry humor, {self.humor} percent.")
            if told and not problem:
                line += " " + told
        if line:
            self.say_line(line)
        if self.done:
            self.done(reason, line, notes)
