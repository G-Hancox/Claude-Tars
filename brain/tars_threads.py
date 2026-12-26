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


TWIN_S = 90          # the same words to both robots: the second copy lands within this


def threads(rows):
    """Which chat each (robot, line) belongs to. What a person says carries its chat in its
    label: "voice" is live, "group" is the Both chat, anything else typed is that robot's own.
    Words that went to both robots are in both transcripts: the second copy is "skip", so it
    shows once. Replies go in the chat of the last thing said to that robot; idle moments and
    events stay in his own."""
    names = {r["name"]: k for k, r in tars_robot.ROBOTS.items()}
    out, last, seen = [], {}, []           # seen: (seconds, text, chat, key, index)
    for i, (key, line) in enumerate(rows):
        it = parse(line)
        if not it:
            out.append(key)
            continue
        if it["who"] not in names and it["who"] != "PC":          # G, or someone else talking
            t = {"voice": "live", "group": "both"}.get(it["label"], key)
            last[key] = t
            if t in ("live", "both"):
                secs = _secs(it["time"])
                seen = [x for x in seen if secs - x[0] <= TWIN_S]
                if any(tx == it["text"] and c == t and k != key for (_, tx, c, k, _) in seen):
                    out.append("skip")                            # already shown from the other one
                    continue
                seen.append((secs, it["text"], t, key, i))
            out.append(t)
        elif it["who"] in names and it["label"] == "group" and names[it["who"]] == key:
            last[key] = "both"                 # he started something in the group chat himself
            out.append("both")
        elif it["who"] in names and it["label"] == "group" and names[it["who"]] != key:
            last[key] = "both"                 # the other robot's line, passed to this one: a copy
            out.append("skip")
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


WHO = {"tars": "the deadpan, sarcastic one", "case": "the quiet, earnest one"}


def who_is_who():
    """So each robot knows who's talking in a shared chat."""
    me = tars_robot.NAME
    others = [k for k in tars_robot.ROBOTS if k != tars_robot.KEY]
    o = "; ".join(f"{tars_robot.ROBOTS[k]['name']} is the other robot ({WHO.get(k, 'a crewmate')}), "
                  f"with his own mind and memory" for k in others)
    names = " or ".join(tars_robot.ROBOTS[k]["name"] for k in others)
    return (f"Who's who: G is Gabe, who built you both. You are {me}. {o}. In the lines below, "
            f"\"You:\" is you, \"G:\" is G, and a line starting {names} is that robot talking, not "
            f"you. Speak only as yourself: never answer for {names} or write their lines. If G "
            f"spoke to {names} by name, leave it to them.")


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
        if not it or it["who"] == "PC" or it["text"] in ("…", "...") or it["label"] == "filler":
            continue                     # fillers are dead-air cover, not things anyone said
        picked.append(it)
    if current and tars_transcript.from_builder(current) is not None:
        current = tars_transcript.from_builder(current)
    if picked and current and picked[-1]["who"] in ("G", "Claude") and picked[-1]["text"] == " ".join(current.split()):
        picked = picked[:-1]
    picked = picked[-n:]
    if not picked:
        return f"[This is {label(thread)}. {who_is_who()}]\n\n" if thread in ("both", "live") else ""
    me = tars_robot.NAME

    def who(it):
        return "You" if it["who"] == me else it["who"]
    body = "\n".join(f"{it['time'][:5]} {who(it)}: {it['text']}" for it in picked)
    shared = thread in ("both", "live")
    return (f"[This is {label(thread)}. " + (who_is_who() + " " if shared else "")
            + f"Its last lines today, oldest first:\n{body}]\n\n")


ELSEWHERE_LINES = 4


def elsewhere(current, n=ELSEWHERE_LINES, rows=None):
    """What he remembers from his other chats today, so one chat knows what was said in
    another, like a person in several group chats. Only chats he's in: his own, Both and Live.
    Another robot's private chat with G is never shown to him."""
    rows = all_rows() if rows is None else rows
    tags = threads(rows)
    mine = [c for c in (tars_robot.KEY, "both", "live") if c != current]
    me = tars_robot.NAME
    parts = []
    for chat in mine:
        picked = []
        for (key, line), t in zip(rows, tags):
            it = parse(line)
            if t == chat and it and it["who"] != "PC" and it["text"] not in ("…", "...") and it["label"] != "filler":
                picked.append(it)
        if not picked:
            continue
        name = {"both": "the group chat", "live": "out loud (Live)"}.get(chat, "your own chat with G")
        body = "\n".join(f"  {it['time'][:5]} {'You' if it['who'] == me else it['who']}: {it['text']}"
                         for it in picked[-n:])
        parts.append(f"In {name}:\n{body}")
    if not parts:
        return ""
    return ("[Earlier today in your other chats (you were there and remember it; bring it up only "
            "if it helps):\n" + "\n".join(parts) + "]\n\n")


def post_group(text, picture=None):
    """This robot starts (or adds to) the group chat by himself: the line goes in his own
    transcript as a group message, and to the other robot, who can answer as usual."""
    import tars_chat_app as chat_app
    text = " ".join(str(text or "").split())[:1000]
    if not text:
        raise ValueError("Nothing to say.")
    others = [k for k in tars_robot.ROBOTS if k != tars_robot.KEY and chat_app.sibling_on(k)]
    if not others:
        raise ValueError("The other robot's brain isn't running, so there's no group chat right now.")
    tars_transcript.write(tars_robot.NAME, text + (" [sent a picture]" if picture else ""), "group")
    sent = []
    for key in others:
        note = (f"{tars_robot.NAME} started this in the group chat; G may be reading. Reply to "
                f"{tars_robot.NAME} if you want to, or reply NOTHING.")
        if picture:
            import tars_shared
            tars_shared.send(key, picture, text)
            note += (f" {tars_robot.NAME} sent you a picture from his camera with it: look at it "
                     "with shared_picture() before you answer.")
        try:
            chat_app._local_json(chat_app.sibling_port(key), "/api/send", timeout=15, body={
                "text": text, "chat": "both", "via": "group", "who": tars_robot.NAME, "turn": 1,
                "note": note})
            sent.append(tars_robot.ROBOTS[key]["name"])
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Couldn't reach {tars_robot.ROBOTS[key]['name']}: {e}") from None
    return f"Sent to {', '.join(sent)} in the group chat."
