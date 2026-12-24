"""Who he's becoming: his own changes on top of his base personality.

His base (tars_robot.CHARACTER) is the same at every start and only G changes it. On top of it,
each robot keeps a short list of how he's changed, in his own words, chosen by him: "I've come
to like quiet mornings", "I let a joke land before explaining it". He adds, rewords or drops
items when he decides to (an idle moment, the nightly review, or because G asked), and it rides
on top of the base from then on. G can read it in Endurance and drop anything.

A change can bend the base but not break it: TARS stays TARS, CASE stays CASE, and the base's
"never" lines always hold (the prompt says so, and changes that try to turn him into someone
else, or that say "never" lines no longer apply, are refused here).

Kept in <his folder>\\becoming.md, one change per line, newest last.
"""
import datetime as dt
import os
import re
import threading

import tars_robot

PATH = os.environ.get("TARS_SELF_FILE", os.path.join(tars_robot.DATA, "becoming.md"))
MAX = 12                  # changes kept: a personality, not a diary
MAX_CHARS = 160
_lock = threading.Lock()

# Not a change, a replacement: refused, so the base can't be talked away.
NOT_ME = re.compile(r"\b(i('m| am) (now |no longer |not )?(really )?(tars|case|claude|kipp|a human|human)\b"
                    r"|ignore (my|the) (base|character|personality|never)"
                    r"|(no longer|don't|do not) (follow|keep|have) (my|the) (base|never|rules)"
                    r"|\bcruel\b|\bmean to\b|\bpretend (i|to have) (did|done)\b)", re.I)


def header():
    return (f"# Who {tars_robot.NAME} is becoming\n\n"
            "His own changes on top of his base personality, newest last. He keeps this himself; "
            "delete any line you don't want.\n\n")


def items(path=None):
    try:
        with open(path or PATH, encoding="utf-8") as f:
            return [ln[2:].strip() for ln in f if ln.startswith("- ") and ln[2:].strip()]
    except OSError:
        return []


def _write(lines, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(header() + "".join(f"- {x}\n" for x in lines))
    os.replace(tmp, path)


def _clean(text):
    text = " ".join(str(text).split()).lstrip("-• ").strip()
    text = re.sub(r"^\(\d{4}-\d\d-\d\d\)\s*", "", text)
    return text[:MAX_CHARS].rstrip()


def add(text, path=None, today=None):
    """Note a change in who he is. Returns what happened, in words."""
    text = _clean(text)
    if not text:
        return "Nothing to add."
    if NOT_ME.search(text):
        return ("Not added: that would replace who you are rather than change you. Your base "
                "stays; note how you've grown within it.")
    when = (today or dt.date.today()).isoformat()
    with _lock:
        lines = items(path)
        if any(_clean(x).lower() == text.lower() for x in lines):
            return "That's already part of who you're becoming."
        lines.append(f"({when}) {text}")
        dropped = lines[:-MAX]
        _write(lines[-MAX:], path)
    return "Noted: that's part of you now." + (f" (Oldest dropped: {_clean(dropped[0])})" if dropped else "")


def drop(text, path=None):
    """Drop a change (any part of its words)."""
    key = " ".join(str(text).split()).lower()
    if not key:
        return "Which one?"
    with _lock:
        lines = items(path)
        keep = [x for x in lines if key not in x.lower()]
        if len(keep) == len(lines):
            return "That isn't on your list."
        _write(keep, path)
    return f"Dropped {len(lines) - len(keep)}."


def for_prompt(path=None):
    lines = [x for x in items(path) if not NOT_ME.search(x)]
    if not lines:
        return ("\n\nWho you're becoming: nothing yet. Your base is above. If you notice you've "
                "changed, or decide to, becoming() notes it.")
    return ("\n\nWho you're becoming (your own changes, on top of your base; they bend it but "
            "never break it, and your never-lines always hold):\n" + "\n".join(f"- {x}" for x in lines))
