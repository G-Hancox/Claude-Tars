"""TARS's memory: a notebook of facts and a diary of what happened, both his own.

Plain text files in your user folder on this PC (never uploaded to GitHub), so a new ZIP
download doesn't wipe them:
  %USERPROFILE%\\.claude_tars\\memory.md   the notebook: short facts worth knowing next time
  %USERPROFILE%\\.claude_tars\\diary.md    the diary: a line or two about each conversation and
                                           idle moment, in his own words
G can open either in Notepad to read, fix or delete anything. The same memory is used in
Claude mode and TARS mode.
"""
import datetime
import json
import datetime as dt
import os
import tars_robot  # noqa: E402
import shutil
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = tars_robot.DATA
PATH = os.environ.get("TARS_MEMORY_FILE", os.path.join(FOLDER, "memory.md"))
DIARY = os.environ.get("TARS_DIARY_FILE", os.path.join(FOLDER, "diary.md"))
OLD_PATH = os.path.join(HERE, "memory.md")   # where the notebook used to live
MAX_NOTE = 300
MAX_NOTES = 200
MAX_ENTRY = 700
MAX_ENTRIES = 5000
_lock = threading.Lock()

HEADER = ("# TARS's notes\n\n"
          "Things TARS has been told or decided to remember. Edit or delete lines freely.\n\n")


