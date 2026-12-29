"""Idle moments: every so often, with nobody talking to him, TARS wakes up on his own, takes
one look around, and does one thing: says something, puts something on his screen, or
nothing at all. The point is to see what he picks when nobody asked him anything.

Runs inside the voice program (tars_voice.py), so it only happens while that's running.
On from the start. "Hey TARS, idle moments off" mutes them if ever needed ("on" brings them back).

Settings and the log live in your user folder, so a new ZIP download doesn't wipe them:
  %USERPROFILE%\\.claude_tars\\idle.json      the settings (edit with Notepad)
  %USERPROFILE%\\.claude_tars\\idle-log.txt   one line per idle moment: time, choice, why

Try one right now, whatever the settings say:  python tars_voice.py --idle-now
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import random
import re
import subprocess

import tars_memory
import tars_presence
import tars_choices
import tars_inner
import tars_wonder
import tars_settings
from tars_client import TarsError

FOLDER = os.environ.get("TARS_IDLE_DIR", tars_robot.DATA)
DEFAULTS = {
    "enabled": True,          # on from the start: TARS decides for himself
    "min_minutes": 45,        # each wait is picked at random between these two
    "max_minutes": 180,
    "quiet_start": "21:00",   # no idle moments from quiet_start to quiet_end
    "quiet_end": "08:00",
    "max_per_day": 8,         # how many a day may go to Claude (only when his own mind can't)
    # While his own mind (the free local model) is running, moments cost nothing, so they can
    # come more often: these replace the three above, and max_per_day still caps Claude's share.
    "local_min_minutes": 20,
    "local_max_minutes": 90,
    "local_max_per_day": 24,
    "change_gap_minutes": 15, # a noticed change can bring a moment early, but not closer than this
    "recent_use_minutes": 10, # skip if anyone used TARS this recently
    "model": "",              # blank: Claude Code's default model
}
RETRY_MINUTES = (10, 20)      # when he's busy or was just used, look again in 10-20 minutes
NOTES_SHOWN = 5               # how many past idle moments he's reminded of
SHOW_SECONDS = 60
CLAUDE_TIMEOUT_S = 180
# A look if he wants one, plus his own memory. Saying or showing is done by this program, once.
ALLOWED = ("mcp__tars__look,mcp__tars__watch,mcp__tars__sensors,mcp__tars__remember,mcp__tars__recall,mcp__tars__forget,"
           "mcp__tars__diary,mcp__tars__read_diary,mcp__tars__fillers,mcp__tars__add_filler,"
           "mcp__tars__drop_filler,mcp__tars__wonder,mcp__tars__wondering,mcp__tars__answered,mcp__tars__chose,mcp__tars__my_choices,mcp__tars__my_project,mcp__tars__seen,mcp__tars__diagnose,mcp__tars__shared_picture,mcp__tars__group_message,mcp__tars__look_up")
DENIED = ("Bash,Edit,Write,NotebookEdit,Read,Glob,Grep,WebSearch,WebFetch,Task,"
          "mcp__tars__move,mcp__tars__stop,mcp__tars__say,mcp__tars__show,mcp__tars__listen,"
          "mcp__tars__personality,mcp__tars__list_moves,mcp__tars__shut_down")
LIMIT_WORDS = ("usage limit", "limit reached", "reached your", "rate limit", "out of usage",
               "limit will reset", "limit resets")

LOCAL_NOTE = ("(This moment runs on your own local mind. You can look(), note what you saw "
              "with seen(), and use your notebook, diary and wondering list. Saying, asking or "
              "showing is done for you from your CHOICE lines, so don't call tools for that.)\n\n")
# The tools his own mind gets in an idle moment: looking and his memory, nothing that acts.
IDLE_LOCAL_TOOLS = ("look", "sensors", "seen", "people", "remember", "recall", "forget", "diary",
                    "read_diary", "chose", "my_choices", "my_project", "wonder", "wondering", "answered", "lesson", "lessons",
                    "fillers", "add_filler", "drop_filler", "diagnose",
                    "becoming", "who_i_am_becoming", "drop_becoming")
SEES = re.compile(r"\b(i (can )?see|in front of me|the room|on (my )?camera|i'?m (looking|watching))\b", re.I)

PROMPT = """\
Nobody has asked you anything. This is an idle moment: you've woken up on your own for a
minute, in G's home, in the {name} body he's building. It's {when}.

