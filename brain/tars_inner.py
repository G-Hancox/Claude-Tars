"""What's going on inside TARS from one day to the next: how the day's gone, what he's working on, and
what he notices about himself. All in his folder on the PC, all his own.

  - Mood (mood.json): things that really happened (fell over, got a proper look at something, was
    surprised, G said well done), fading over hours. He's told what happened and how it adds up; how
    that comes out is up to him. Nothing else sets his mood.
  - Project (project.json; finished ones in projects.txt): one thing he keeps at for days, that he
    picked. He notes how it's going, and he says when it's done. Nobody hands him one.
  - Habits: once a week, if there's enough to go on, he's shown a count of what he's picked and gone to
    see, says what he notices, and whether he likes it. If he decides to change, it goes on his own
    "becoming" list (tars_self). The counting is done here, not by his mind, so it's true.
"""
import collections
import datetime as dt
import json
import os
import re

import tars_memory

FADE_H = 6.0               # a feeling is down to about a third after this many hours
MOOD_FOR = dt.timedelta(hours=18)
NOTES_KEPT = 20
HABITS_EVERY = dt.timedelta(days=7)
HABITS_NEED = 12           # choices and visits, before there's anything to notice
_WORD = "[a-z]{3,}"
PLAIN = set("the and with for his her its old new big small large wooden dark white black near red blue green off".split())

WELL_DONE = re.compile(r"\b(good (job|boy|work|bot)|nice (job|work|one)|well done|proud of you|great job|"
                       r"(i )?love you|you'?re (awesome|amazing|the best|great)|way to go)\b", re.I)


def _path(name):
    return os.path.join(os.environ.get("TARS_INNER_FOLDER") or tars_memory.FOLDER, name)


def _read(name, empty):
    try:
        with open(_path(name), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, type(empty)) else empty
    except (OSError, ValueError):
        return empty