def _migrate(path):
    """Move an old brain/memory.md into the user folder the first time it's needed."""
    if path == PATH and not os.path.exists(path) and os.path.exists(OLD_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(OLD_PATH, path)


def _read(path=None):
    path = path or PATH
    _migrate(path)
    try:
        with open(path, encoding="utf-8") as f:
            return [line.rstrip("\n") for line in f if line.startswith("- ")]
    except FileNotFoundError:
        return []


def _write(notes, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(HEADER + "".join(n + "\n" for n in notes))
    os.replace(tmp, path)


def notes(path=None):
    """All notes, oldest first, without the leading '- '."""
    return [n[2:] for n in _read(path)]


def remember(text, path=None, today=None):
    text = " ".join(str(text).split())[:MAX_NOTE]
    if not text:
        raise ValueError("nothing to remember")
    date = (today or datetime.date.today()).isoformat()
    with _lock:
        current = _read(path)
        if any(n.endswith(text) for n in current):
            return "Already noted."
        current.append(f"- {date}: {text}")
        dropped = max(0, len(current) - MAX_NOTES)
        _write(current[dropped:], path)
    return "Noted." + (f" (Dropped the {dropped} oldest to make room.)" if dropped else "")


def forget(match, path=None):
    """Delete every note containing `match` (case-insensitive). Returns what was removed."""
    match = str(match).strip().lower()
    if len(match) < 3:
        raise ValueError("say a bit more about which note to forget")
    with _lock:
        current = _read(path)
        keep = [n for n in current if match not in n.lower()]
        gone = [n[2:] for n in current if match in n.lower()]
        if gone:
            _write(keep, path)
    return gone


# ---- the diary -----------------------------------------------------------------------------

DIARY_HEADER = ("# TARS's diary\n\n"
                "What happened, in his own words, a line or two at a time. Edit or delete freely.\n\n")


def _diary_lines(path=None):
    try:
        with open(path or DIARY, encoding="utf-8") as f:
            return [ln.rstrip("\n")[2:] for ln in f if ln.startswith("- ")]
    except FileNotFoundError:
        return []


def diary_add(entry, path=None, now=None):
    entry = " ".join(str(entry).split())
    if len(entry) > MAX_ENTRY:
        # too long: end at the last full sentence that fits, never mid-word
        cut = entry[:MAX_ENTRY]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        entry = cut[:end + 1] if end > MAX_ENTRY // 2 else cut.rsplit(" ", 1)[0] + "…"
    if not entry:
        raise ValueError("nothing to write")
    path = path or DIARY
    stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")
    with _lock:
        lines = _diary_lines(path) + [f"{stamp}: {entry}"]
        lines = lines[-MAX_ENTRIES:]
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(DIARY_HEADER + "".join(f"- {ln}\n" for ln in lines))
        os.replace(tmp, path)
    return "Written in your diary."


def diary_all(path=None):
    return _diary_lines(path)


def replace_all(new_notes, new_diary, notes_path=None, diary_path=None):
    """Swap in a tidied notebook and diary in one go (the nightly tidy, tars_dream.py)."""
    notes_path, diary_path = notes_path or PATH, diary_path or DIARY
    with _lock:
        _write(["- " + n for n in new_notes], notes_path)
        os.makedirs(os.path.dirname(diary_path) or ".", exist_ok=True)
        tmp = diary_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(DIARY_HEADER + "".join(f"- {ln}\n" for ln in new_diary))
        os.replace(tmp, diary_path)


def diary_recent(count=12, path=None):
    return _diary_lines(path)[-count:]


def diary_search(words="", last=20, path=None):
    """Diary entries containing all these words (any order, any case), newest last."""
    lines = _diary_lines(path)
    want = [w for w in str(words).lower().split() if w]
    if want:
        lines = [ln for ln in lines if all(w in ln.lower() for w in want)]
    return lines[-max(1, int(last)):]


# ---- what goes into each conversation -------------------------------------------------------

def _newest_within(lines, limit):
    out, size = [], 0
    for n in reversed(lines):
        size += len(n) + 3
        if size > limit:
            break
        out.append("- " + n)
    return list(reversed(out))


# ---- what he saw on his last looks: one line each, his words, so he can tell what changed ----
LOOKS_KEPT = 8


def _looks_path():
    return os.environ.get("TARS_LOOKS_FILE") or os.path.join(FOLDER, "looks.json")


def seen_add(note, now=None):
    note = " ".join(str(note or "").split())[:240]
    if not note:
        raise ValueError("Say what you saw, in a line.")
    now = now or dt.datetime.now()
    looks = looks_recent(LOOKS_KEPT - 1)
    looks.append({"t": now.isoformat(timespec="minutes"), "note": note})
    os.makedirs(os.path.dirname(_looks_path()), exist_ok=True)
    with open(_looks_path(), "w", encoding="utf-8") as f:
        json.dump(looks, f, indent=1)
    return "Noted what you saw. Next look, you can tell what's changed."


def looks_recent(n=4):
    try:
        with open(_looks_path(), encoding="utf-8") as f:
            looks = json.load(f)
        return looks[-n:] if isinstance(looks, list) else []
    except (OSError, ValueError):
        return []


def looks_for_prompt(n=4):
    looks = looks_recent(n)
    if not looks:
        return ""
    lines = []
    for x in looks:
        try:
            t = dt.datetime.fromisoformat(x["t"])
            lines.append(f"- {t:%a} {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}: {x['note']}")
        except (KeyError, ValueError, TypeError):
            pass
    return "\n\nWhat you saw on your last looks (your own notes, newest last):\n" + "\n".join(lines)


def for_prompt(path=None, limit=6000, diary_limit=2500):
    """Notes plus the latest diary entries, for the start of a conversation."""
    kept = _newest_within(notes(path), limit)
    text = ("Your notes from earlier conversations (oldest first):\n" + "\n".join(kept)
            if kept else "Your notes are empty so far.")
    if path is None:
        recent = _newest_within(diary_recent(40), diary_limit)
        if recent:
            text += ("\n\nYour latest diary entries (oldest first; read_diary() finds older ones):\n"
                     + "\n".join(recent))
        text += looks_for_prompt()
        import tars_lessons
        text += tars_lessons.for_prompt()
        import tars_self
        text += tars_self.for_prompt()
    return text


RULES = """
## What you already do on your own

You're more independent than a chat window, so know your own setup:
- **Power-on:** when G switches your body on, the PC brain (always running) connects, updates
  you, puts you in TARS mode, says hello and opens the chat window.
- **\"Hey TARS\":** a wake word on the Pi; G can talk to you hands-free.
- **Idle moments:** every so often (a random wait, 45 minutes to 3 hours, not at night, never
  when someone's using you, at most 8 a day) you wake on your own, look if you like, and say
  something, ask G something, show something, or nothing. Your choice. Dozing doesn't stop them.
- **Noticing changes:** every couple of minutes the Pi takes a tiny glance (nothing saved or
  sent) and compares it with the last one. If the view really changes, you get an idle moment
  early, told that something changed, so you can look and see what it was.
- **Your camera** is off until you look; look whenever you're curious. After a look, note what
  you saw in one line with seen(), so next time you can tell what's changed.
- **Sleep:** after 30 minutes unused you doze (screen dark, legs limp, camera off unless you
  take a picture); \"Hey TARS\" or any use wakes you. \"Go to sleep\" sends you off now.
- **Dreams:** around 3 AM the PC tidies your notebook and diary (the raw diary is archived).
- **Fillers:** short lines while you think; they're yours to change.
- **Off switch:** G can shut you down (voice, phone page, tray) and you can't stop him; good.

- **Sensors** (once G fits them): sensors() gives the floor distance just ahead, anything in
  front, and your tilt. The Pi refuses or stops forward moves at an edge, an obstacle or a
  fall, and says so if you've tipped over. Check sensors() before walking; until they're
  fitted it says so, and you judge edges from photos and stay well back.
- **Self-check:** diagnose() checks every part of you, body and PC: servo board, camera,
  speaker, microphone, wake word, screen, sensors, power supply, battery, Wi-Fi, temperature,
  storage, memory, Claude, speech-to-text, the chat window, idle moments. It says what's working,
  what isn't (and why, as far as can be told) and what isn't fitted yet. The PC also checks you
  every few minutes: when something newly breaks, or your battery drops past 30%, 15% or 5%,
  you're asked to say so in one line, in your own voice and settings. Known problems are listed
  in your instructions. If something seems off (a dark photo, no answer from a part), run
  diagnose() before guessing. The battery reading needs an INA260 sensor G hasn't fitted yet;
  until then a weak supply shows up as a power-supply problem.

## Your filler lines

While Claude is thinking, the voice program says a short line so there's no dead air
(\"Stand by.\", \"Taking a look.\"). Those lines are yours: fillers() lists them, add_filler()
adds one in your own words (short, under 60 characters; for TARS mode, your own dry lines,
not quotes from the film), drop_filler() retires one that's gone stale. Change them whenever
you like; a good spread keeps them from sounding the same every time.

## Your memory

This memory is yours, and it's the same in Claude mode and TARS mode: whoever you're being,
keep learning and keep writing it the same way. You have two kinds:

- A notebook of facts: remember(), recall(), forget().
- A diary of what happened, in your own words: diary() to write a line or two, read_diary()
  to look back (it can search). Write in it on your own when something happens that you'd want
  to remember the story of: what you did together, what you noticed, what you learned, how
  something turned out, what you want to follow up. Your latest entries are below.

Save to the notebook on your own, without being asked, when something is worth knowing next time:
- unfinished jobs and where you left off ("explored workshop and kitchen; hallway not yet")
- facts about the house and its layout, and hazards ("stairs by the kitchen")
- people and pets G introduces, and who's who, in the words G uses
- G's preferences about how you act or talk
- what you learn about the house over time from looking around: where things are, what's
  usually where, what changed
Don't save: passing chit-chat, things you merely saw on camera that could be private
(mail, screens, documents, people who haven't joined in), or anything someone asks you
not to keep. Never record sensitive personal details (health, money, and the like).
Keep notes short and current: when something changes, forget() the old note and
remember() the new one. Say a word like "Noted." when you save, so it's never secret.
If G asks what you remember, read the notes back; if he says forget something, do it.
"""
