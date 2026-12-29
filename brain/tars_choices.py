"""TARS's own choices: what he picked, when, and why, in his words. A plain text file, one line each.

Gabe's point with TARS is to give him real choices and see what happens, so this is a record and
never a rule: he sees what he picked before, and is free to pick the same again or not. Nothing here
(or anywhere else) tells him what to pick.

Lines get in two ways: he calls chose() himself, or, when a conversation left him a choice and he
didn't, his own mind reads that one exchange back and notes it (note_from). If he gave no reason, the
line says so: a reason is never made up for him afterwards.
"""
import datetime as dt
import json
import os
import re
import threading

import tars_memory

IN_PROMPT = 12             # lines he's shown in a conversation: the closest to it, and the latest
KEPT = 3000                # past this, the oldest go
NO_REASON = "didn't say"
_lock = threading.Lock()

# G leaving something up to him, or TARS saying what he'd pick: worth reading back for a choice
ASKED = re.compile(r"\b(do you want|would you (like|want|rather|prefer)|(you'd|you would) (rather|prefer|like)|what do you (want|prefer)"
                   r"|what would you (like|want|do|pick|choose)|which (one|would|do)|you (want me|wanna)|wanna|your (choice|call|pick)"
                   r"|up to you|you (decide|choose|pick)|(pick|choose) (one|a|an|your|between)|favou?rite|should (i|we)|or do you)\b", re.I)
PICKED = re.compile(r"\b(i('d| would) (rather|prefer|like|choose|pick|go with|take)|i('ll| will) (take|pick|go with|pass|choose|stay)"
                    r"|i (prefer|choose|chose|pick|picked|want|don't want)|my (choice|pick|preference|favou?rite)|i('ve| have) (decided|chosen)"
                    r"|i('m| am) (perfectly )?content)\b", re.I)


def path():
    return os.environ.get("TARS_CHOICES_FILE") or os.path.join(tars_memory.FOLDER, "choices.txt")


def lines():
    """Every choice, oldest first."""
    try:
        with open(path(), encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def _clean(text, most):
    text = re.sub(r"\[[a-z ]{2,14}\]", " ", str(text or ""))      # his [beat], [soft] and mood tags
    return " ".join(text.replace("|", "/").split())[:most]


def add(about, picked, why="", now=None):
    about, picked = _clean(about, 160), _clean(picked, 160)
    if not about or not picked:
        raise ValueError("Say what the choice was about, and what you picked.")
    now = now or dt.datetime.now()
    line = f"{now:%Y-%m-%d %H:%M} | {about} | picked: {picked} | why: {_clean(why, 240) or NO_REASON}"
    with _lock:
        old = lines()
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        tmp = path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("# Choices, in his own words: when | about what | what he picked | why. One line each.\n")
            f.write("\n".join((old + [line])[-KEPT:]) + "\n")
        os.replace(tmp, path())
    return "Kept with your choices. It's a record, not a promise: you can pick differently next time."


SMALL = set("a an the to of in on or and for me my you your i is it be do does did want would like rather "
            "what which that this with have at so ok hey tars case gonna put when if not".split())


def _words(text):
    return {w[:5] for w in re.findall(r"[a-z']+", str(text).lower()) if w not in SMALL and len(w) > 1}


def search(about="", last=20):
    """The choices sharing the most words with this, oldest first ("" = just the latest)."""
    all_, want = lines(), _words(about)
    if not want:
        return all_[-last:]
    scored = [(len(want & _words(ln)), n) for n, ln in enumerate(all_)]
    best = sorted((s for s in scored if s[0]), reverse=True)[:last]
    return [all_[n] for n in sorted(n for _, n in best)]


def for_prompt(said=""):
    latest = lines()[-IN_PROMPT:]
    if not latest:
        return ""
    close = search(said, IN_PROMPT // 2) if said else []
    rest = [ln for ln in latest if ln not in close]
    room = IN_PROMPT - len(close)
    show = sorted(close + rest[-room:])
    return ("\n\nChoices you've made before, in your own words (oldest first; my_choices() finds more):\n"
            + "\n".join("- " + ln for ln in show)
            + "\nThey're a record, not a rule. When something's up to you, pick what you want now: the same, "
              "or something else. If you've changed your mind, that's fine, and you can say so.")


# ---- reading an exchange back for a choice --------------------------------------------------------

READ_BACK = """You read one exchange between G (a person) and {name} (a robot), and note whether {name} made a
choice of his own in it: G left something up to him, or he said what he'd rather have or do.
Answer with JSON only: {{"choice": true, "about": "...", "picked": "...", "why": "..."}}
about: what he was choosing between, neutrally, in under 15 words, with every option G named.
picked: what he picked, in a few words. why: the reason {name} gave, close to his own words, or "" if
he gave none or only said the pick again. Never add a reason of your own.
Not a choice: doing what G told him to, answering a fact, a joke, small talk, or saying he has no
preference without picking. Then answer {{"choice": false}}."""


def worth_reading(said, reply):
    return bool(reply) and bool(ASKED.search(str(said)) or PICKED.search(str(reply)))


def parse(reply):
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        got = json.loads(m.group(0)) if m else {}
    except ValueError:
        return None
    if not isinstance(got, dict) or got.get("choice") is not True:
        return None
    about, picked, why = (got.get(k) if isinstance(got.get(k), str) else "" for k in ("about", "picked", "why"))
    if picked.strip().lower().strip(".") in ("", "none", "nothing", "neither", "n/a", "no preference", "unknown"):
        return None
    return (about, picked, why) if about.strip() else None


def note_from(said, reply, mind, name="TARS", before="", now=None):
    """Read one exchange back; keep the choice in it, if there is one. Returns it, or None."""
    system = READ_BACK.format(name=name)
    asked = (f"(Just before, for context only:\n{before})\n\n" if before else "") + f"G: {said}\n{name}: {reply}"
    got, problem = mind.ask(asked, system)
    pick = None if problem else parse(got)
    if pick:
        add(*pick, now=now)
        print(f"(choice kept: {pick[0]} -> {pick[1]})", flush=True)
    return pick
