"""Dreaming: once a night, TARS tidies his own memory, the way people sort theirs in sleep.

It runs on the PC (his memory lives here), so the body doesn't need to be on. Around 3 AM, if
anything new went into his notebook or diary since last time, he reads them back and writes a
tidier version: the last week's diary kept as it is, older days boiled down, duplicate or
out-of-date notes merged. Then one diary line saying what he tidied.

Nothing is really thrown away. Before every tidy:
  %USERPROFILE%\\.claude_tars\\diary-archive\\YYYY-MM.md   every raw diary line, forever
  %USERPROFILE%\\.claude_tars\\backups\\memory-YYYY-MM-DD.md  the notebook as it was (last 30)
If the PC was off at 3 AM, he catches up the next time the brain runs. If his tidy looks
wrong (lost too much, or came back garbled), the originals stay and it's logged.

Try one now:  python tars_start.py dream
"""
import datetime as dt
import json
import os
import re
import shutil

import tars_memory

DREAM_HOUR = 3            # tidy at or after 3 AM
KEEP_RAW_DAYS = 7         # the last week's diary stays word for word
MAX_LOSS = 0.5            # refuse a tidy that drops more than half the notes in one night
KEEP_BACKUPS = 30

PROMPT = """\
It's the middle of the night and you're asleep. This is your chance to tidy your own memory,
the way people sort theirs while they sleep. Below are your notebook (facts) and your diary
(what happened). Write a tidied version of both.

Notebook:
- Merge notes that say the same thing. Where a later note replaces an earlier one, keep
  only the current fact (but keep "used to" history if it matters).
- Keep everything about people and pets, the house and its layout, hazards, unfinished jobs
  and G's preferences, unless a newer note shows it's no longer true.
- Keep each note short and dated (YYYY-MM-DD: ...), using the date it was last true.

Diary:
- Entries from the last {keep} days (on or after {cutoff}) stay exactly as they are.
- Older entries: boil each day down to one line (YYYY-MM-DD: ...), and anything older than
  about a month down to one line per week (YYYY-MM-DD: week of ...). Keep what mattered:
  what you did together, what you learned, how things turned out, what's still open.
  Let go of what turned out not to matter.

Don't invent anything that isn't in your notes or diary. The raw diary is archived, so
nothing is lost for good.

Reply with exactly these three parts and nothing else:
NOTES:
- one note per line
DIARY:
- one entry per line, oldest first
TIDIED: one short line, in your own words, on what you tidied tonight

Your notebook now:
{notes}

Your diary now:
{diary}
"""


def _state_path():
    return os.path.join(tars_memory.FOLDER, "dream.json")


