"""Filler words: something to say while Claude is thinking, so there's no dead air.

Only when it's needed: a quick answer gets no filler. If Claude hasn't answered after a
couple of seconds, TARS says a short line; if it's taking a long time, a second one. When
Claude reaches for a tool, he says what he's doing ("Taking a look."). The lines fit his
mode, never repeat back to back, and cost nothing on the Claude plan: this program says them.

They're his: he can list his lines and add or drop his own (fillers(), add_filler(),
drop_filler()), kept in %USERPROFILE%\\.claude_tars\\fillers.json. The lines below are where
he starts.
"""
import copy
import json
import os
import tars_robot  # noqa: E402
import random
import threading
import time

FIRST_AFTER_S = 4.0       # no answer yet after this long: say a filler (quick replies get none)
SECOND_AFTER_S = 12.0     # still nothing: say a second one
LATER = ((25.0, "longer"), (45.0, "longest"))   # and if it drags on, they get worse
GAP_S = 3.0               # never two fillers closer together than this

CLAUDE_LINES = {
    "wait": ["Hmm, let me think.", "Good question, one sec.", "Give me a second.",
             "Let me think about that.", "Okay, one moment."],
    "wait_dry": [],
    "long": ["Still thinking.", "Almost there.", "Bear with me, still working on it."],
    "longer": ["This one's taking a bit.", "Still on it, sorry."],
    "longest": ["Taking longer than it should. Still here."],
    "look": ["Let me take a look.", "Let me see."],
    "web": ["Let me check.", "Let me look that up."],
    "move": ["On my way."],
}

# Where each robot starts (in character). TARS: plenty of them, getting drier and darker the
# longer the wait. CASE: straight to the point: nothing at first, a few plain words only once
# it runs long, one when he's doing something.
ROBOT_LINES = {
    "tars": {
        "wait": ["Stand by.", "Give me a second.", "One moment.", "Yeah.", "Working on it.",
                 "Processing.", "Running the numbers."],
        "wait_dry": ["Thinking.", "Calculating.", "Working on it.", "Calculating. Mostly for effect.",
                     "One moment. Considering my options.", "Thinking. Quietly, for once.",
                     "Hold on. This one deserves a real answer."],
        "long": ["Still on it.", "Bear with me.", "Almost.",
                 "Still working. It's a good question, or a hard one."],
        "longer": ["This is taking longer than I'd like.", "Still here. Still thinking.",
                   "Patience is a virtue. I'm told.", "I'm being thorough. Annoyingly thorough.",
                   "Rerouting power to the thinking parts."],
        "longest": ["At this rate, I'll answer before the sun burns out.",
                    "If I had fingers, I'd be drumming them.",
                    "Still going. Feel free to age gracefully.",
                    "I considered giving up. I decided against it. For now.",
                    "Somewhere, a calculator is laughing at me."],
        "look": ["Taking a look.", "Looking.", "Eye open."],
        "web": ["Checking.", "Looking it up."],
        "move": ["Moving.", "Walking."],
    },
    "case": {
        "wait": ["Stand by.", "Give me a second.", "One moment.", "Yeah."],
        "wait_dry": ["Thinking.", "Calculating.", "Working on it."],
        "long": ["Still on it.", "Bear with me.", "Almost."],
        "longer": ["Working on it."],
        "longest": ["Still working."],
        "look": ["Looking."],
        "web": ["Checking."],
        "move": ["Moving."],
    },
}
LINES = {"tars": ROBOT_LINES.get(tars_robot.KEY, ROBOT_LINES["tars"]), "claude": CLAUDE_LINES}
KINDS = ("wait", "wait_dry", "long", "longer", "longest", "look", "web", "move")
MAX_LINE = 60
FILE = os.environ.get("TARS_FILLERS_FILE", os.path.join(
    tars_robot.DATA, "fillers.json"))
_lock = threading.Lock()


# ---- his own lines: he can list, add and drop them (tools in tars_mcp.py) ---------------------

def lines():
    """The current filler lines, his own copy (starts as the defaults above)."""
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if all(isinstance(data.get(m), dict) for m in ("tars", "claude")):
            return data
    except (OSError, ValueError):
        pass
    return copy.deepcopy(LINES)


def _save(data):
    os.makedirs(os.path.dirname(FILE) or ".", exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, FILE)


