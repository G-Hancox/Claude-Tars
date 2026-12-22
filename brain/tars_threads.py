"""Separate chats, like group chats on a phone, and what each robot knows of the ones he's in.

The chat window splits the day into four chats: "tars" (just G and TARS), "case" (just G and
CASE), "both" (G and both of them) and "live" (everything said out loud, and the answers).
Each robot's brain keeps a conversation per chat, and before answering in one he's given its
last lines, so in "both" and "live" he sees what the other one said too, and a chat picks up
where it left off after a restart.
"""
import datetime as dt
import os
import re

import tars_robot
import tars_transcript

LINE = re.compile(r"^(\d\d:\d\d:\d\d)  (\S+?)(?: \(([^)]*)\))?: (.*)$")
CONTEXT_LINES = 12


def parse(line):
    m = LINE.match(line)
    if not m:
        return None
    return {"time": m.group(1), "who": m.group(2), "label": m.group(3) or "", "text": m.group(4)}


def _secs(hms):
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s


def threads(rows):
    """Which chat each (robot, line) belongs to. A message to both is in both robots'
    transcripts: the second copy is "skip", so it counts once. Replies go in the chat of the last
    thing said to that robot; idle moments and events stay in his own."""
    names = {r["name"]: k for k, r in tars_robot.ROBOTS.items()}
    out, last, seen = [], {}, []           # seen: (seconds, text, key, index) of typed messages
    for i, (key, line) in enumerate(rows):
        it = parse(line)
        if not it:
            out.append(key)
            continue
        if it["who"] == "G":
            if it["label"] == "voice":
                t = "live"
            else:
                secs = _secs(it["time"])
                twin = next((j for (s_, tx, k, j) in seen
                             if tx == it["text"] and k != key and abs(secs - s_) <= 3), None)
                if twin is not None:          # the same words went to the other one too
                    out[twin] = "both"
                    for k in names.values():
                        last[k] = "both"
                    out.append("skip")
                    continue
                t = key
                seen = [x for x in seen if secs - x[0] <= 3] + [(secs, it["text"], key, i)]
            last[key] = t
            out.append(t)
        elif it["who"] in names and it["label"] not in ("idle moment", "overnight"):
            out.append(last.get(key, key))
        else:
            if it["who"] == "PC":
                last.pop(key, None)            # switched on, restarted: a fresh start
            out.append(key)
    return out


def _lines(key, day=None):
    p = (tars_transcript.path_for(day) if key == tars_robot.KEY else
         os.path.join(tars_robot.folder_of(key), "transcripts", f"{(day or dt.date.today()).isoformat()}.txt"))
    try:
        with open(p, encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def all_rows(day=None):
    """Today's lines from every robot, in time order, each tagged with whose transcript."""
    rows = []
    for o, key in enumerate([tars_robot.KEY] + [k for k in tars_robot.ROBOTS if k != tars_robot.KEY]):
        rows += [(ln[:8], o, i, key, ln) for i, ln in enumerate(_lines(key, day))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return [(key, ln) for _, _, _, key, ln in rows]


def label(thread):
    """How a chat is described to the robot who's in it."""
    me = tars_robot.NAME
    others = [r["name"] for k, r in tars_robot.ROBOTS.items() if k != tars_robot.KEY]
    if thread == "both":
        return f"the group chat with G, you and {' and '.join(others)}"
    if thread == "live":
        return (f"the live conversation (said out loud; {' and '.join(others)} may be in the room and "
                "answer things said to them)")
    if thread == tars_robot.KEY:
        return "your own chat with G (just the two of you)"
    return f"G's chat with {tars_robot.ROBOTS[thread]['name']}, not you"   # never asked to us


def context(thread, current=None, n=CONTEXT_LINES, rows=None):
    """The last lines of one chat, written for the robot in it, or "" if it's empty. `current`
    is the message being answered, left out so it isn't there twice."""
    rows = all_rows() if rows is None else rows
    tags = threads(rows)
    picked = []
    for (key, line), t in zip(rows, tags):
        if t != thread:
            continue
        it = parse(line)
        if not it or it["who"] == "PC" or it["text"] in ("…", "..."):
            continue
        picked.append(it)
    if picked and current and picked[-1]["who"] == "G" and picked[-1]["text"] == " ".join(current.split()):
        picked = picked[:-1]
    picked = picked[-n:]
    if not picked:
        return ""
    me = tars_robot.NAME

    def who(it):
        return "You" if it["who"] == me else it["who"]
    body = "\n".join(f"{it['time'][:5]} {who(it)}: {it['text']}" for it in picked)
    return f"[This is {label(thread)}. Its last lines today, oldest first:\n{body}]\n\n"