def _load_state():
    try:
        with open(_state_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(state):
    os.makedirs(tars_memory.FOLDER, exist_ok=True)
    with open(_state_path(), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def dream_night(now):
    """Which night's dream is due: the date of the most recent 3 AM that's passed."""
    day = now.date() if now.hour >= DREAM_HOUR else now.date() - dt.timedelta(days=1)
    return day.isoformat()


def _fingerprint():
    return {"notes": len(tars_memory.notes()), "diary": len(tars_memory.diary_all()),
            "last": (tars_memory.diary_all() or [""])[-1][:40],
            "last_note": (tars_memory.notes() or [""])[-1][:40]}


def parse(reply):
    """Split Claude's reply into (notes, diary, tidied) or raise ValueError."""
    m = re.search(r"NOTES:\s*\n(.*?)\n\s*DIARY:\s*\n(.*?)\n\s*TIDIED:\s*(.+)", reply or "", re.S)
    if not m:
        raise ValueError("the reply wasn't in the NOTES / DIARY / TIDIED format")

    def items(block):
        return [ln.strip()[2:].strip() for ln in block.splitlines() if ln.strip().startswith("- ")]
    notes, diary = items(m.group(1)), items(m.group(2))
    dated = re.compile(r"^\d{4}-\d\d-\d\d")
    if any(not dated.match(x) for x in notes + diary):
        raise ValueError("some lines had no date")
    return notes, diary, " ".join(m.group(3).split())


class Dreamer:
    def __init__(self, ask, now=dt.datetime.now, log=print):
        self.ask = ask            # ask(prompt) -> (reply, problem); one Claude call, no tools
        self.now = now
        self.log = log

    def due(self):
        """True if tonight's tidy hasn't run yet and there's something new to tidy."""
        state = _load_state()
        night = dream_night(self.now())
        if state.get("night") == night:
            return False
        if state.get("fingerprint") == _fingerprint():
            return False                     # nothing new since the last tidy
        return bool(tars_memory.notes() or tars_memory.diary_all())

    def tick(self, busy=False):
        """Called often by the always-running brain."""
        if busy:
            return None
        result = self.dream() if self.due() else None
        if self.now().hour < 6:               # then look back at how the day's talk went
            import tars_lessons
            try:
                tars_lessons.review(self.ask, self.now(), log=self.log)
            except Exception as e:  # noqa: BLE001 - a failed review mustn't stop the brain
                self.log(f"Lessons: review failed ({e!r})")
            try:                              # once a week: what he notices about his own choices
                import tars_inner
                tars_inner.notice_habits(self.ask, self.now(), log=self.log)
            except Exception as e:  # noqa: BLE001
                self.log(f"Habits: looking back failed ({e!r})")
            try:                              # a newly trained mind of his own: judge it tonight
                import tars_gaming
                import tars_mind
                if not tars_gaming.is_on():
                    tars_mind.judge_if_new(log=self.log)
            except Exception as e:  # noqa: BLE001
                self.log(f"Mind: judging failed ({e!r})")
        return result

    def archive(self):
        """Keep every raw diary line forever, by month, and a copy of the notebook."""
        folder = os.path.join(tars_memory.FOLDER, "diary-archive")
        os.makedirs(folder, exist_ok=True)
        state = _load_state()
        archived = set(state.get("archived_tail", []))
        new = [ln for ln in tars_memory.diary_all() if ln not in archived]
        for ln in new:
            month = ln[:7] if re.match(r"\d{4}-\d\d", ln) else "undated"
            with open(os.path.join(folder, f"{month}.md"), "a", encoding="utf-8") as f:
                f.write(f"- {ln}\n")
        backups = os.path.join(tars_memory.FOLDER, "backups")
        os.makedirs(backups, exist_ok=True)
        if os.path.exists(tars_memory.PATH):
            shutil.copy2(tars_memory.PATH, os.path.join(backups, f"memory-{self.now():%Y-%m-%d}.md"))
        for old in sorted(os.listdir(backups))[:-KEEP_BACKUPS]:
            os.remove(os.path.join(backups, old))

    def index_memory(self):
        """Give the day's new conversations their meaning vectors (search_memory), so tomorrow's
        searches don't have to. Skipped quietly without Ollama."""
        try:
            import tars_recall
            n = len(tars_recall.refresh())
            if n:
                self.log(f"Dream: long memory indexed ({n} pieces searchable by meaning).")
        except Exception as e:  # noqa: BLE001
            self.log(f"Dream: couldn't index the long memory ({e}).")

    def dream(self):
        """One night's tidy. Returns what he said he tidied, or None if it was left alone."""
        now = self.now()
        notes, diary = tars_memory.notes(), tars_memory.diary_all()
        self.archive()
        self.index_memory()
        cutoff = (now.date() - dt.timedelta(days=KEEP_RAW_DAYS)).isoformat()
        prompt = PROMPT.format(keep=KEEP_RAW_DAYS, cutoff=cutoff,
                               notes="\n".join(f"- {n}" for n in notes) or "(empty)",
                               diary="\n".join(f"- {d}" for d in diary) or "(empty)")
        reply, problem = self.ask(prompt)
        state = _load_state()
        state["archived_tail"] = diary[-500:]     # these are archived now
        if problem:
            self.log(f"Dream: Claude call failed ({problem}); memory left as it was.")
            _save_state(state)
            return None
        try:
            new_notes, new_diary, tidied = parse(reply)
            if notes and len(new_notes) < len(notes) * (1 - MAX_LOSS):
                raise ValueError(f"it would drop {len(notes) - len(new_notes)} of {len(notes)} notes")
            recent = [d for d in diary if d[:10] >= cutoff]
            missing = [d for d in recent if d not in new_diary]
            if missing:
                raise ValueError(f"{len(missing)} of the last week's entries were changed or dropped")
        except ValueError as e:
            self.log(f"Dream: didn't use tonight's tidy ({e}); memory left as it was.")
            state["night"] = dream_night(now)     # don't retry all night
            state["fingerprint"] = _fingerprint()
            _save_state(state)
            return None
        tars_memory.replace_all(new_notes, new_diary)
        tars_memory.diary_add(f"Tidied my memory overnight: {tidied}")
        state["night"] = dream_night(now)
        state["archived_tail"] = state["archived_tail"] + [tars_memory.diary_all()[-1]]
        state["fingerprint"] = _fingerprint()
        _save_state(state)
        self.log(f"Dream: {tidied} ({len(notes)}->{len(new_notes)} notes, "
                 f"{len(diary)}->{len(new_diary)} diary lines)")
        return tidied