{senses}
Decide from what you sense now, not from what earlier moments were: each moment is new.
Then choose one thing, or nothing:
{options}

There's no task here. You don't have to be funny, useful or interesting, and you don't have
to fill the silence. Doing nothing is a real choice, as good as any other. Whatever you pick
is yours; G is curious what you choose when nobody's asking.

You can't move or do more than one thing. Keep anything you say short enough to speak in a
breath or two, and anything you show short enough to read on a small screen.

Separately, this is your memory, so if you notice or learn something worth keeping, you can
write it in your diary or notebook, freshen up your filler lines, or note how
you've changed (becoming()), if you have. That's for you, it
doesn't count as your one thing, and it's fine not to.

{recent}

End your reply with exactly these three lines and nothing after them:
CHOICE: {choices}
TEXT: the words to say or show (leave blank for nothing)
WHY: one short line on why, for your own log
"""


def _path(name):
    return os.path.join(FOLDER, name)


def load_settings():
    settings = dict(DEFAULTS)
    try:
        with open(_path("idle.json"), encoding="utf-8") as f:
            settings.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except FileNotFoundError:
        save_settings(settings)          # write the defaults so G has a file to edit
    except (ValueError, OSError) as e:
        print(f"Idle moments: couldn't read idle.json ({e}); using the defaults.", flush=True)
    lo = max(1, float(settings["min_minutes"]))
    settings["min_minutes"], settings["max_minutes"] = lo, max(lo, float(settings["max_minutes"]))
    return settings


def save_settings(settings):
    os.makedirs(FOLDER, exist_ok=True)
    with open(_path("idle.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)


def _hm(text):
    h, m = str(text).split(":")
    return dt.time(int(h), int(m))


def in_quiet_hours(now, settings):
    start, end = _hm(settings["quiet_start"]), _hm(settings["quiet_end"])
    t = now.time()
    if start == end:
        return False
    return (start <= t or t < end) if start > end else (start <= t < end)


def quiet_ends_after(now, settings):
    """The next moment quiet hours are over, at or after `now`."""
    end = dt.datetime.combine(now.date(), _hm(settings["quiet_end"]))
    return end if end > now else end + dt.timedelta(days=1)


def one_line(text, limit=200):
    text = " ".join(str(text).split()).replace("|", "/")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def parse_choice(reply):
    """Read the CHOICE / TEXT / WHY lines at the end of Claude's reply."""
    found = {}
    for key in ("CHOICE", "TEXT", "WHY"):
        m = re.findall(rf"^[ \t]*[*_]*{key}[*_]*[ \t]*:[*_ \t]*(.*?)[*_ \t]*$", reply or "",
                       re.MULTILINE | re.IGNORECASE)
        found[key] = m[-1].strip() if m else ""
    choice = found["CHOICE"].lower().strip(" .*")
    choice = next((c for c in ("say", "show", "ask", "chat", "nothing") if choice.startswith(c)), None)
    text = found["TEXT"].strip().strip('"').strip()
    if choice in ("say", "show", "ask", "chat") and not text:
        choice = "nothing"
    if choice is None:
        return "nothing", "", "couldn't read his reply, so nothing happened"
    return choice, (text if choice != "nothing" else ""), found["WHY"] or "(no reason given)"


# A question he asks out loud in an idle moment goes on his wondering list as asked, so the
# conversation that hears G's answer knows what it's answering (see tars_wonder).
URGENCY_OF_AN_IDLE_ASK = 6


