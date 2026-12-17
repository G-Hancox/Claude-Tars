"""Filler words: something to say while Claude is thinking, so there's no dead air.

Only when it's needed: a quick answer gets no filler. If Claude hasn't answered after a
couple of seconds, TARS says a short line; if it's taking a long time, a second one. When
Claude reaches for a tool, he says what he's doing ("Taking a look."). The lines fit his
mode, never repeat back to back, and cost nothing on the Claude plan: this program says them.
"""
import random
import threading
import time

FIRST_AFTER_S = 2.0       # no answer yet after this long: say a filler
SECOND_AFTER_S = 12.0     # still nothing: say a second one
GAP_S = 3.0               # never two fillers closer together than this

LINES = {
    "tars": {
        "wait": ["Working on it.", "Stand by.", "Processing.", "Give me a second.",
                 "Running the numbers.", "One moment."],
        "wait_dry": ["Calculating. Mostly for effect.", "One moment. Considering my options.",
                     "Thinking. Quietly, for once.", "Hold on. This one deserves a real answer."],
        "long": ["Still on it.", "Bear with me.", "Still working. It's a good question, or a hard one."],
        "look": ["Taking a look.", "Looking."],
        "web": ["Checking.", "Looking it up."],
        "move": ["Moving."],
    },
    "claude": {
        "wait": ["Hmm, let me think.", "Good question, one sec.", "Give me a second.",
                 "Let me think about that.", "Okay, one moment."],
        "wait_dry": [],
        "long": ["Still thinking.", "Almost there.", "Bear with me, still working on it."],
        "look": ["Let me take a look.", "Let me see."],
        "web": ["Let me check.", "Let me look that up."],
        "move": ["On my way."],
    },
}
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

    def start(self, persona):
        """Claude has the question: arm the 'still thinking' lines."""
        self.stop()
        with self.lock:
            self.persona, self.active, self.tools_said = persona, True, set()
        for delay, kind in ((FIRST_AFTER_S, "wait"), (SECOND_AFTER_S, "long")):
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
        pool = list(LINES[mode][kind])
        if kind == "wait" and self.persona.get("humor", 0) >= 60:
            pool += LINES[mode]["wait_dry"]
        choices = [line for line in pool if line != self.last_line] or pool
        return self.rand.choice(choices)

    def _fire(self, kind):
        with self.lock:
            if not self.active or self.now() - self.last_said_at < GAP_S:
                return None
            line = self.pick(kind)
            self.last_line, self.last_said_at = line, self.now()
        try:
            self.say(line)
        except Exception:  # noqa: BLE001 - a filler that can't be said isn't worth a crash
            pass
        return line
