"""What TARS has learned about talking with G: short lessons he reads before every reply.

Two ways in:
- on the spot: lesson("...") when something lands or flops ("short answers when he's working",
  "he says 'the shop' for the garage");
- every night: after the 3 AM tidy, he reads the day's transcript and looks at how the
  conversations went: where G laughed, corrected him, cut him off, repeated himself, said
  "too long", ignored a question. He rewrites the list: keeps what still holds, adds what the
  day taught, drops what turned out wrong. G can say what to keep or drop too.

Kept in %USERPROFILE%\\.claude_tars\\lessons.md, one lesson per line, newest last. It stays
short (MAX lessons) so it's cheap to read every time.
"""

import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import re
import threading

FOLDER = tars_robot.DATA
PATH = os.environ.get("TARS_LESSONS_FILE", os.path.join(FOLDER, "lessons.md"))
STATE = os.path.join(FOLDER, "lessons-state.json")
MAX = 20                  # lessons kept; the nightly review merges and trims to this
MAX_CHARS = 200           # per lesson
TRANSCRIPT_CHARS = 30000  # how much of a day the nightly review reads (the end of the day)
_lock = threading.Lock()

HEADER = ("# What TARS has learned about talking with G\n\n"
          "One lesson per line. He adds to it himself and reviews it every night; edit freely.\n\n")


def lessons(path=None):
    try:
        with open(path or PATH, encoding="utf-8") as f:
            return [ln[2:].strip() for ln in f if ln.startswith("- ") and ln[2:].strip()]
    except OSError:
        return []


def _write(items, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(HEADER + "".join(f"- {x}\n" for x in items))
    os.replace(tmp, path)


def _clean(text):
    text = " ".join(str(text).split()).lstrip("-• ").strip()
    return text[:MAX_CHARS].rstrip()


# A lesson is about how to talk with G, never a fixed script: "end every reply with a knock-knock
# joke" (written after a knock-knock game) had him saying "Knock, knock" after every sentence.
SCRIPT = re.compile(r"\b(end|start|finish|close|open|begin)\w*\b.{0,40}\b(every|each|all|any|the|a|your)\s+"
                    r"(response|reply|replies|responses|answer|answers|sentence|sentences|message|line)s?\b"
                    r"|\balways (say|tell|end|start|add|include)\b.{0,30}\b(joke|knock)", re.I)


def scripted(text):
    return bool(SCRIPT.search(text or ""))


def add(text, path=None):
    text = _clean(text)
    if not text:
        return "Nothing to add."
    if scripted(text):
        return ("Not added: a lesson is about how to talk with G, not a line to repeat every time "
                "(that gets old fast). Note what worked instead, e.g. \"G enjoys playing joke games\".")
    with _lock:
        items = lessons(path)
        if any(text.lower() == x.lower() for x in items):
            return "Already in your lessons."
        items.append(text)
        _write(items[-MAX * 2:], path)   # the nightly review trims it back to MAX
    return "Lesson noted."


def drop(text, path=None):
    want = _clean(text).lower()
    with _lock:
        items = lessons(path)
        keep = [x for x in items if want not in x.lower()]
        if len(keep) == len(items):
            return "No lesson matches that."
        _write(keep, path)
    return f"Dropped {len(items) - len(keep)} lesson(s)."


def for_prompt(path=None):
    items = [x for x in lessons(path) if not scripted(x)]    # a script that slipped in is ignored
    if not items:
        return ""
    return ("\n\nWhat you've learned about talking with G (follow these; lesson() adds one):\n"
            + "\n".join(f"- {x}" for x in items))


# ---- the nightly review ---------------------------------------------------------------------

REVIEW = """\
It's the middle of the night. Before you sleep, look back at how today's conversations with G
went, and update what you've learned about talking with him.

Look for signs in the transcript, they're usually small:
- he laughed ("lol", "haha") or said something like "good one": that landed;
- he corrected you ("no, I meant...", "that's not right"), repeated himself, or rephrased:
  you missed something, or misheard (voice lines are speech-to-text and can be garbled);
- he said "too long", "short version", cut you off, or answered in one word: too much talk;
- he ignored a question or changed the subject: wrong moment, or not interesting to him;
- the words he uses for things, what he cares about, when he's busy, what he likes you to do.

Then write your lessons again: keep the ones that still hold, add what today taught you, merge
ones that say the same thing, and drop any that today showed were wrong. At most {max}, each
one short, practical and about how to talk with G (facts about the world and the house belong
in your notebook, not here). Never a fixed script to repeat ("end every reply with a joke",
"always say X"): that gets old in an hour. Keep lessons G asked you to keep. Don't invent anything that
isn't in the transcript or your current lessons. If today taught nothing new, return them as
they are.

Reply with exactly these two parts and nothing else:
LESSONS:
- one lesson per line
CHANGED: one short line, in your own words, on what you learned today (or "nothing new")

Your lessons now:
{lessons}

Today's transcript{cut}:
{transcript}
"""


def _load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(state):
    os.makedirs(FOLDER, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE)


def parse(reply):
    m = re.search(r"LESSONS:\s*(.*?)\s*CHANGED:\s*(.*)", reply or "", re.S)
    if not m:
        raise ValueError("the review didn't come back in the expected shape")
    items = [_clean(ln) for ln in m.group(1).splitlines() if ln.strip().startswith(("-", "•"))]
    items = [x for x in items if x]
    return items, " ".join(m.group(2).split())[:200]


def day_to_review(now):
    """The day whose conversations tonight's review covers: before 6 AM it's yesterday."""
    return (now - dt.timedelta(hours=6)).date()


def review(ask, now=None, transcript_path=None, log=print):
    """Read the day's transcript and rewrite the lessons. Returns the CHANGED line, or None.
    ask(prompt) -> (reply, problem): one Claude call, no tools."""
    import tars_transcript
    now = now or dt.datetime.now()
    day = day_to_review(now)
    state = _load_state()
    if state.get("reviewed") == day.isoformat():
        return None
    path = transcript_path or tars_transcript.path_for(day)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    # only worth it if G actually talked to him that day
    if not re.search(r"^\S+\s+G\b", text, re.M):
        state["reviewed"] = day.isoformat()
        _save_state(state)
        return None
    cut = ""
    if len(text) > TRANSCRIPT_CHARS:
        text, cut = text[-TRANSCRIPT_CHARS:], " (the last part of it)"
    current = lessons()
    reply, problem = ask(REVIEW.format(max=MAX, lessons="\n".join(f"- {x}" for x in current) or "(none yet)",
                                       cut=cut, transcript=text))
    state["reviewed"] = day.isoformat()
    _save_state(state)
    if problem:
        log(f"Lessons: review failed ({problem}); lessons left as they were.")
        return None
    try:
        items, changed = parse(reply)
        if current and len(items) < min(len(current), MAX) // 2:
            raise ValueError(f"it would drop {len(current) - len(items)} of {len(current)} lessons")
    except ValueError as e:
        log(f"Lessons: didn't use tonight's review ({e}).")
        return None
    with _lock:
        _write(items[:MAX])
    log(f"Lessons: {changed} ({len(current)}->{len(items[:MAX])} lessons)")
    return changed