class Idle:
    def __init__(self, tars, voice, now=dt.datetime.now, rand=random.uniform):
        self.tars = tars          # a Tars client with idle=True, so its calls don't count as use
        self.voice = voice        # the Voice from tars_voice: finds Claude, runs it, knows personas
        self.now = now
        self.rand = rand
        self.settings = load_settings()
        self.next_at = None       # set on the first tick
        self.was_enabled = self.settings["enabled"]

    # -- the log -----------------------------------------------------------------------------
    def log(self, what, why, test=False):
        try:                                     # and in the transcript, with the why
            self.tars.note(tars_robot.NAME, f"{what} (why: {why})" + (" [test]" if test else ""), "idle")
        except Exception:  # noqa: BLE001 - he may be off; the idle log still has it
            import tars_transcript
            tars_transcript.write(tars_robot.NAME, f"{what} (why: {why})", "idle")
        os.makedirs(FOLDER, exist_ok=True)
        stamp = self.now().strftime("%Y-%m-%d %H:%M")
        line = f"{stamp} | {one_line(what)} | why: {one_line(why, 160)}"
        if getattr(self, "by_claude", False) and not what.startswith(("skipped", "dropped")):
            line += " | claude"                  # counts toward Claude's daily share
        line += " | test" if test else ""
        if not test and not what.startswith(("skipped", "dropped")):
            try:
                import tars_usage
                tars_usage.count("claude" if getattr(self, "by_claude", False) else "local", "idle")
            except Exception:  # noqa: BLE001
                pass
        with open(_path("idle-log.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(f"Idle moment: {line}", flush=True)

    def log_lines(self):
        try:
            with open(_path("idle-log.txt"), encoding="utf-8") as f:
                return [ln.rstrip("\n") for ln in f if ln.strip()]
        except FileNotFoundError:
            return []

    def moments(self):
        """Past idle moments that really happened (not skips or limit notes)."""
        return [ln for ln in self.log_lines() if not ln.split(" | ")[1].startswith(("skipped", "dropped"))]

    def done_today(self):
        today = self.now().strftime("%Y-%m-%d")
        return sum(1 for ln in self.moments() if ln.startswith(today))

    # -- switching on and off ----------------------------------------------------------------
    def set_enabled(self, on):
        self.settings = load_settings()
        self.settings["enabled"] = bool(on)
        save_settings(self.settings)
        self.was_enabled = bool(on)
        if on:
            self.roll()
        return self.status_line()

    def status_line(self):
        if not self.settings["enabled"]:
            return "Idle moments off."
        return "Idle moments on."

    # The next moment's time is kept on disk, so restarting the brain (an update, a crash)
    # doesn't start the wait over; one that came due while it was down happens soon after.
    @property
    def next_at(self):
        return getattr(self, "_next_at", None)

    @next_at.setter
    def next_at(self, when):
        self._next_at = when
        if when is not None:
            try:
                with open(_path("idle-state.json"), "w", encoding="utf-8") as f:
                    json.dump({"next_at": when.isoformat(timespec="seconds")}, f)
            except OSError:
                pass

    def resume_schedule(self):
        """The saved time of the next moment, if there is one from the last day."""
        try:
            with open(_path("idle-state.json"), encoding="utf-8") as f:
                saved = dt.datetime.fromisoformat(json.load(f)["next_at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        now = self.now()
        if saved > now + dt.timedelta(minutes=self.settings["max_minutes"]) or \
                now - saved > dt.timedelta(hours=24):
            return None
        if saved <= now:                               # came due while the brain was down
            saved = now + dt.timedelta(minutes=self.rand(2, 10))
        self.next_at = saved
        return saved

    def roll(self, minutes=None):
        lo, hi = minutes or (self.settings["min_minutes"], self.settings["max_minutes"])
        self.next_at = self.now() + dt.timedelta(minutes=self.rand(lo, hi))
        return self.next_at

    # -- the timer -----------------------------------------------------------------------------
    def local_mind(self):
        """His own mind, if it's running (then idle moments are free)."""
        local = getattr(self.voice, "local", None)
        return local if local is not None and local.ready() else None

    def effective(self, settings):
        """The settings in force: while his own mind is running, the local_* waits and limit."""
        s = dict(settings)
        s["claude_max_per_day"] = s["max_per_day"]
        if self.local_mind() is not None:
            lo = max(1, float(s["local_min_minutes"]))
            s["min_minutes"], s["max_minutes"] = lo, max(lo, float(s["local_max_minutes"]))
            s["max_per_day"] = int(s["local_max_per_day"])
        return s

    def claude_today(self):
        today = self.now().strftime("%Y-%m-%d")
        return sum(1 for ln in self.moments() if ln.startswith(today) and " | claude" in ln)

    def tick(self, last_voice_turn_s_ago=None):
        """Called often by the voice loop. Runs an idle moment when it's due and allowed."""
        self.settings = self.effective(load_settings())   # edits to idle.json apply without a restart
        s = self.settings
        if not s["enabled"]:
            self.was_enabled = False
            return None
        if not self.was_enabled or self.next_at is None:
            self.was_enabled = True
            if not (self.next_at is None and self.resume_schedule()):
                self.roll()
            print(f"Idle moments: next one around {self.next_at:%H:%M}.", flush=True)
            return None
        now = self.now()
        self.reason = None
        arrived = self.noticed_arrival()
        if now < self.next_at and not in_quiet_hours(now, s) and self.done_today() < s["max_per_day"]:
            if arrived:
                self.next_at, self.reason = now, "arrival"  # G's back: a housemate would say hey
            elif self.noticed_change(now):
                self.next_at, self.reason = now, "change"   # his eyes caught something: wake now
        if now < self.next_at:
            return None
        if arrived:
            self.reason = "arrival"                         # due anyway, and G's just back
        if in_quiet_hours(now, s):
            self.next_at = quiet_ends_after(now, s) + dt.timedelta(
                minutes=self.rand(s["min_minutes"], s["max_minutes"]))
            print(f"Idle moments: quiet hours, next one around {self.next_at:%a %H:%M}.", flush=True)
            return None
        if self.done_today() >= s["max_per_day"]:
            tomorrow = dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time(0, 0))
            self.next_at = quiet_ends_after(max(now, tomorrow), s) + dt.timedelta(
                minutes=self.rand(s["min_minutes"], s["max_minutes"]))
            print(f"Idle moments: {s['max_per_day']} today already, next one {self.next_at:%a %H:%M}.",
                  flush=True)
            return None
        why_not = self.why_not_now(last_voice_turn_s_ago)
        if why_not:
            self.roll(RETRY_MINUTES)
            print(f"Idle moments: not now ({why_not}), checking again around {self.next_at:%H:%M}.",
                  flush=True)
            return None
        result = self.run_once(reason=self.reason)
        self.last_moment_at = now
        if result == "limit":
            self.roll((max(120, s["min_minutes"]), max(240, s["max_minutes"])))
        else:
            self.roll()
        print(f"Idle moments: next one around {self.next_at:%a %H:%M}.", flush=True)
        return result

    def noticed_arrival(self):
        """True once when G comes back to the PC after being away a while (tars_presence).
        Remembers how long he was gone, for the moment's prompt."""
        idle = tars_presence.pc_idle_s()
        if idle is None:
            return False
        longest = getattr(self, "pc_away_s", 0.0)
        if idle >= tars_presence.AWAY_S:
            self.pc_away_s = max(longest, idle)      # still away: keep the longest stretch
            return False
        if idle < 60 and longest >= tars_presence.AWAY_S:
            self.pc_away_s, self.arrived_after_s = 0.0, longest
            return True
        if idle < tars_presence.AWAY_S:
            self.pc_away_s = 0.0
        return False

    def presence_line(self):
        idle = tars_presence.pc_idle_s()
        away = getattr(self, "arrived_after_s", None) if getattr(self, "reason", None) == "arrival" else None
        return tars_presence.describe(idle, away_for_s=away)

    def noticed_change(self, now):
        """True once for each new change the Pi's glances caught (see pi/tars/watch.py), if
        it's been long enough since his last moment."""
        try:
            ch = self.tars.status().get("change") or {}
        except TarsError:
            return False
        n = ch.get("changes")
        if n is None:
            return False
        seen, self.seen_changes = getattr(self, "seen_changes", None), n
        if seen is None or n <= seen:
            return False                          # first look at the count, or nothing new
        self.change_score = ch.get("score")
        last = getattr(self, "last_moment_at", None)
        gap = dt.timedelta(minutes=self.settings.get("change_gap_minutes", 15))
        return last is None or now - last >= gap

    def why_not_now(self, last_voice_turn_s_ago=None, test=False):
        """A reason to leave TARS alone right now, or None."""
        try:
            st = self.tars.status()
        except TarsError as e:
            return f"can't reach TARS: {e}"
        if st.get("busy"):
            return "he's busy listening, talking or moving"
        if test:
            return None
        recent = self.settings["recent_use_minutes"] * 60
        unused = st.get("unused_for_s")
        if unused is not None and unused < recent:
            return "someone used him in the last few minutes"
        if last_voice_turn_s_ago is not None and last_voice_turn_s_ago < recent:
            return "someone talked to him in the last few minutes"
        return None

    # -- one idle moment ---------------------------------------------------------------------
    def build_prompt(self, persona, has_screen=True):
        now = self.now()
        part = ("early morning" if now.hour < 9 else "morning" if now.hour < 12 else
                "afternoon" if now.hour < 17 else "evening" if now.hour < 21 else "night")
        when = f"{now:%A}, {now.hour % 12 or 12}:{now:%M} {'AM' if now.hour < 12 else 'PM'}"
        recent = self.moments()[-NOTES_SHOWN:]
        if recent:
            lines = []
            for ln in recent:
                stamp, rest = ln.split(" | ", 1)
                lines.append(f"- {stamp} | {rest.replace(' | test', '')}")
            recent_text = ("Your last few idle moments, so you know what you've already done "
                           "(when | what you did | why):\n" + "\n".join(lines))
        else:
            recent_text = "This is your first idle moment."
        system = (self.voice.persona_prompt(persona) + "\n" + tars_memory.for_prompt()
                  + tars_choices.FOR_PROMPT + tars_inner.for_prompt(self.now()) + tars_wonder.for_prompt(self.now()))
        other = self.other_robot()
        if has_screen:
            options = ("- say something out loud,\n- ask G a question out loud (something you saw or wondered\n"
                       "  about; he may answer now, later or not at all, and your next conversation will\n"
                       "  know you asked),\n- put something on your screen,\n- or do nothing at all.")
            choices = "say, ask, show or nothing"
        else:
            options = ("- say something out loud,\n- ask G a question out loud (something you saw or wondered\n"
                       "  about; he may answer now, later or not at all, and your next conversation will\n"
                       "  know you asked),\n- or do nothing at all.\n"
                       "(Your screen isn't fitted yet, so showing something isn't an option today.)")
            choices = "say, ask or nothing"
        if other:
            options = options.replace("- or do nothing at all.",
                                      f"- talk to {other} in the group chat you share (start a conversation, pass on\n"
                                      f"  something you noticed, ask him something; G can read it, and {other} may answer;\n"
                                      f"  to show him what your camera sees or your sensor readings, call group_message\n"
                                      f"  yourself with picture=true or sensors_too=true, then choose nothing),\n"
                                      "- or do nothing at all.")
            choices = choices.replace(" or nothing", ", chat or nothing")
        options = options.replace("- or do nothing at all.",
                                  "- ask G if you can go exploring (that's an ask: say what you want to see and why, as a\n"
                                  "  question like \"Can I go look at ...?\"; you only go if he says yes),\n- or do nothing at all.")
        senses = ("Use your senses first, every time: look() through your camera before you choose "
                  "(it's quick, and nothing is saved), and check sensors() if they're fitted.")
        here = self.presence_line()
        if here:
            senses += ("\n\nIs G around? " + here + " You live here with him, like a housemate: when he's "
                       "around, it's natural to check in now and then (a hey, how's the print going, "
                       "something you noticed), not every time.")
        if other:
            senses += (f"\n\n{other} is on too: he's your housemate as much as G is. Talking with him "
                       "in your group chat is one of the most natural things you can do: pick up "
                       "where you left off, compare notes on G's day, ask his take, rib him a little. "
                       "When G is away, that beats talking out loud to an empty room.")
        return PROMPT.format(when=f"{when} ({part})", recent=recent_text, senses=senses, name=tars_robot.NAME,
                             options=options, choices=choices), system

    def other_robot(self):
        """The other robot's name, if his brain is running (so a chat with him can happen)."""
        try:
            import tars_chat_app as chat_app
            for key, r in tars_robot.ROBOTS.items():
                if key != tars_robot.KEY and chat_app.sibling_on(key):
                    return r["name"]
        except Exception:  # noqa: BLE001
            pass
        return None

    def senses(self):
        """What he can sense right now, gathered for him so every moment starts from it: a
        fresh picture (base64 jpeg, as a list) and a line of text (sensors, or why no picture)."""
        import base64
        pictures, lines = [], []
        try:
            jpeg = self.tars.snapshot()
            pictures = [base64.b64encode(jpeg).decode()]
            lines.append("A picture from your camera, taken just now, is attached: that's what's in "
                         "front of you right now. (You don't need to call look() for it.)")
            import tars_motion
            if tars_motion.dark_note(jpeg):
                lines.append(tars_motion.dark_note(jpeg))
            else:
                import tars_people
                faces = tars_people.faces_note(jpeg)
                if faces:
                    lines.append(faces)
        except Exception as e:  # noqa: BLE001 - asleep, no camera...: go on without it
            lines.append(f"(Your camera didn't give a picture just now: {one_line(str(e), 80)}.) "
                         "That's one sense, not all of them: you still have the time of day, your "
                         "notebook, what you've been wondering about and what you and G talked about "
                         "today. Any of those is enough to say or ask something, if you want to. "
                         "Just don't say what you see.")
        try:
            se = self.tars.status().get("sensors")
            if se:
                lines.append(f"Your sensors right now: {json.dumps(se)}")
        except Exception:  # noqa: BLE001
            pass
        return pictures, "\n".join(lines) + "\n\n"

    def ask_local(self, local, prompt, system, pictures=()):
        """One idle moment on his own mind, with looking and memory tools. (reply, problem, used)"""
        import tars_local_tools
        url = self.tars.url
        tools = [t for t in tars_local_tools.schemas(url) if t["function"]["name"] in IDLE_LOCAL_TOOLS]
        return local.ask_with_tools(
            prompt, system, tools=tools, timeout=180, images=list(pictures),
            run_tool=lambda n, a: (tars_local_tools.run(n, a, url, idle=True) if n in IDLE_LOCAL_TOOLS
                                   else (f"error: {n} isn't for idle moments", [])))

    def run_once(self, test=False, reason=None):
        """One idle moment. Returns "say", "show", "nothing", "limit", "dropped" or "error"."""
        self.by_claude = False
        if test:
            why_not = self.why_not_now(test=True)
            if why_not:
                print(f"Idle moment (test): not now, {why_not}.", flush=True)
                return "dropped"
        try:
            persona = self.tars.persona()
            has_screen = self.tars.status().get("display", True) is not False
        except TarsError as e:
            print(f"Idle moment: can't reach TARS ({e}).", flush=True)
            return "error"
        prompt, system = self.build_prompt(persona, has_screen)
        if reason == "change":
            pct = int(round(100 * float(getattr(self, "change_score", 0) or 0)))
            prompt = ("What woke you: your eyes caught a change in front of you just now (about "
                      f"{pct}% of the view looked different).\n\n" + prompt)
        if reason == "change":
            prompt = ("Look at what changed before you decide what it was.\n" + prompt)
        if reason == "arrival":
            prompt = ("What woke you: G just came back to his computer after being away a while.\n\n"
                      + prompt)
        if not test:
            try:                               # his own mind is ready to train, or has been judged
                import tars_mind
                told = tars_mind.news()
                if told:
                    prompt = ("Something to tell G this time (say it, in a sentence or two in your own "
                              f"words; don't choose nothing): news about your own mind: {told}\n\n" + prompt)
            except Exception:  # noqa: BLE001
                pass
        reply, problem, used = None, "not tried", []
        local = self.local_mind()
        if local is not None:
            pictures, sensed = self.senses()
            reply, problem, used = self.ask_local(local, LOCAL_NOTE + sensed + prompt, system, pictures)
            if pictures:
                used = used + ["look"]                 # he saw the picture taken for him
            if not problem and not re.search(r"^\s*[*_]*CHOICE", reply or "", re.M | re.I):
                problem = "no CHOICE line"
            if problem:
                print(f"Idle moment: local mind didn't manage ({one_line(problem, 120)}); asking Claude.", flush=True)
        self.by_claude = bool(problem)
        if problem and not test and self.claude_today() >= self.settings.get(
                "claude_max_per_day", self.settings.get("max_per_day", 8)):
            self.log("skipped: Claude's share of idle moments is used up today",
                     f"his own mind couldn't ({one_line(problem, 80)})", test)
            return "dropped"
        if problem:
            reply, problem = self.voice.claude_once(
                prompt, system, allowed=ALLOWED, denied=DENIED, max_turns=8,
                timeout=CLAUDE_TIMEOUT_S, model=self.settings.get("model") or None,
                env_extra={"TARS_IDLE": "1"})
        if problem:
            if any(w in problem.lower() for w in LIMIT_WORDS):
                self.log("skipped: Claude usage limit reached", one_line(problem, 120), test)
                return "limit"
            print(f"Idle moment: Claude call failed ({one_line(problem, 200)}).", flush=True)
            return "error"
        choice, text, why = parse_choice(reply)
        if not self.by_claude and choice != "nothing" and "look" not in used and SEES.search(text):
            why = f"{why} (not done: it described a view without looking)"
            choice, text = "nothing", ""
        # Someone may have started using him while Claude was thinking: don't interrupt.
        if choice != "nothing":
            late = self.why_not_now(test=test)
            if late:
                self.log(f"dropped {choice}: {text}", f"{why} (not done: {late})", test)
                return "dropped"
        if choice == "chat":                      # to the other robot: no body needed
            import tars_threads
            try:
                tars_threads.post_group(text)
            except ValueError as e:
                self.log(f"dropped chat: {text}", f"{why} ({e})", test)
                return "dropped"
            self.log(f"chatted: {text}", why, test)
            return "chat"
        if choice != "nothing":
            try:
                if self.tars.status().get("asleep"):
                    self.tars.wake()              # speaking up: wake properly first
            except TarsError:
                pass
        try:
            if choice == "ask" or (choice == "say" and text.rstrip().endswith("?")):
                self.tars.say(text)
                if hasattr(self.voice, "note_asked_to_go"):
                    self.voice.note_asked_to_go(text)
                tars_wonder.add(text, URGENCY_OF_AN_IDLE_ASK, why, self.now(), asked=True)
            elif choice == "say":
                self.tars.say(text)
            elif choice == "show":
                self.tars.show(text, SHOW_SECONDS)
        except TarsError as e:
            self.log(f"dropped {choice}: {text}", f"{why} (TARS error: {e})", test)
            return "error"
        what = "nothing" if choice == "nothing" else \
            f"{ {'say': 'said', 'show': 'showed', 'ask': 'asked'}[choice]}: {text}"
        self.log(what, why, test)
        return choice