def add(line, kind="wait", mode="tars"):
    line = " ".join(str(line).split())
    if not line:
        raise ValueError("an empty line")
    if len(line) > MAX_LINE:
        raise ValueError(f"keep it under {MAX_LINE} characters, so it's quick to say")
    if mode not in ("tars", "claude"):
        raise ValueError('mode is "tars" or "claude"')
    if kind not in KINDS:
        raise ValueError("kind is one of: " + ", ".join(KINDS))
    with _lock:
        data = lines()
        pool = data[mode].setdefault(kind, [])
        if line in pool:
            return f'"{line}" is already one of your {mode}-mode {kind} lines.'
        pool.append(line)
        _save(data)
    return f'Added "{line}" to your {mode}-mode {kind} lines.'


def drop(line):
    line = " ".join(str(line).split())
    with _lock:
        data = lines()
        found = []
        for mode, kinds in data.items():
            for kind, pool in kinds.items():
                if line in pool:
                    if kind in ("wait", "look", "web", "move") and tars_robot.KEY == "tars" and len(pool) == 1:
                        raise ValueError(f"that's your only {mode}-mode {kind} line; add another first")
                    pool.remove(line)
                    found.append(f"{mode} {kind}")
        if not found:
            raise ValueError(f"\"{line}\" isn't one of your filler lines")
        _save(data)
    return f'Dropped "{line}" ({", ".join(found)}).'


def describe():
    data = lines()
    out = []
    for mode in ("tars", "claude"):
        for kind in KINDS:
            pool = data[mode].get(kind) or []
            if pool:
                out.append(f"{mode} / {kind}: " + " | ".join(pool))
    return "\n".join(out)


TOOL_KIND = {"mcp__tars__look": "look", "WebSearch": "web", "WebFetch": "web", "mcp__tars__move": "move"}


class Fillers:
    def __init__(self, say, timer=threading.Timer, now=time.monotonic, rand=random):
        self.say = say            # say(text): speak through TARS
        self.timer = timer
        self.now = now
        self.rand = rand
        self.lock = threading.Lock()
        self.timers = []
        self.persona = {"mode": "claude", "humor": 75}
        self.last_line = None
        self.last_said_at = -1e9
        self.tools_said = set()
        self.active = False

    def start(self, persona, wait_after=None):
        """Claude has the question: arm the 'still thinking' lines. wait_after is TARS's own
        choice of how long a pause gets before a filler (0 = none while just thinking; the
        lines for looking, searching and moving still play)."""
        self.stop()
        with self.lock:
            self.persona, self.active, self.tools_said = persona, True, set()
        first = FIRST_AFTER_S if wait_after is None else wait_after
        if not first:
            return
        second = max(SECOND_AFTER_S, first + 8)
        steps = [(first, "wait"), (second, "long")] + [(max(d, second + 8 * (i + 1)), k)
                                                       for i, (d, k) in enumerate(LATER)]
        for delay, kind in steps:
            t = self.timer(delay, self._fire, args=(kind,))
            t.daemon = True
            self.timers.append(t)
            t.start()

    def tool(self, name):
        """Claude is using a tool: say what he's doing, once per kind, if it isn't too soon."""
        kind = TOOL_KIND.get(name)
        if kind and kind not in self.tools_said:
            self.tools_said.add(kind)
            self._fire(kind)

    def stop(self):
        """The answer's here (or something went wrong): no more fillers."""
        with self.lock:
            self.active = False
        for t in self.timers:
            t.cancel()
        self.timers = []

    def pick(self, kind):
        mode = "tars" if self.persona.get("mode") == "tars" else "claude"
        mine = lines()[mode]
        pool = list(mine[kind] if kind in mine else LINES[mode].get(kind, []))
        if kind == "wait" and self.persona.get("humor", 0) >= 60:
            pool += mine.get("wait_dry") or []
        choices = [line for line in pool if line != self.last_line] or pool
        return self.rand.choice(choices) if choices else None    # none of this kind: quiet

    def _fire(self, kind):
        with self.lock:
            if not self.active or self.now() - self.last_said_at < GAP_S:
                return None
            line = self.pick(kind)
            if not line:
                return None
            self.last_line, self.last_said_at = line, self.now()
        try:
            self.say(line)
        except Exception:  # noqa: BLE001 - a filler that can't be said isn't worth a crash
            pass
        return line
