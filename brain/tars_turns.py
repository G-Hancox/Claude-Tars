"""Taking turns out loud: TARS and CASE each run their own brain, so without this one's "Stand
by." could land on top of the other's sentence.

Whoever starts speaking leaves a note in the PC's shared folder saying until when he'll be
talking (worked out from the length of the line). Before speaking, a robot checks the other's:
  - a filler line ("Stand by.") is just dropped if the other is mid-sentence: it's only there
    to fill silence, and there isn't any
  - anything else waits until he's done (up to WAIT_MAX_S), then goes
Nothing is kept: each note is a time a few seconds ahead, overwritten every line.
"""
import json
import os
import time

import tars_robot

WAIT_MAX_S = 25.0
CHARS_PER_S = 13.0      # about how fast they talk, for how long a line takes
LEAD_S = 0.8            # the voice starting up, and a breath after


def _note(key):
    return tars_robot.shared(f"speaking-{key}.json")


def speaking_until(key, clock=time.time):
    """When that robot will be done talking (wall clock), or 0."""
    try:
        with open(_note(key), encoding="utf-8") as f:
            until = float(json.load(f).get("until", 0))
    except (OSError, ValueError, TypeError):
        return 0.0
    return until if until > clock() else 0.0


def others_until(clock=time.time):
    return max([speaking_until(k, clock) for k in tars_robot.ROBOTS if k != tars_robot.KEY] or [0.0])


def line_seconds(text):
    return LEAD_S + len(str(text or "")) / CHARS_PER_S


def before_speaking(text, filler=False, clock=time.time, sleep=time.sleep):
    """True to go ahead and speak (and the note is left), False to drop this filler."""
    until = others_until(clock)
    if until:
        if filler:
            return False
        sleep(max(0.0, min(until - clock(), WAIT_MAX_S)))
    try:
        os.makedirs(os.path.dirname(_note(tars_robot.KEY)), exist_ok=True)
        with open(_note(tars_robot.KEY), "w", encoding="utf-8") as f:
            json.dump({"until": clock() + line_seconds(text), "text": str(text or "")[:600],
                       "who": tars_robot.NAME}, f)
    except OSError:
        pass
    return True


HEARD_LAG_S = 20.0      # the mic and speech-to-text land this long after he's finished, at most


def saying_now(clock=time.time):
    """[(name, text)] of what the other robots are saying out loud right now (or just finished):
    "I'm saying this" from their own notes, so what the mic picks up can be told apart from G."""
    out = []
    for key in tars_robot.ROBOTS:
        if key == tars_robot.KEY:
            continue
        try:
            with open(_note(key), encoding="utf-8") as f:
                note = json.load(f)
        except (OSError, ValueError):
            continue
        if note.get("text") and float(note.get("until", 0)) + HEARD_LAG_S > clock():
            out.append((note.get("who") or tars_robot.ROBOTS[key]["name"], note["text"]))
    return out
