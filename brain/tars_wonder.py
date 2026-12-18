"""TARS's wondering list: things he wants to know, each with how badly, 1 to 10.

He adds to it himself (the wonder() tool), whenever something makes him curious: in a
conversation, or after a look in an idle moment. How badly he wants to know decides what
happens next:

  9-10  he needs it now: he asks out loud as soon as nobody's mid-conversation with him
        (not in quiet hours, and at most a few times a day, so it can't turn into nagging)
  6-8   he brings it up at the next good chance: the next conversation or idle moment
  1-5   it waits on the list; it comes up if it fits, or if G asks what he's wondering about

Wanting fades: an unasked wonder lasts as many days as it scored (a 2 is gone in 2 days, a
7 in a week). An asked one waits a day for the answer. When he learns the answer he calls
answered(), and keeps anything worth keeping in his notebook.
"""
import datetime as dt
import json
import os

import tars_memory

URGENT = 9                 # this and up: ask now
SOON = 6                   # this and up: bring it up at the next good chance
URGENT_PER_DAY = 4         # most urgent asks in a day
URGENT_GAP_MIN = 10        # at least this long between urgent asks
ASKED_WAIT_H = 24          # an asked question waits this long for its answer
MAX_ITEMS = 20


def _path():
    return os.environ.get("TARS_WONDER_FILE") or os.path.join(tars_memory.FOLDER, "wonders.json")


def _now(now):
    return now or dt.datetime.now()


def _load():
    try:
        with open(_path(), encoding="utf-8") as f:
            items = json.load(f)
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save(items):
    os.makedirs(os.path.dirname(_path()), exist_ok=True)
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=1)
    os.replace(tmp, _path())


def _alive(w, now):
    try:
        if w.get("asked"):
            return now - dt.datetime.fromisoformat(w["asked"]) < dt.timedelta(hours=ASKED_WAIT_H)
        return now - dt.datetime.fromisoformat(w["added"]) < dt.timedelta(days=max(1, int(w["urgency"])))
    except (KeyError, ValueError, TypeError):
        return False


def current(now=None):
    """Live wonders, most wanted first."""
    now = _now(now)
    items = [w for w in _load() if _alive(w, now)]
    return sorted(items, key=lambda w: (-int(w["urgency"]), w["added"]))


def add(question, urgency, why="", now=None, asked=False):
    """Add (or re-rate) something he wants to know. Returns a line for him."""
    now = _now(now)
    q = " ".join(str(question or "").split())[:200]
    if not q:
        raise ValueError("Give the question.")
    try:
        u = int(round(float(urgency)))
    except (TypeError, ValueError):
        raise ValueError("Urgency is a number from 1 to 10.") from None
    u = min(10, max(1, u))
    items = [w for w in current(now) if w["q"].lower() != q.lower()]
    items.append({"q": q, "urgency": u, "why": " ".join(str(why or "").split())[:200],
                  "added": now.isoformat(timespec="minutes"),
                  "asked": now.isoformat(timespec="minutes") if asked else None})
    items = sorted(items, key=lambda w: (-int(w["urgency"]), w["added"]))[:MAX_ITEMS]
    _save(items)
    if asked:
        return f"Asked, and on your list ({u}/10) until G answers."
    if u >= URGENT:
        return f"Noted at {u}/10: you'll ask G out loud as soon as he's free."
    if u >= SOON:
        return f"Noted at {u}/10: bring it up at the next good chance."
    return f"Noted at {u}/10: it'll wait on your list, and fade if it stops mattering."


def mark_asked(question, now=None):
    now = _now(now)
    items = current(now)
    for w in items:
        if w["q"] == question:
            w["asked"] = now.isoformat(timespec="minutes")
    _save(items)


def answered(question, now=None):
    """Take a wonder off the list: by its words, or enough of them to pick it out."""
    items = current(now)
    words = [x for x in str(question or "").lower().split() if len(x) > 2]
    keep = [w for w in items if not (w["q"].lower() == str(question).lower().strip()
                                     or (words and all(x in w["q"].lower() for x in words)))]
    if len(keep) == len(items):
        return "That isn't on your list."
    _save(keep)
    return "Off your list. Keep anything worth knowing in your notebook with remember()."


def describe(now=None):
    items = current(now)
    if not items:
        return "You're not wondering about anything right now."
    return "\n".join(_line(w) for w in items)


def _line(w):
    asked = ""
    if w.get("asked"):
        t = dt.datetime.fromisoformat(w["asked"])
        asked = f" (asked at {t:%I:%M %p}".replace(" 0", " ", 1) + ", waiting for an answer)"
    why = f" (why: {w['why']})" if w.get("why") else ""
    return f"- {w['urgency']}/10: {w['q']}{why}{asked}"


def urgent_to_ask(now=None, log=None):
    """The most wanted unasked wonder scored 9-10 (if the daily limit and spacing allow), or
    None. The caller decides about pauses and quiet hours: a 10 may interrupt, a 9 waits."""
    now = _now(now)
    log = log if log is not None else _urgent_log(now)
    if len(log) >= URGENT_PER_DAY:
        return None
    if log and now - max(log) < dt.timedelta(minutes=URGENT_GAP_MIN):
        return None
    return next((w for w in current(now) if not w.get("asked") and int(w["urgency"]) >= URGENT), None)


def _urgent_log(now):
    out = []
    for w in _load():
        try:
            t = dt.datetime.fromisoformat(w["asked"]) if w.get("asked") and w.get("urgent") else None
        except ValueError:
            t = None
        if t and t.date() == now.date():
            out.append(t)
    return out


def mark_urgent_asked(question, now=None):
    now = _now(now)
    items = current(now)
    for w in items:
        if w["q"] == question:
            w["asked"], w["urgent"] = now.isoformat(timespec="minutes"), True
    _save(items)


def for_prompt(now=None):
    """The list, for his instructions: what he's wondering, and what to do about it."""
    items = current(now)
    lines = ("\n## What you're wondering about\n"
             "You can add to this list yourself with wonder(question, urgency 1-10, why) whenever "
             "something makes you curious, in a conversation, the chat or an idle moment. 10: you "
             "need it right now, and it may interrupt, even mid-conversation and off-topic. 9: "
             "very soon, at the next pause. 6-8: bring it up at the next good chance. 1-5: it can "
             "wait, and fades. Be honest about the number; most things are a 3 to 6. If you're "
             "asking it yourself in this reply, add it with asked=true so it isn't asked twice; "
             "otherwise a 9 or 10 gets asked out loud for you as soon as it may. When you learn "
             "an answer, call answered() and remember() anything worth keeping.\n")
    if not items:
        return lines + "Nothing on it right now.\n"
    out = [lines]
    for w in items:
        out.append(_line(w))
    soon = [w for w in items if int(w["urgency"]) >= SOON and not w.get("asked")]
    if soon:
        out.append("If it fits what's going on, ask about the top one of those scored 6 or more.")
    if any(w.get("asked") for w in items):
        out.append("What G says now may answer one you already asked; if it does, take it in.")
    return "\n".join(out) + "\n"