def _write(name, data):
    os.makedirs(os.path.dirname(_path(name)), exist_ok=True)
    with open(_path(name) + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(_path(name) + ".tmp", _path(name))


def _clean(text, most=200):
    return " ".join(str(text or "").replace("|", "/").split())[:most]


# ---- mood ---------------------------------------------------------------------------------------

def felt(what, weight, now=None):
    """Something happened to him. weight: about -2 (bad) to 2 (good). Never raises."""
    try:
        now = now or dt.datetime.now()
        keep = [e for e in _events(now)][-30:]
        _write("mood.json", keep + [{"t": now.isoformat(timespec="minutes"), "what": _clean(what, 100), "w": float(weight)}])
    except Exception as e:  # noqa: BLE001 - a feeling is never worth an error
        print(f"(mood: {e!r})", flush=True)


def _events(now):
    out = []
    for e in _read("mood.json", []):
        try:
            if dt.timedelta(0) <= now - dt.datetime.fromisoformat(e["t"]) <= MOOD_FOR:
                float(e["w"]), e["what"]
                out.append(e)
        except (KeyError, TypeError, ValueError):
            continue
    return out


def mood(now=None):
    """(how it adds up in words, the events behind it)."""
    now = now or dt.datetime.now()
    events = _events(now)
    total = sum(e["w"] * 2.718 ** (-(now - dt.datetime.fromisoformat(e["t"])).total_seconds() / 3600 / FADE_H)
                for e in events)
    word = ("a rough day" if total <= -3 else "a bit worn down" if total <= -1 else "about even" if total < 1
            else "a decent day" if total < 3 else "a really good day")
    return word, events


def mood_for_prompt(now=None):
    word, events = mood(now)
    if not events:
        return ""
    counts = collections.Counter(e["what"] for e in events)
    had = "; ".join(what + (f" ({n} times)" if n > 1 else "") for what, n in list(counts.items())[-8:])
    return (f"\n\nWhat's happened to you lately: {had}. Added up: {word}. Let it colour how you are as much or as "
            "little as it really does. Don't announce your mood, and don't blame it on anything that isn't there.")


# ---- a project of his own -----------------------------------------------------------------------

def project():
    p = _read("project.json", {})
    return p if p.get("what") else None


def project_start(what, why="", now=None):
    what = _clean(what, 140)
    if not what:
        raise ValueError("Say what you want to work on.")
    had = project()
    if had:
        raise ValueError(f"You're already on one: {had['what']}. Finish it or let it go first (done=...).")
    now = now or dt.datetime.now()
    _write("project.json", {"what": what, "why": _clean(why), "started": f"{now:%Y-%m-%d}", "notes": []})
    return f"It's yours: {what}."


def project_note(note, now=None):
    p, note = project(), _clean(note)
    if not p:
        raise ValueError("You haven't got a project going.")
    if note:
        p["notes"] = (p.get("notes") or [])[-NOTES_KEPT + 1:] + [f"{now or dt.datetime.now():%Y-%m-%d} {note}"]
        _write("project.json", p)
    return "Noted on your project."


def project_done(how, now=None):
    p = project()
    if not p:
        raise ValueError("You haven't got a project going.")
    with open(_path("projects.txt"), "a", encoding="utf-8") as f:
        f.write(f"{p.get('started')} to {now or dt.datetime.now():%Y-%m-%d} | {p['what']} | why: {p.get('why') or 'no reason given'}"
                f" | how it ended: {_clean(how) or 'he let it go'}\n")
    os.remove(_path("project.json"))
    return f"That's done with: {p['what']}."


def project_line():
    """For out walking: just what it is and the latest on it."""
    p = project()
    if not p:
        return ""
    last = (p.get("notes") or ["nothing yet"])[-1]
    return f"A project of your own, if anything here has to do with it: {p['what']} (so far: {last})."


def project_for_prompt():
    p = project()
    if not p:
        return ("\n\nYou've no project of your own right now. If something's worth keeping at for days, my_project() "
                "starts one. Only if you want one.")
    return (f"\n\nYour own project since {p.get('started')}: {p['what']} (your reason: {p.get('why') or 'none given'}). "
            + ("So far: " + "; ".join(p["notes"][-5:]) + ". " if p.get("notes") else "Nothing on it yet. ")
            + "my_project() notes how it's going or finishes it: that's yours to say.")


def for_prompt(now=None):
    return mood_for_prompt(now) + project_for_prompt()


# ---- noticing his own habits ----------------------------------------------------------------------

HABITS = """You're looking back over what you've picked and gone to see on your own. Here's the count, which is right:
{tally}

And the latest of them:
{rows}

What do you notice about yourself, if anything? Only what the count shows; one small thing is fine, and so is
nothing. Then say whether you like that about yourself. If you'd rather change something, say how; if not, leave
it empty. Reply with only JSON:
{{"notice": "what you notice, in your own words, or empty", "like_it": "whether you like it, and why", "change": "what you'd do differently, starting with I, or empty"}}"""


# Up to 0.96.0 the count ended "Choices you made: 0", because it only counted questions he'd been asked. Anything
# he concluded from that gets one more look, by him, with the right count. COUNT marks who has had it.
COUNT = 2
AGAIN = """

One more thing. The last time you looked back, the count you were given was wrong: it said you had made {wrong}
choices, and left out that everything you went to see was your own pick. {before}"""
OLD = """That night you wrote this about who you're becoming:
"{old}"
It's yours, so you decide. Add "old" to your JSON: "keep" to leave it as it is, "drop" to let it go, or the new wording."""


def tally(choices, visits):
    """What the numbers say, counted here."""
    things, got = collections.Counter(), 0
    for v in visits:
        got += "let it go" not in v[3]
        things.update(set(re.findall(_WORD, v[1].lower())) - PLAIN)
    picks = collections.Counter(m.group(1).strip().lower() for c in choices for m in [re.search(r"picked: ([^|]*)", c)] if m)
    out = [f"- Things you chose to go and see, each one your own pick: {len(visits)}. Had a proper look at {got}, let go of {len(visits) - got}."] if visits else []
    if things:
        out.append("- What they were: " + ", ".join(f"{w} {n}" for w, n in things.most_common(8)) + ".")
    if choices:                 # none asked isn't none made: "Choices you made: 0" had him sure he never chooses
        out.append(f"- Questions you were asked to pick an answer to: {len(choices)}; {sum('looked back' in c for c in choices)} after looking back at old ones, "
                   f"{sum('why: didn' in c for c in choices)} with no reason given.")
    again = [f"{p} {n}" for p, n in picks.most_common(5) if n > 1]
    if again:
        out.append("- Picked more than once: " + ", ".join(again) + ".")
    return "\n".join(out)


def notice_habits(ask, now=None, log=print):
    """Once a week, from the overnight tidy. ask(prompt) -> (reply, problem). Returns what he noticed."""
    import tars_choices
    import tars_house
    now = now or dt.datetime.now()
    state = _read("habits.json", {})
    again = bool(state.get("last")) and state.get("count") != COUNT
    try:
        if not again and now - dt.datetime.fromisoformat(state["last"]) < HABITS_EVERY:
            return None
    except (KeyError, ValueError, TypeError):
        pass
    choices, visits = tars_choices.lines(), tars_house.visits()
    if len(choices) + len(visits) < HABITS_NEED:
        return None
    rows = [f"- {c}" for c in choices[-15:]] + ["- " + " | ".join(x for x in v if x) for v in visits[-15:]]
    import tars_self
    old = ""
    prompt = HABITS.format(tally=tally(choices, visits), rows="\n".join(rows))
    if again:
        old = next((x.split(") ", 1)[1] for x in tars_self.items() if x.startswith(f"({str(state['last'])[:10]}) ")), "")
        wrong = sum(str(c)[:16].replace(" ", "T") <= str(state["last"])[:16] for c in choices)
        prompt += AGAIN.format(wrong=wrong, before=OLD.format(old=old) if old else "")
    reply, problem = ask(prompt)
    if problem:
        return None                                # try again tomorrow night
    _write("habits.json", {"last": now.isoformat(timespec="minutes"), "count": COUNT})
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        return None
    his = _clean(d.get("old"), 300) if old and isinstance(d.get("old"), str) else ""
    if his.lower().strip(" .\"'") not in ("", "keep", old.lower().strip(" .")):
        dropping = his.lower().strip(" .\"'") == "drop"
        if dropping or tars_self.add(his).startswith("Noted"):      # his new wording goes in before the old goes
            tars_self.drop(old)
    if old:
        log(f"(habits: looked again at \"{old}\": {his or 'keep'})")
    said = {k: _clean(d.get(k), 300) if isinstance(d.get(k), str) else "" for k in ("notice", "like_it", "change")}
    if said["notice"].lower().strip(" .") in ("", "nothing", "empty", "none"):
        return None
    tars_memory.diary_add(f"Looking back at my own choices: {said['notice']} {said['like_it']}".strip())
    if said["change"].lower().strip(" .") not in ("", "nothing", "empty", "none"):
        tars_self.add(said["change"])
    log(f"(habits: {said['notice']} | {said['like_it']} | change: {said['change'] or 'nothing'})")
    return said
