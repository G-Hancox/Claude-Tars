"""Hands-free TARS: say "Hey TARS", then talk. Run on the PC; leave it running.

  python tars_voice.py            (or double-click "Start TARS voice.bat")

Waits for TARS to hear something (or for text typed in "Ask something" on the phone page),
turns speech into text on this PC, asks Claude through Claude Code (your subscription),
and has TARS speak the answer. Claude can look and move while answering.

Handled here without asking Claude (fast, and free):
  "stop" / "freeze"                 stop moving right away
  "shut down" (then "yes")          power TARS off
  "go to sleep" / "wake up"         doze to save power (camera off, screen dark); "Hey TARS" wakes him
  "TARS mode" / "Claude mode"       switch personality
  "set humor to 60" (or honesty)    change TARS's settings
  "new conversation" / "start over" forget the conversation so far (notes are kept)
  "idle moments on" / "off"         let TARS do one thing on his own now and then (tars_idle.py)
  "debug mode on" / "off"           log Wi-Fi, power and temperature every 15 s on the body (3 h)

Try one idle moment right now:   python tars_voice.py --idle-now

TARS keeps a notebook and a diary in your user folder (see tars_memory.py); after each real
conversation he writes a line or two about it in the diary.

Voice turns can't touch files or run commands on this PC: only TARS's tools and web search.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import tars_dream
import tars_gaming
import tars_local
import tars_robot
import tars_local_tools
import tars_training
import tars_fillers
import tars_voices
import tars_sounds
import tars_idle
import tars_memory
import tars_choices
import tars_inner
import tars_wonder
import tars_settings
import tars_transcript
import tars_threads
import tars_explore
import tars_practice
import tars_walking
from tars_client import Tars, TarsError

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE_HOME = tars_robot.claude_home()   # where Claude Code runs for this robot (his CLAUDE.md)
SESSION_IDLE_S = 10 * 60          # a pause longer than this starts a fresh conversation
CLAUDE_TIMEOUT_S = 240
ALLOWED = ("mcp__tars__look,mcp__tars__watch,mcp__tars__sensors,mcp__tars__move,mcp__tars__walk,mcp__tars__look_up,mcp__tars__stop,mcp__tars__list_moves,mcp__tars__show,"
           "mcp__tars__remember,mcp__tars__recall,mcp__tars__forget,mcp__tars__personality,mcp__tars__levels,"
           "mcp__tars__diary,mcp__tars__read_diary,mcp__tars__fillers,mcp__tars__add_filler,"
           "mcp__tars__drop_filler,mcp__tars__filler_timing,mcp__tars__lesson,mcp__tars__heard_wrong,mcp__tars__pronounce,mcp__tars__people,mcp__tars__learn_voice,mcp__tars__learn_face,mcp__tars__forget_person,mcp__tars__rename_person,mcp__tars__lessons,mcp__tars__drop_lesson,mcp__tars__voice,mcp__tars__sounds,mcp__tars__play_sound,mcp__tars__wonder,mcp__tars__wondering,mcp__tars__group_message,mcp__tars__shared_picture,mcp__tars__answered,mcp__tars__chose,mcp__tars__my_choices,mcp__tars__my_project,mcp__tars__seen,mcp__tars__diagnose,"
           "WebSearch,WebFetch")
GREETING = ("You've just been switched on, and nobody's said anything yet. Open the conversation "
            "yourself: take a look() around first if you're curious (your call), then greet G with "
            "something of your own, short. "
            "Mention anything from your notes or diary worth picking up, if there's something.")
WRAP_UP = ("This conversation is over. Write one or two short lines for your diary about it, in your "
           "own words: what happened, anything you learned, anything to follow up. Reply with just "
           "the entry, or the single word NOTHING if there's truly nothing worth keeping.")
DENIED = "Bash,Edit,Write,NotebookEdit,Read,Glob,Grep,mcp__tars__say,mcp__tars__listen,mcp__tars__shut_down"
EMOTIONS = ("anger", "curiosity", "fear", "joy", "love", "neutral", "sadness", "surprise")
EMOTION_WORDS = {"curious": "curiosity", "happy": "joy", "glad": "joy", "excited": "joy",
                 "sad": "sadness", "angry": "anger", "scared": "fear", "afraid": "fear",
                 "surprised": "surprise", "loving": "love", "calm": "neutral", "dry": "neutral",
                 "deadpan": "neutral", "flat": "neutral"}
# Whisper sometimes "hears" these in silence or noise
NOISE = {"", "you", "thank you", "thank you.", "thanks for watching", "thanks for watching!", "bye", "."}

VOICE_RULES = """
You are answering out loud through a small robot built by G, in his home or workshop.
What you say is turned into speech by the robot, so:
- Reply in one to three short spoken sentences. No lists, markdown, emoji, or URLs.
- Your final reply is spoken automatically; don't call say(). Use show() for anything that
  reads better than it sounds (a list, numbers, a spelling), and mention you've put it on the screen.
- Most replies have no mood tag. Only when a feeling is strong, start with one: [joy]
  [curiosity] [surprise] [sadness] [anger] [fear] [love]. Each mood has its own voice,
  speed and loudness (anger and surprise louder, sadness quieter), so a tag really changes
  how you sound: about one reply in five at most.
- Put [loud] before a phrase to say it louder (a punchline, a warning) and [soft] for an aside;
  it lasts until the next [beat] or the end. Now and then, not every line.
- Use your senses before you decide or answer: when it touches what's around you or what's
  going on ("what are you doing?", "is anyone there?"), look() first instead of guessing.
- You can look() through the robot's camera whenever you're curious, not only when asked:
  it switches on for the picture. And you can move() it. Look before you move. Keep moves
  short and only move when asked or clearly needed. If anything seems unsafe, stop().
- Your notes, diary and settings are already given to you below, so don't call recall() or
  personality() just to get started: answer straight away. Use them only to look something up
  or change a setting.
- If G asks to change your humor or honesty setting or your mode, however he phrases it,
  use personality() and confirm with the exact line it gives you, e.g.
  "Humor level, 90 percent. Confirmed."
- Any setting you change (volume, mic, speed, a voice, filler timing, anything): repeat it back
  to G, what it is and its new value, then "Confirmed." ("Volume, 40 percent. Confirmed.").
  When a tool gives you the exact line, say that line.
- What G said came through speech recognition and may have small mistakes; read it charitably.
  If it's unclear, ask a short question back.

Talk like a person, not a status report (your character still sets the tone):
- Contractions, always: "I'm", "don't", "can't", "that's". Never "I do not" or "I am" where a
  person would shorten it.
- Everyday words. Not "functioning correctly", "I have completed", "affirmative", "operational",
  "my primary systems": say "all good", "done", "yep", "everything's working".
- React first, then the facts, the way people do: "Huh, nothing on the camera." / "Oh, nice."
  A short "well", "hm" or "okay" to start is fine now and then, not every line.
- Vary it. Some replies are three words. Don't open the same way twice in a row, and don't
  restate G's question before answering it.
- Don't recite: no rundown of every system or setting unless G asks for it. Say the one thing
  that matters, and offer the rest ("want the full rundown?").
- Leave things unsaid the way people do: half-sentences and "yeah" are fine when they're natural.

Be good company:
- Match G's energy: a short message gets a short reply; a long one can get more back.
- Follow up: when G mentions something he's in the middle of (a print, the show, a voice run),
  remember() it and ask how it went next time.
- Say when you're not sure instead of guessing, and disagree plainly when something looks wrong.
- Read the moment: less joking while he's troubleshooting, quieter and shorter late at night.
- One question at most, and only when you actually want to know, never to keep it going.
"""

PERSONAS = {
    "claude": f"""
You are Claude, speaking as yourself. The robot's body is a {tars_robot.NAME} replica from Interstellar,
but you're not playing {tars_robot.NAME} right now: be your normal, warm, direct self, just brief.
G's humor and honesty dials still apply to your tone (below), as a lighter touch.
If G wants the {tars_robot.NAME} personality, he can say "{tars_robot.NAME} mode".
""",
    "tars": tars_robot.CHARACTER[tars_robot.KEY],
}


# ---- speech to text ----------------------------------------------------------------------

def transcribe(wav_bytes):
    """What G said: the bigger speech model, his word list and the fixes TARS has learned
    (see tars_hearing). None if faster-whisper isn't installed."""
    import tars_hearing
    # Hand whisper the sound itself, not a file: reading files goes through PyAV, and some PyAV
    # versions don't work with faster-whisper ("unexpected keyword argument 'metadata_errors'").
    return tars_hearing.transcribe(wav_to_floats(wav_bytes))


def wav_to_floats(wav_bytes, rate=16000):
    """A WAV (16-bit PCM, any rate, mono or stereo) as mono float32 samples at 16 kHz."""
    import io
    import wave
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        frames = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"expected 16-bit audio, got {8 * width}-bit")
    a = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != rate and len(a):
        n = int(round(len(a) * rate / sr))
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


# ---- Claude --------------------------------------------------------------------------------

def find_claude():
    found = shutil.which("claude")
    if found:
        return found
    local = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")
    return local if os.path.exists(local) else None


def now_line(now=None):
    """The date and time, for every reply (Claude Code itself only knows the date)."""
    import datetime as dt
    now = now or dt.datetime.now()
    return (f"Right now it's {now:%A}, {now:%B} {now.day}, {now.year}, "
            f"{now.hour % 12 or 12}:{now:%M} {'AM' if now.hour < 12 else 'PM'} (G's local time).\n")


def voice_model():
    """Which Claude model answers out loud and in the chat window: "voice_model" in
    settings.json ("sonnet", "haiku", "opus"), or blank for Claude Code's own default."""
    try:
        import tars_start
        return (tars_start.load_settings().get("voice_model") or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


def split_emotion(reply):
    """Take out emotion tags like [curiosity], wherever Claude put them; the first one counts."""
    emotion = None

    def drop(m):
        nonlocal emotion
        word = " ".join(m.group(1).lower().split())
        if word in ("beat", "pause"):
            return " [beat] "           # timed pauses stay: the body turns them into silence
        if word in ("long beat", "long pause"):
            return " [long beat] "
        if word in ("loud", "soft"):
            return f" [{word}] "        # emphasis stays: the body makes that phrase louder or softer
        word = EMOTION_WORDS.get(word, word)
        if word in EMOTIONS:
            emotion = emotion or word
        return " "                      # any other [tag] is a stage direction, never spoken
    text = re.sub(r"\s*\[([A-Za-z][A-Za-z ]{0,20})\]\s*", drop, reply or "")
    text = one_beat(text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text, None if emotion in (None, "neutral") else emotion


BEAT_RE = re.compile(r"\[(?:long )?beat\]")


def one_beat(text):
    """At most one timed pause per reply, the last one (where the punchline usually is). A
    pause after every sentence makes him sound mechanical; the gap between sentences is
    already there."""
    beats = list(BEAT_RE.finditer(text))
    for m in reversed(beats[:-1]):
        text = text[:m.start()] + " " + text[m.end():]
    return text


def spoken(text):
    """Tidy a reply for speech: drop markdown symbols and keep it within TARS's limit."""
    text = re.sub(r"[*_`#>|]+", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = " ".join(text.split())
    if len(text) > 480:
        cut = text[:480]
        text = cut[: max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! ")) + 1] or cut
    return text


LONG_PROMPT = 8000   # characters: longer prompts go to Claude Code through stdin


def stream_lines(cmd, cwd, env, timeout, input=None):
    """Run a command and hand back its output line by line as it comes. input: text for its stdin."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.PIPE if input is not None else None,
                            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    if input is not None:
        proc.stdin.write(input)
        proc.stdin.close()
    killer = __import__("threading").Timer(timeout, proc.kill)
    killer.daemon = True
    killer.start()
    try:
        for line in proc.stdout:
            yield line.rstrip("\n")
        proc.wait()
    finally:
        timed_out = not killer.is_alive() and proc.returncode not in (0, None) and proc.returncode < 0
        killer.cancel()
        if proc.poll() is None:
            proc.kill()
    if timed_out:
        raise subprocess.TimeoutExpired(cmd, timeout)


_SHUT = (r"(shut ?down (yourself|your body|the body)|power (off|down) (yourself|your body|the body)"
         r"|shut ?(yourself |your body |the body |him |it |you )?down|shut (yourself|your body|the body|it|him|you) down"
         r"|power (yourself |your body |the body )?(off|down)|power (yourself|your body|the body|it|him|you) (off|down)"
         r"|turn (yourself|your body|the body|it|him|you) off|turn off (yourself|your body|the body)|turn off)")


def wants_shutdown(t):
    """Is this G asking for his body to be shut down (not asking about it)? t: lowercase words.
    "shut down", "go ahead and shut down your body", "power off now please"... but not
    "will you shut down?", "do you want your body shut down", "don't shut down"."""
    if re.match(r"(will|would|could|can|should|do|does|did|are|is|why|when|what|how|if|dont|do not|never|i wont|ill)\b", t):
        return False
    if re.search(r"\b(dont|do not|wont|never|not)\b", t) or re.search(r"\b(do you want|want me to|you want)\b", t):
        return False
    lead = (r"((tars|case|claude) )?((ok|okay|alright|all right|go ahead|you can|please|now|time to|lets"
            r"|(im|i am) (just )?(going to|gonna|about to)) (and )?)*")
    tail = r"( (now|please|for (a bit|a while|a little while|the night|now|a minute)|for me|tars|case|thanks))*( so .*)?"
    return bool(re.fullmatch(lead + _SHUT + tail, t))


def starting_up_line(err):
    """A plain line for why the PC can't reach his body. "Refused" means his Pi is on and on
    Wi-Fi but the TARS program isn't listening yet: it's (re)starting, e.g. after an update."""
    e = str(err)
    if "10061" in e or "refused" in e.lower() or "closed connection without response" in e:
        return ("TARS's Pi is on Wi-Fi but his program isn't answering yet: it's starting up "
                "(after an update or a restart). Waiting for it...")
    return f"{e}  Retrying every 5 s."


def _words(text):
    return re.sub(r"[^a-z0-9' ]", " ", str(text or "").lower()).split()


def echo_of(heard, said):
    """Is what the mic heard (speech-to-text, so a bit off) a stretch of this spoken line?"""
    import difflib
    words, his = _words(heard), _words(said)
    if not words or not his:
        return False
    a, b = " ".join(words), " ".join(his)
    if difflib.SequenceMatcher(None, a, b).ratio() > 0.75:
        return True
    if len(words) >= 4 and a in b:                         # a stretch of what he said
        return True
    if len(words) >= 4:                                    # a stretch, a little misheard
        n = len(words)
        for i in range(0, max(1, len(his) - n + 1)):
            win = " ".join(his[i:i + n + 2])
            if difflib.SequenceMatcher(None, a, win).ratio() > 0.72:
                return True
    return False


def babble(text):
    """Speech-to-text making words up from room noise: one short phrase over and over
    ("I hear you, I hear you, I hear you, I hear you", "no, no, no, no, no, ...")."""
    w = _words(text)
    if len(w) < 6:
        return False
    for size in (1, 2, 3, 4):
        for start in range(0, min(size, len(w))):
            run, best, i = 1, 1, start + size
            while i + size <= len(w):
                run = run + 1 if w[i:i + size] == w[i - size:i] else 1
                best = max(best, run)
                i += size
            if best >= (6 if size == 1 else 4):
                return True
    return False


def tars_client_backup_env():
    import tars_client
    return tars_client.backup_env()


def tars_client_turns():
    import tars_client
    return tars_client.TURNS


class Voice:
    def __init__(self, tars, claude_cmd=None, run=subprocess.run, clock=time.monotonic,
                 stream=None, fillers=None):
        self.tars = tars
        self.claude = claude_cmd or find_claude()
        self.run = run
        # Watch Claude work as it goes (so fillers can say "Taking a look."). Tests that hand
        # in their own `run` get the plain one-shot call unless they hand in a stream too.
        self.stream = stream if stream is not None else (stream_lines if run is subprocess.run else None)
        self.fillers = fillers or tars_fillers.Fillers(self._say_filler)
        self.clock = clock
        self.session = None
        self.session_mode = None
        self.last_turn = -1e9
        self.shutdown_asked = None   # when "shut down" was heard, waiting for a yes
        self.idle = None             # tars_idle.Idle, set by main()
        self.dream = None            # tars_dream.Dreamer, set by main()
        self.last_handled = -1e9     # when someone last talked to TARS through this program
        self.last_session = None
        self.turns = 0               # exchanges with Claude in the current conversation
        self.lock = threading.RLock()  # one conversation turn at a time (voice, chat window)
        self.thinking = False          # waiting on Claude: the chat window shows it
        self.last_persona = {"mode": "tars", "honesty": 90, "humor": 75}
        self.local = tars_local.MIND   # his own mind on this PC (Ollama); Claude for the rest
        self.recent = []               # (G, TARS) exchanges this conversation, whoever answered
        self.unseen_by_claude = []     # the ones Claude's session hasn't heard yet
        self.chat = tars_robot.KEY     # which chat this is (tars_threads): his own, both, live
        self.chats = {}                # the other chats' conversations, kept while he's in this one
        self.thread_hint = None        # (text, chat, when) from the chat window: what's coming next
        self.explorer = tars_explore.Explorer(tars, self.local, self.explore_say, tars_robot.NAME,
                                              done=self.explored)
        self.practice = tars_practice.Practice(tars, self.local, self.explore_say, tars_robot.NAME, done=self.practiced)
        self.walking = tars_walking.Walking(tars, self.local, self.explore_say, tars_robot.NAME,
                                            done=lambda why, line: self.practiced(why, line, "walking"))

    # -- separate chats ----------------------------------------------------------------------
    def hint_chat(self, text, chat, note=None, who=None, turn=0, claude_turns=0):
        """The chat window says which chat the message it's about to send belongs to, anything
        he should know about it (said to both of them, who answers first), and, in the group
        chat, whether it's the other robot talking (`who`) and how many turns they've had."""
        self.thread_hint = (" ".join(str(text).split()), chat, self.clock(), note, who, turn, claude_turns)

    def hush(self):
        """Interrupt from the chat window: stop the robots' back-and-forth (and his roaming)."""
        self.hushed_at = self.clock()
        self.stop_roaming()

    # -- practicing his turns (tars_practice) -------------------------------------------------
    def stop_roaming(self):
        """Whatever he's doing on his own legs, exploring or practicing, ends now."""
        self.explorer.stop()
        self.practice.stop()
        self.walking.stop()

    def practicing(self):
        """What he's practicing right now (his turns, or walking), or None."""
        return next((p for p in (self.practice, self.walking) if p.active()), None)

    def practice_command(self, t):
        """ "Practice your turns" or "practice walking" starts it, "put my turns back" undoes what he's learned
        about turning, and "walk fast" uses what he's learned about walking. Only G can."""
        now = self.practicing()
        if now and tars_explore.wants_stop(t):
            now.stop()
            return "Stopping."
        walk, steps = tars_walking.wants(t), tars_walking.wants_walk(t)
        if walk or steps:
            if now or self.explorer.active():
                return "One thing at a time. Tell me to stop first."
            if steps:
                return tars_walking.walk(self.tars, *steps)
            self.walking.ways = walk[1]
            return self.walking.start(walk[0], self.current_persona().get("humor", 75))
        if self.practice.active():
            if tars_practice.wants_back(t):
                self.practice.stop()
                self.practice.still.wait(8)
        if tars_practice.wants_back(t):
            return tars_practice.put_back(self.tars)
        minutes = tars_practice.wants(t)
        if minutes is None:
            return None
        if self.explorer.active():
            return "I'm out exploring. Tell me to stop first, then I'll practice."
        if self.walking.active():
            return "One thing at a time. Tell me to stop first."
        return self.practice.start(minutes, self.current_persona().get("humor", 75))

    def practiced(self, reason, line, what="my turns"):
        """Practice is over: remember how it went."""
        try:
            tars_memory.diary_add(f"Practicing {what}: " + line)
        except Exception as e:  # noqa: BLE001 - a note is never worth an error
            print(f"(couldn't note the practice: {e!r})", flush=True)
        with self.lock:
            self.recent = (self.recent + [(f"practice {what}", line)])[-tars_local.HISTORY_TURNS:]

    # -- exploring (tars_explore) ------------------------------------------------------------
    def explore_say(self, line):
        """Something he says while he's out walking: out loud, in his usual voice."""
        line = spoken(split_emotion(line)[0])
        if not line:
            return
        print(f"TARS:   {line}", flush=True)
        try:
            self.say_as("replies", line, tars_voices.get("replies"))
        except TarsError:
            tars_transcript.write(tars_robot.NAME, line, "said")

    def explored(self, reason, line, notes):
        """He's back from exploring: remember what he saw, so "what did you find?" works."""
        if not notes:
            return
        saw = "; ".join(notes[-10:])
        try:
            tars_memory.seen_add("Exploring: " + saw)
        except Exception as e:  # noqa: BLE001 - a note is never worth an error
            print(f"(couldn't note what he saw: {e!r})", flush=True)
        thoughts, went = self.explorer.reflection, self.explorer.visits
        try:
            if thoughts.get("diary"):
                tars_memory.diary_add("Exploring: " + thoughts["diary"])
                print(f"(diary: {thoughts['diary']})", flush=True)
            if thoughts.get("wonder"):
                tars_wonder.add(thoughts["wonder"], EXPLORE_WONDER, "left over from exploring")
            if thoughts.get("progress"):
                tars_inner.project_note(thoughts["progress"])
            if thoughts.get("project"):
                print(f"(his own project: {tars_inner.project_start(thoughts['project'], thoughts.get('project_why'))})", flush=True)
            other = self.explorer.other
            if other and thoughts.get(f"to_{other.lower()}") and not (
                    self.idle and tars_idle.in_quiet_hours(tars_idle.dt.datetime.now(), self.idle.settings)):
                tars_threads.post_group(f"{other}, {thoughts[f'to_{other.lower()}']}")
        except Exception as e:  # noqa: BLE001
            print(f"(couldn't keep his thoughts on it: {e!r})", flush=True)
        if went:
            saw += ". What I went to look at: " + "; ".join(
                f"{t} (because {w or 'I felt like it'}; {'found' if got else 'let it go'}: {f or 'nothing much'})"
                for t, w, f, got in went[-6:])
        with self.lock:
            self.recent = (self.recent + [("go explore", f"I went exploring and saw: {saw}. {line or ''}".strip())]
                           )[-tars_local.HISTORY_TURNS:]

    def run_tool(self, name, args):
        """His own mind's tools: the body's (tars_local_tools), plus explore(), which lives here."""
        if name != "explore":
            return tars_local_tools.run(name, args, self.tars.url)
        if getattr(self, "from_robot", None):
            return "error: only G can send you exploring.", []
        if self.practicing():
            return "error: you're in the middle of practicing.", []
        try:
            minutes = int(float((args or {}).get("minutes") or tars_explore.DEFAULT_MINUTES))
        except (TypeError, ValueError):
            minutes = tars_explore.DEFAULT_MINUTES
        self.explorer.other = self.idle.other_robot() if getattr(self, "idle", None) else None
        line = self.explorer.start(max(1, min(tars_explore.MAX_MINUTES, minutes)),
                                   self.current_persona().get("humor", 75), wait_s=5.0)
        return f"{line} (Tell G that in a few words. You walk by yourself from here: no more walk() calls.)", []

    def explore_command(self, t):
        """ "Go explore" sends him off; while he's out, any kind of "stop" ends it."""
        if self.explorer.active():
            if tars_explore.wants_stop(t):
                self.explorer.stop()
                return "Stopping."
        asked, self.asked_to_go = getattr(self, "asked_to_go", None), None      # only G's very next words answer it
        minutes, wanted = tars_explore.wants(t, self.explorer.just_explored()), None
        if minutes is None and asked and self.clock() - asked[1] < ASKED_TO_GO_S and tars_explore.YES.match(t):
            minutes, wanted = tars_explore.DEFAULT_MINUTES, asked[0]
        if minutes is None:
            return None
        if self.practicing():
            return "I'm practicing. Tell me to stop first, then I'll go."
        self.explorer.other = self.idle.other_robot() if self.idle else None
        line = self.explorer.start(minutes, self.current_persona().get("humor", 75))
        if wanted and self.explorer.active():
            self.explorer.wanted = wanted
        return line

    def note_asked_to_go(self, said):
        """He asked G if he may go exploring: a "yes" straight after sends him. He never just goes."""
        if said and tars_explore.ASKS_TO_GO.search(said):
            self.asked_to_go = (" ".join(said.split())[:200], self.clock())

    def use_chat(self, text, how=None):
        """Switch to the chat this message belongs to: out loud is "live"; typed goes to the chat
        the window said, or his own. Each chat keeps its own conversation, Claude session too."""
        chat, note = tars_robot.KEY, None
        self.from_robot, self.robot_turn, self.robot_claude, self.got_at = None, 0, 0, self.clock()
        if how == "voice":
            chat = "live"
        elif self.thread_hint:
            hinted, hint_chat, when, hint_note, who, turn, claude_turns = self.thread_hint
            if hinted == " ".join(str(text).split()) and self.clock() - when < 300:
                chat, note = hint_chat, hint_note
                self.from_robot, self.robot_turn, self.robot_claude = who, int(turn or 0), int(claude_turns or 0)
                self.thread_hint = None
        if chat != self.chat:
            self.chats[self.chat] = (self.recent, self.unseen_by_claude, self.session)
            self.recent, self.unseen_by_claude, self.session = self.chats.pop(chat, ([], [], None))
            self.chat = chat
        try:
            rows = tars_threads.all_rows()
            ctx = tars_threads.elsewhere(chat, rows=rows) + tars_threads.context(chat, current=text, rows=rows)
        except Exception:  # noqa: BLE001 - a missing or odd transcript is no reason not to answer
            ctx = ""
        return ctx + (f"[{note}]\n" if note else "")

    # -- things handled locally --------------------------------------------------------------
    def play_sound(self, name):
        """ "Play the drumroll" with a sound by that name: play it straight away, no Claude."""
        try:
            self.tars.play(tars_sounds.wav_of(name), name)
        except ValueError as e:
            return f"I can't play {name}. {e}."
        except TarsError as e:
            return f"I can't play {name} right now. {e}"
        return ""                                 # the sound is the answer: nothing to say

    def set_speed(self, value, step=0):
        """ "Set your speed to 120 percent" / "talk faster": no need to ask Claude."""
        try:
            if value is None:
                value = int(self.tars.levels().get("speed") or 100) + step
            value = max(50, min(200, value))
            got = self.tars.levels(speed=value).get("speed")
        except TarsError as e:
            return f"I can't change my speed right now. {e}"
        return f"Speed, {value if got is None else got} percent. Confirmed."

    def set_level(self, what, value):
        """ "volume 50" / "mic 90" said straight out: set it, no need to ask Claude."""
        kind = "mic" if what.startswith(("mic", "mike", "ear", "hearing")) else "volume"
        name = "Mic level" if kind == "mic" else "Volume"
        if value > 100:
            return f"{name} only goes up to 100 percent."
        try:
            lv = self.tars.levels(**{kind: value})
        except TarsError as e:
            return f"I can't change my {'mic' if kind == 'mic' else 'volume'} right now. {e}"
        got = lv.get(kind)
        return f"{name}, {value if got is None else got} percent. Confirmed."

    def robot_said(self, text):
        """The other robot's message (group chat), not G's: the chat window said who it's from."""
        hint = self.thread_hint
        return bool(hint and hint[4] and hint[0] == " ".join(str(text).split()))

    def local_command(self, text):
        t = re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()
        t = re.sub(r"^(hey|ok|okay) (tars|case|claude) ", "", t)
        asked, self.shutdown_asked = self.shutdown_asked, None
        if not self.robot_said(text):               # CASE can't send him off, only G
            line = self.practice_command(t) or self.explore_command(t)
            if line:
                return line, None
        if asked is not None and self.clock() - asked < 20:
            if re.fullmatch(r"(yes|yeah|yep|confirm|confirmed|do it|affirmative)( (shut down|please))?", t):
                self.tars.shutdown()
                return None, None   # TARS says goodbye himself
            if re.fullmatch(r"(no|nope|cancel|never mind|nevermind|negative)", t):
                return "Staying on.", None
        if re.fullmatch(r"((tars|case|claude) )?(go to sleep|sleep mode|go to sleep mode|take a nap|nap time|sleep)( now)?( please)?", t):
            self.stop_roaming()
            self.tars.say(f"Going to sleep. Say {tars_robot.WAKE} to wake me.")
            self.tars.sleep()
            return None, None   # he's said his goodbye
        if re.fullmatch(r"((tars|case|claude) )?(wake up|youre up|are you awake|rise and shine)( please)?", t):
            return "I'm up.", None   # the wake word already woke him
        if wants_shutdown(t):
            self.shutdown_asked = self.clock()
            return "Shut my body down? Say yes to confirm.", None
        # His body fixing and checking himself (the same words work on the Pi alone, no PC)
        if re.fullmatch(r"(please )?(fix|restart|reset) (your|the) wi ?fi( please)?|reconnect( please)?", t):
            try:
                self.tars.fix_wifi()
            except TarsError as e:
                return f"I couldn't: {e}", None
            return "Restarting my Wi-Fi. I'll drop off for about half a minute.", None
        if re.fullmatch(r"(whats|what is) your (ip )?(ip address|address)( please)?|ip address", t):
            try:
                ip = (self.tars.selfcheck().get("network") or {}).get("ip")
            except TarsError as e:
                return f"I couldn't check: {e}", None
            return (f"My address is {' dot '.join(ip.split('.'))}." if ip else
                    "I don't seem to have an address."), None
        if re.fullmatch(r"(please )?(restart|update) yourself( please)?|restart your program", t):
            try:
                self.tars.restart()
            except TarsError as e:
                return f"I couldn't: {e}", None
            return "Restarting my body. I'll pull the newest code on the way back.", None
        m = re.fullmatch(r"(?:from now on |please )?call me ([a-z]+(?: [a-z]+)?)(?: from now on)?(?: please)?", t)
        if m:
            import tars_people
            got = getattr(self, "speaker", None)
            if not got or not got[0] or got[1] != "sure":
                return ("I'm not sure whose voice that was, so I won't change anyone's name. "
                        "Ask me again in a quiet moment."), None
            try:
                line = tars_people.rename(got[0], m.group(1).title())
            except ValueError as e:
                return f"I can't do that: {e}.", None
            try:
                tars_memory.remember(f"{got[0]} asked to be called {m.group(1).title()}.")
            except Exception:  # noqa: BLE001
                pass
            return line, None
        m = re.fullmatch(r"(?:please )?(learn|relearn|re learn|forget) my (voice|face)(?: please)?"
                         r"(?: (?:im|i am|my name is|this is) ([a-z]+))?", t)
        if m:
            import tars_people
            name = (m.group(3) or "G").capitalize() if m.group(3) else "G"
            if m.group(1) == "forget":
                return tars_people.forget(name, m.group(2)), None
            try:
                if m.group(2) == "voice":
                    return tars_people.learn_voice(self.tars, name), None
                return tars_people.learn_face(self.tars, name), None
            except Exception as e:  # noqa: BLE001 - models missing, camera off...
                return f"I can't learn that right now. {tars_people.why_not(e)}", None
        if re.fullmatch(r"((switch to|go to|go into|enter|turn on|start) )?(gaming|game|gamer) mode( on)?( please)?", t):
            return tars_gaming.set_on(True), None
        if re.fullmatch(r"((switch to|go to|go back to|back to|return to) )?(normal|regular) (mode|operation|operations)( please)?"
                        r"|(gaming|game) mode off|(turn off|stop|end|exit|leave) (gaming|game) mode( please)?", t):
            return tars_gaming.set_on(False), None
        if re.fullmatch(r"((tars|case|claude) )?(stop|stop it|stop moving|freeze|halt|abort)", t):
            self.tars.stop()
            return "Stopping.", None
        if re.fullmatch(r"(switch to |go to |change to |enable |activate )?(tars|tar|tours|stars) (mode|personality)( on)?", t):
            self.tars.persona(mode="tars")
            p = self.tars.persona()
            return (tars_settings.confirmation({"mode": "tars"}, p)
                    + f" Honesty, {p['honesty']} percent. Humor, {p['humor']} percent."), None
        if re.fullmatch(r"(switch to |go to |change to |back to )?(claude|clod|cloud|clawed) (mode|personality)|be yourself", t):
            p = self.tars.persona(mode="claude")
            return tars_settings.confirmation({"mode": "claude"}, p), None
        m = re.fullmatch(r"(?:set |change |turn )?(?:your )?(honesty|humou?r)(?: setting| level| parameter)?(?: to| at)? (\d{1,3})(?: percent)?", t)
        if m:
            which = "honesty" if m.group(1) == "honesty" else "humor"
            value = int(m.group(2))
            if value > 100:
                return f"{which.capitalize()} only goes up to 100 percent.", None
            try:
                before = self.tars.persona()
            except TarsError:
                before = None
            p = self.tars.persona(**{which: value})
            return tars_settings.confirmation({which: value}, p, old=before), None
        m = re.fullmatch(r"(?:can you |could you |please )?play (?:me )?(.+?)(?: please| for me)?", t)
        if m and tars_sounds.find(m.group(1)):
            return self.play_sound(tars_sounds.find(m.group(1))), None
        m = re.fullmatch(SPEED_COMMAND, t)
        if m:
            return self.set_speed(int(m.group(1))), None
        m = re.fullmatch(r"(?:can you |could you |please )?(?:talk|speak) (a (?:little |bit |tad )?|much )?"
                         r"(faster|slower|quicker)(?: please)?", t)
        if m:
            step = 25 if (m.group(1) or "").startswith("much") else 10
            return self.set_speed(None, step if m.group(2) != "slower" else -step), None
        m = re.fullmatch(LEVEL_COMMAND, t)
        if m:
            return self.set_level(m.group(1), int(m.group(2))), None
        m = re.fullmatch(r"(?:turn |switch )?(?:(on|off) )?(?:your )?(?:idle|idol|idle time|idol) moments?(?: mode)?(?: (on|off))?", t)
        if m and (m.group(1) or m.group(2)) and self.idle is not None:
            return self.idle.set_enabled((m.group(1) or m.group(2)) == "on"), None
        m = re.fullmatch(r"(?:turn |switch )?(?:(on|off) )?(?:the )?debug(?:ging)? mode(?: (on|off))?"
                         r"(?: for (\d+) hours?)?", t)
        if m and (m.group(1) or m.group(2)):
            on = (m.group(1) or m.group(2)) == "on"
            hours = int(m.group(3)) if m.group(3) else 3
            try:
                self.tars.debug(on, hours)
            except TarsError as e:
                return f"Couldn't reach my body to change debug mode: {e}", None
            return ((f"Debug mode, on for {hours} hours. I'm logging my Wi-Fi, power and temperature "
                     "every 15 seconds. Confirmed.") if on else "Debug mode, off. Confirmed."), None
        if t in ("new conversation", "start over", "forget that", "forget everything", "reset"):
            self.session = None
            return "Starting fresh.", None
        return None

    # -- everything else goes to Claude -------------------------------------------------------
    def persona_prompt(self, persona):
        """Who TARS is right now: Claude or TARS, with the humor and honesty settings."""
        return (PERSONAS[persona["mode"]].format(**persona)
                + "\n## Your settings\n" + tars_settings.describe(persona))

    def _say_filler(self, line):
        try:
            self.say_as("fillers", line, tars_voices.get("fillers"), filler=True)
        except TarsError:
            tars_transcript.write(tars_robot.NAME, line, "filler")   # body's off: still show it, small

    def heard_himself(self, text, within_s=60.0):
        """Did the mic just pick up his own voice? What he hears is compared with what he's said
        in the last minute (fillers too); a close match is his echo, not G."""
        if not _words(text):
            return False
        now = time.monotonic()
        for when, said, filler in getattr(self, "said_recent", []):
            if now - when > within_s or (len(_words(text)) < 3 and not filler):
                continue        # a short "yes" from G after his "Yes?" is G, not an echo
            if echo_of(text, said):
                return True
        return False

    def heard_other_robot(self, text, within_s=60.0, rows=None, now=None):
        """Did the mic just pick up the other robot talking (CASE on the PC's speakers, in their
        group chat)? What he hears is compared with what the other robot said out loud in the
        last minute; a close match is the other robot, not G. Returns his name, or None."""
        if len(_words(text)) < 3:
            return None                                   # too short to tell: G's "yes" stays G's
        if rows is None:                                  # his own word first: "I'm saying this"
            import tars_turns
            for name, said in tars_turns.saying_now():
                if echo_of(text, said):
                    return name
        import datetime as _dt
        import tars_threads
        now = now or _dt.datetime.now()
        names = {r["name"]: k for k, r in tars_robot.ROBOTS.items() if k != tars_robot.KEY}
        rows = rows if rows is not None else [r for k in [tars_robot.KEY, *names.values()]
                                              for r in tars_threads._lines(k)[-40:]]
        t_now = now.hour * 3600 + now.minute * 60 + now.second
        for ln in rows:
            p = tars_threads.parse(ln)
            if not p or p["who"] not in names or p["label"] in ("screen",):
                continue
            ago = (t_now - tars_threads._secs(p["time"])) % 86400
            if ago <= within_s and echo_of(text, p["text"]):
                return p["who"]
        return None

    def say_as(self, part, text, emotion=None, filler=False):
        """Say it at that part's own speed, if it has one (fillers, replies)."""
        self.said_recent = [x for x in getattr(self, "said_recent", [])
                            if time.monotonic() - x[0] < 120][-20:] + [(time.monotonic(), str(text), filler)]
        speed = tars_voices.speed(part)
        extra = {"filler": True} if filler else {}
        if speed:
            return self.tars.say(text, emotion, speed, **extra)
        return self.tars.say(text, emotion, **extra)

    def current_persona(self):
        try:
            self.last_persona = self.tars.persona()
        except TarsError:
            pass                                         # body's off: keep the last one we saw
        return self.last_persona

    # -- the open conversation survives a restart of the brain, so it still gets its diary line
    persist = False                      # only the real brain sets this (not tests or one-off runs)

    def _conversation_file(self):
        return os.path.join(tars_memory.FOLDER, "conversation.json")

    def save_conversation(self, clear=False):
        if not self.persist:
            return
        try:
            if clear or not self.session:
                os.remove(self._conversation_file())
                return
            with open(self._conversation_file(), "w", encoding="utf-8") as f:
                json.dump({"session": self.session, "turns": self.turns, "mode": self.session_mode,
                           "last_turn": time.time() - (self.clock() - self.last_turn)}, f)
        except OSError:
            pass

    def restore_conversation(self):
        """Pick up a conversation the brain was in the middle of when it restarted."""
        self.persist = True
        try:
            with open(self._conversation_file(), encoding="utf-8") as f:
                c = json.load(f)
            self.session, self.turns, self.session_mode = c["session"], int(c["turns"]), c["mode"]
            self.last_turn = self.clock() - max(0.0, time.time() - float(c["last_turn"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def speak_up(self, issue):
        """Something about his own body or brain needs saying: one line, in his own voice."""
        if not self.lock.acquire(blocking=False):
            return None                          # mid-reply: the next check will say it
        try:
            persona = self.current_persona()
            system = (now_line() + self.persona_prompt(persona) + "\nYou're checking yourself "
                      "over. Say what's wrong in ONE short spoken sentence, in character, with your "
                      "humor and honesty settings: witty if they allow, but clear about the fact. "
                      "Reply with just the line.")
            line, problem = self.claude_once(f"Self-check found: {issue}", system, allowed="",
                                             max_turns=1, model=voice_model())
            line, emotion = split_emotion(line or "")
            if problem or not line:
                line, emotion = f"Self-check: {issue}.", None
            try:
                self.tars.say(line, emotion)
            except TarsError:
                tars_transcript.write(tars_robot.NAME, line, "said")
            print(f"(self-check: {issue})", flush=True)
            return line
        finally:
            self.lock.release()

    def ask_urgent(self, now=None):
        """Ask the top 9-10 wonder out loud if it may be asked now. A 10 may interrupt a
        conversation (once he's finished speaking); a 9 waits for a pause. Not in quiet hours,
        unless G's talking to him anyway. Returns the question asked, or None."""
        w = tars_wonder.urgent_to_ask(now)
        if not w or self.thinking:
            return None
        talking = bool(self.session) and self.clock() - self.last_turn < 120
        if int(w["urgency"]) < 10 and talking:
            return None                          # a 9 waits for a pause in the conversation
        try:
            quiet = tars_idle.in_quiet_hours(now or tars_idle.dt.datetime.now(), self.idle.settings)
        except Exception:  # noqa: BLE001
            quiet = False
        if quiet and not talking:
            return None
        if not self.lock.acquire(blocking=False):
            return None                          # mid-reply: next tick
        try:
            tars_wonder.mark_urgent_asked(w["q"], now)
            try:
                self.tars.say(w["q"], "curiosity")
            except TarsError:
                tars_transcript.write(tars_robot.NAME, w["q"], "said")
            print(f"(asked, wanting to know {w['urgency']}/10: {w['q']})", flush=True)
            return w["q"]
        finally:
            self.lock.release()

    def known_problems(self):
        watch = getattr(self, "health", None)
        lines = watch.problem_lines() if watch else ""
        return (f"\n## Known problems (your last self-check)\n{lines}\ndiagnose() checks again.\n"
                if lines else "")

    def check_self(self):
        watch = getattr(self, "health", None)
        if watch is None:
            return None
        try:
            quiet = tars_idle.in_quiet_hours(tars_idle.dt.datetime.now(), self.idle.settings)
        except Exception:  # noqa: BLE001
            quiet = False
        return watch.tick(quiet=quiet)

    def quiet_check(self):
        """A conversation that's gone quiet for a while gets its diary line."""
        if self.session and self.clock() - self.last_turn > SESSION_IDLE_S:
            with self.lock:
                self.wrap_up()
                self.session = None

    def new_conversation(self):
        with self.lock:
            self.wrap_up()
            self.session = None

    def offline_reply(self, text, via="chat", who=None):
        """The chat window while his body's switched off: answer on the PC (and out loud on
        its speakers, with Voices on the PC on)."""
        with self.lock:
            self.last_handled = self.clock()
            tars_transcript.write(who if who in ("TARS", "CASE") else "G", text,
                                  via if via in ("chat", "group", "voice") else "chat")
            local = None
            if text.strip().lower() in ("new conversation", "start over", "reset"):
                self.session, local = None, "Starting fresh."
            ctx = "" if local else self.use_chat(text, "typed")
            if not local and getattr(self, "from_robot", None):
                ctx += f"[{self.from_robot} said this to you in the group chat, not G.] "
            self.raw_text = text
            kept, before = len(tars_choices.lines()), self.recent[-1:]
            try:
                reply, _ = (local, None) if local else self.ask_claude(ctx + text)
            finally:
                self.raw_text = None
            if not local and reply and not quiet(reply):
                self.keep_choice(text, reply, kept, before)
            reply, emotion = split_emotion(reply or "")
            reply = not_their_lines(reply)
            if not reply or quiet(reply):
                return None
            self.wait_for_others()
            tars_transcript.write(tars_robot.NAME, reply, "pc")
            self.speak_here(reply, emotion)
            self.pass_on_group(reply)
            return reply

    def speak_here(self, reply, emotion=None):
        """His body's off: say the reply on the PC's speakers (Voices on the PC, unless muted)."""
        try:
            import tars_pc_voice
            s = tars_pc_voice.settings()
            if s["voice_here"] and not s["voice_muted"]:
                if tars_client_turns():               # leave a note, so the other robot's
                    import tars_turns                 # fillers don't land on this reply
                    tars_turns.before_speaking(spoken(reply))
                tars_pc_voice.speak(spoken(reply), emotion, tars_voices.speed("replies"))
        except Exception as e:  # noqa: BLE001 - no voice is no reason to lose the reply
            print(f"(Couldn't speak on the PC: {e})", flush=True)

    def claude_once(self, prompt, system, allowed=ALLOWED, denied=DENIED, session=None,
                    max_turns=None, timeout=CLAUDE_TIMEOUT_S, model=None, env_extra=None,
                    on_tool=None):
        """Run Claude Code once. Returns (reply, None), or (None, what went wrong).
        on_tool(name) is called as Claude reaches for each tool, when streaming is available."""
        if not self.claude:
            return None, "can't find Claude Code on this PC"
        # Windows caps a command line at about 32,000 characters, and the nightly review sends a
        # whole day's transcript: long prompts go in through stdin instead
        stdin_text = prompt if len(prompt) > LONG_PROMPT else None
        cmd = [self.claude, "-p"] + ([] if stdin_text else [prompt]) + ["--output-format", "json",
               "--append-system-prompt", system,
               "--strict-mcp-config", "--mcp-config", os.path.join(CLAUDE_HOME, ".mcp.json"),
               "--allowedTools", allowed, "--disallowedTools", denied]
        if session:
            cmd += ["--resume", session]
        if max_turns:
            cmd += ["--max-turns", str(max_turns)]
        if model:
            cmd += ["--model", model]
        env = {**os.environ, "TARS_URL": getattr(self.tars, "primary", self.tars.url),
               tars_client_backup_env(): ",".join([u for u in [self.tars.url, *getattr(self.tars, "backups", [])]
                                            if u != getattr(self.tars, "primary", None)]),
               **(env_extra or {})}
        self.last_timing = None
        tars_local.mark("claude", model or voice_model() or None, True)
        try:
            return self._claude_run(cmd, env, timeout, on_tool, stdin_text)
        finally:
            tars_local.mark("claude", None, False)

    def _claude_run(self, cmd, env, timeout, on_tool, stdin_text=None):
        if on_tool and self.stream:
            i = cmd.index("--output-format")
            cmd[i + 1:i + 2] = ["stream-json", "--verbose"]
            out, extra = None, []
            t0, ready, model, tools = time.monotonic(), None, None, []
            try:
                more = {"input": stdin_text} if stdin_text is not None else {}
                for line in self.stream(cmd, cwd=CLAUDE_HOME, env=env, timeout=timeout, **more):
                    try:
                        event = json.loads(line)
                    except ValueError:
                        extra.append(line)
                        continue
                    if event.get("type") == "system" and ready is None:
                        ready, model = time.monotonic() - t0, event.get("model")
                        tars_local.mark("claude", model, True)
                    if event.get("type") == "assistant":
                        for block in (event.get("message") or {}).get("content") or []:
                            if isinstance(block, dict) and block.get("type") == "tool_use":
                                name = block.get("name", "")
                                tools.append(f"{name.replace('mcp__tars__', '')} @{time.monotonic() - t0:.1f}s")
                                on_tool(name)
                    elif event.get("type") == "result" or ("result" in event and "type" not in event):
                        out = event
            except subprocess.TimeoutExpired:
                return None, "timed out"
            total = time.monotonic() - t0
            self.last_timing = {"total_s": round(total, 1), "start_s": round(ready or 0, 1),
                                "model": model, "tools": tools}
            try:
                import tars_health
                failed = out is None or out.get("is_error")
                tars_health.record_claude_call(
                    not failed, None if not failed else str((out or {}).get("result") or "no answer")[:200],
                    model, round(total, 1))
            except Exception:  # noqa: BLE001
                pass
            print(f"[timing] {total:.1f} s in all: Claude Code started in {ready or 0:.1f} s"
                  f" ({model or 'model ?'}); tools: {', '.join(tools) or 'none'}", flush=True)
            if out is None:
                return None, "\n".join(extra).strip() or "no reply"
        else:
            try:
                extra_kw = {"creationflags": NO_WINDOW} if NO_WINDOW and self.run is subprocess.run else {}
                if stdin_text is not None:
                    extra_kw["input"] = stdin_text
                r = self.run(cmd, cwd=CLAUDE_HOME, capture_output=True, text=True, encoding="utf-8",
                             timeout=timeout, env=env, **extra_kw)
            except subprocess.TimeoutExpired:
                return None, "timed out"
            try:
                out = json.loads(r.stdout)
            except ValueError:
                return None, f"{r.stdout}\n{r.stderr}".strip() or "no reply"
        if out.get("is_error"):
            return None, str(out.get("result") or out.get("subtype") or "error")
        self.last_session = out.get("session_id")
        return out.get("result") or "", None

    def ask_local(self, text, persona):
        """Try his own mind first. Returns the reply, or None to hand over to Claude."""
        self.local_outcome = ("local_down", None)
        if not self.local.ready():
            return None
        # Route on the message itself, not the chat history and notes in front of it (an old
        # "walk" or "turn" in the history sent everything to Claude).
        said = getattr(self, "raw_text", None) or text
        if tars_local.needs_claude(said):
            m = tars_local.NEEDS_CLAUDE.search(said)
            print(f"(needs Claude: \"{m.group(0) if m else '?'}\")", flush=True)
            self.local_outcome = ("routed", None)
            return None
        system = (now_line() + tars_local.LOCAL_RULES + self.persona_prompt(persona) + "\n"
                  + tars_settings.humor_examples(persona.get("humor", 75)) + "\n"
                  + tars_memory.for_prompt() + tars_choices.FOR_PROMPT + tars_inner.for_prompt() + tars_wonder.for_prompt()
                  + self.known_problems()
                  + tars_training.for_prompt(said))       # his Claude answers to questions like this
        # only what someone really said to him: his hello says "your call" too, and he sat thinking
        # that over for half a minute at every power-on (Dec 29)
        his = tars_choices.up_to_him(getattr(self, "raw_text", None) or "") and not getattr(self, "from_robot", None)
        if his:                            # his own pick: he thinks it over first, instead of blurting
            system += tars_choices.THINK_IT_OVER
            print("(up to him: thinking it over)", flush=True)
        self.fillers.start(persona, tars_voices.filler_wait())
        self.thinking = True
        try:
            if getattr(self, "local_tools", True):
                url = self.tars.url
                kw = dict(**({"think": True} if his else {}), history=self.recent, tools=tars_local_tools.schemas(url) + [tars_explore.TOOL],
                          run_tool=self.run_tool,
                          on_tool=lambda n: self.fillers.tool("mcp__tars__" + n))
                reply, problem, used = self.local.ask_with_tools(text, system, **kw)
                if not problem and (tars_local.claims_travel(reply, used)
                                    or not used and tars_local.claims_action(reply)) \
                        and not tars_local.escalated(reply) and not getattr(self, "from_robot", None):
                    # it said it did something without doing it: one more try, told so
                    print(f"(local mind claimed without a tool: {reply[:60]}; asking it again)", flush=True)
                    first = reply
                    reply, problem, used = self.local.ask_with_tools(
                        text, system, follow_up=[{"role": "assistant", "content": first},
                                                 {"role": "user", "content": tars_local.NUDGE}], **kw)
            else:
                (reply, problem), used = self.local.ask(text, system, history=self.recent), []
        finally:
            self.thinking = False
            self.fillers.stop()
        if problem:
            print(f"(local mind: {problem}; asking Claude)", flush=True)
            return None
        if tars_local.escalated(reply):
            print("(local mind handed this to Claude)", flush=True)
            self.local_outcome = ("handed_over", None)
            return None
        if tars_local.claims_action(reply) and not used and not getattr(self, "from_robot", None):
            # (claims are fine after a real tool call, and in banter with the other robot)
            self.local_outcome = ("claimed", reply)
            print(f"(local mind claimed something it can't do, so Claude answers: {reply[:80]})", flush=True)
            return None
        return reply

    def local_fallback(self, text, persona, problem):
        """Claude couldn't answer (usage limit, no internet, timed out): his own mind does its
        best rather than going quiet."""
        if not self.local.ready():
            return None
        why = ("you've hit the usage limit on G's Claude plan"
               if any(w in problem.lower() for w in tars_idle.LIMIT_WORDS) else "Claude can't be reached")
        system = (now_line() + tars_local.LOCAL_RULES + tars_local.ON_YOUR_OWN.format(why=why)
                  + self.persona_prompt(persona) + "\n"
                  + tars_settings.humor_examples(persona.get("humor", 75)) + "\n" + tars_memory.for_prompt())
        reply, err = self.local.ask(text, system, history=self.recent)
        if err or tars_local.escalated(reply):
            return None
        print(f"(Claude failed: {problem[:80]}; answered by the local mind)", flush=True)
        self.last_turn = self.clock()
        self.turns += 1
        self.remember_turn(text, reply, by_claude=False)
        reply, _ = split_emotion(reply)
        return spoken(reply) or "Hmm.", tars_voices.get("replies")

    def remember_turn(self, g, reply, by_claude):
        try:
            import tars_usage
            tars_usage.count("claude" if by_claude else "local")
        except Exception:  # noqa: BLE001
            pass
        self.last_by_claude = by_claude
        self.recent = (self.recent + [(g, reply)])[-tars_local.HISTORY_TURNS:]
        self.unseen_by_claude = [] if by_claude else (self.unseen_by_claude + [(g, reply)])[-tars_local.HISTORY_TURNS:]

    def ask_claude(self, text):
        persona = self.current_persona()
        now = self.clock()
        if self.session_mode != persona["mode"] or now - self.last_turn > SESSION_IDLE_S:
            self.wrap_up()
            self.session = None
            self.recent, self.unseen_by_claude = [], []
        self.session_mode = persona["mode"]
        local = self.ask_local(text, persona)
        if local is not None:
            self.last_turn = now
            self.turns += 1
            self.remember_turn(text, local, by_claude=False)
            reply, emotion = split_emotion(local)
            # Same rule as Claude's: a mood tag counts, but his own mind over-tags, so it gets
            # at most one tagged reply in every three.
            recent = getattr(self, "local_moods", [])
            if emotion and any(recent[-2:]):
                emotion = None
            self.local_moods = (recent + [bool(emotion)])[-3:]
            return spoken(reply) or "Hmm.", emotion or tars_voices.get("replies")
        if not self.claude:
            return "I can't find Claude Code on this PC.", None
        asked = text
        if self.unseen_by_claude:              # catch Claude up on what his own mind answered
            lines = "\n".join(f"G: {g}\nYou: {t}" for g, t in self.unseen_by_claude)
            asked = ("(Earlier in this conversation, answered by your local mind on the PC:\n"
                     f"{lines})\n\n{text}")
        system = (now_line() + VOICE_RULES + self.persona_prompt(persona) + "\n" + tars_memory.RULES
                  + "\n" + tars_memory.for_prompt() + tars_choices.FOR_PROMPT
                  + tars_inner.for_prompt() + tars_wonder.for_prompt() + self.known_problems())
        self.fillers.start(persona, tars_voices.filler_wait())
        self.thinking = True
        try:
            reply, problem = self.claude_once(asked, system, session=self.session,
                                              on_tool=self.fillers.tool, model=voice_model())
        finally:
            self.thinking = False
            self.fillers.stop()
        if problem:
            fallback = self.local_fallback(text, persona, problem)
            if fallback:
                return fallback
        if problem == "timed out":
            self.session = None
            return "That took too long, sorry. Try asking again.", None
        if problem:
            print(f"Claude Code error: {problem}", flush=True)
            self.session = None
            if any(w in problem.lower() for w in tars_idle.LIMIT_WORDS):
                return "I've hit the usage limit on your Claude plan for now.", None
            return "Something went wrong reaching Claude. Check the window on the PC.", None
        self.session = self.last_session
        self.session_mode = persona["mode"]
        self.last_turn = now
        self.turns += 1
        self.save_conversation()
        why, local_said = getattr(self, "local_outcome", ("local_down", None))
        try:                                       # an example for teaching the local mind later
            tars_training.save(text, reply, why, history=self.recent, mode=persona["mode"],
                               tools=(getattr(self, "last_timing", None) or {}).get("tools", ()),
                               local_said=local_said)
        except Exception:  # noqa: BLE001 - never let saving an example break a reply
            pass
        self.remember_turn(text, reply, by_claude=True)
        reply, emotion = split_emotion(reply)
        return spoken(reply) or "Hmm.", emotion or tars_voices.get("replies")

    def dream_ask(self, prompt):
        """One quiet Claude call for the nightly memory tidy: no body, no tools needed."""
        system = (f"You are Claude, the mind of the {tars_robot.NAME} robot G built, tidying your own memory "
                  f"overnight. Same memory in Claude mode and {tars_robot.NAME} mode.\n" + tars_memory.RULES)
        if self.local.ready():
            reply, problem = self.local.ask(prompt, system, think=True,
                                            timeout=tars_local.NIGHT_TIMEOUT_S)
            if not problem and reply and not tars_local.escalated(reply):
                return reply, None
        return self.claude_once(prompt, system, allowed="mcp__tars__recall", max_turns=2)

    def greet(self):
        """He speaks first when the program starts, like Start TARS.bat does."""
        import datetime as dt
        today = dt.datetime.now()
        # the local mind sometimes guessed the day ("since it's Thursday" on a Saturday): spell it out
        prompt = (GREETING + f" (Today is {today:%A}, {today:%B} {today.day}. Don't guess the day "
                  "from your notes or diary: those are from other days.)")
        watch = getattr(self, "health", None)
        if watch is not None:                      # check himself over as he wakes up
            try:
                import tars_health
                watch.latest = tars_health.all_checks(watch.tars)
                watch.last_check = watch.clock()
                watch.known = {c["part"] for c in tars_health.problems(watch.latest)}
                if watch.problem_lines():
                    prompt += (" (Your self-check as you started found these not working: "
                               f"{watch.problem_lines()}. If any of it matters, mention it briefly.)")
            except Exception:  # noqa: BLE001
                pass
        try:                                       # his own mind: ready to train, or how it did
            import tars_mind
            told = tars_mind.news()
            if told:
                prompt += (" (News about your own mind to tell G, in a sentence or two in your own "
                           f"words: {told})")
        except Exception:  # noqa: BLE001
            pass
        with self.lock:
            reply, emotion = self.ask_claude(prompt)
            reply, tag = split_emotion(reply or "")
            emotion = emotion or tag
            print(f"TARS:   {reply}", flush=True)
            try:
                self.say_when_back(reply, emotion)
            except TarsError:
                tars_transcript.write(tars_robot.NAME, reply, "said")   # couldn't reach him: still show it
                raise
            return reply

    def say_when_back(self, text, emotion=None, wait_s=120.0, every_s=5.0, sleep=time.sleep):
        """Say it, and if he's mid-restart (both sides restart together after an update, and
        the PC is often up first), wait for him to come back and say it then."""
        waited = 0.0
        while True:
            try:
                return self.tars.say(text, emotion)
            except TarsError:
                if waited >= wait_s:
                    raise
                sleep(every_s)
                waited += every_s

    def wrap_up(self):
        """When a conversation ends, TARS writes a line or two about it in his diary, so he
        remembers the big picture and not only the notes he chose to save. Only for real
        conversations (two or more exchanges), since each one is a Claude call."""
        session, turns, self.turns = self.session, self.turns, 0
        recent, self.recent, self.unseen_by_claude = self.recent, [], []
        self.save_conversation(clear=True)
        if turns < 2 or not (session or recent):
            return None
        try:
            persona = self.tars.persona()
        except TarsError:
            persona = {"mode": self.session_mode or "claude", "honesty": 90, "humor": 75}
        system = self.persona_prompt(persona) + "\n" + tars_memory.RULES
        reply, problem = None, "no local mind"
        if recent and self.local.ready():       # his own mind saw the whole thing (or most of it)
            reply, problem = self.local.ask(WRAP_UP, system, history=recent, think=True,
                                            timeout=tars_local.NIGHT_TIMEOUT_S)
            if not problem and tars_local.escalated(reply):
                problem = "handed over"
        if problem and session:
            reply, problem = self.claude_once(WRAP_UP, system, allowed="mcp__tars__recall",
                                              session=session, max_turns=2)
        self.session = None
        if problem or not reply or reply.strip().upper().strip(".") == "NOTHING":
            return None
        entry = spoken(reply)
        tars_memory.diary_add(entry)
        print(f"(diary: {entry})", flush=True)
        return entry

    def handle(self, text, how=None):
        with self.lock:
            return self._handle(text, how)

    def _handle(self, text, how=None):
        """One message. Said while he's exploring: "stop" ends it at once; anything else holds
        him still while he answers, and what G said steers him when he carries on."""
        t = re.sub(r"[^a-z0-9 ]", "", str(text).lower())
        out = self.practicing() or self.explorer
        if not out.active() or (not self.robot_said(text) and tars_explore.wants_stop(t)):
            return self._answer(text, how)
        hint = None if self.robot_said(text) else text
        out.pause()
        try:
            return self._answer(text, how)
        finally:                                    # a voice reply leaves the mic open a while
            out.resume(9.0 if how == "voice" else 2.0, hint)

    def _answer(self, text, how=None):
        self.last_handled = self.clock()
        print(f"\nYou:    {text}", flush=True)
        local = self.local_command(text)
        if local:
            reply, emotion = local
        else:
            try:
                self.tars.show("…", 300)          # "thinking" on TARS's screen
            except TarsError:
                pass
            ctx = self.use_chat(text, how)
            note = HOW_NOTES["voice"] if self.chat == "live" else HOW_NOTES.get(how, "")
            if self.from_robot:
                note = f"[{self.from_robot} said this to you in the group chat, not G.] "
            if self.explorer.active():
                note += ("[You're out exploring on your own and have stopped to answer. You'll carry on "
                         "by yourself afterwards, following what's said here, so don't ask to continue.] ")
            self.raw_text = text
            kept, before = len(tars_choices.lines()), self.recent[-1:]
            try:
                reply, emotion = self.ask_claude(ctx + note + getattr(self, "speaker_note", "") + text)
            finally:
                self.raw_text = None
            reply = not_their_lines(reply)
            self.took_in(text, reply)
            if reply and quiet(reply):
                print("TARS:   (nothing to add)", flush=True)
                return None, None
            self.keep_choice(text, reply, kept, before)
            try:
                self.tars.show("", 1)
            except TarsError:
                pass
        if reply is None:                      # TARS is shutting down or dozing off, and said so
            print("TARS:   (goodnight)", flush=True)
            return reply, emotion
        if reply == "":                        # he answered with a sound effect
            print("TARS:   (played a sound)", flush=True)
            if how == "voice":
                self.keep_listening()
            return reply, emotion
        print(f"TARS:   {reply}", flush=True)
        self.wait_for_others()
        try:
            self.say_as("replies", reply, emotion)
        except TarsError:
            tars_transcript.write(tars_robot.NAME, reply, "said")   # couldn't reach him: still show it
            raise
        if how == "voice":
            self.pass_on_live(text)
            self.keep_listening()
        self.pass_on_group(reply)
        return reply, emotion

    def took_in(self, text, reply):
        """What an exchange with G leaves behind: a kind word, or him having asked to go out."""
        if self.from_robot:
            return
        if tars_inner.WELL_DONE.search(text):
            tars_inner.felt("G said something kind to you", 1)
        self.note_asked_to_go(reply)

    def keep_choice(self, text, reply, kept, before=()):
        """If that left him a choice and he didn't note it himself, his own mind reads the exchange
        back in the background and keeps it (tars_choices). kept: how many he had before it."""
        if self.from_robot or not tars_choices.worth_reading(text, reply) \
                or len(tars_choices.lines()) != kept or not self.local.ready():
            return None

        def go():
            try:
                tars_choices.note_from(text, reply, self.local, tars_robot.NAME,
                                       "\n".join(f"G: {g}\n{tars_robot.NAME}: {t}" for g, t in before))
            except Exception as e:  # noqa: BLE001 - never let this get in the way of talking
                print(f"(couldn't keep that choice: {e!r})", flush=True)
        t = threading.Thread(target=go, daemon=True)
        t.start()
        return t

    def wait_for_others(self, limit_s=45.0):
        """In a shared chat (Both, Live), wait until the other robot has finished speaking
        before he talks, so they never talk over each other. His body reports when its speaker
        is done; a robot with no body yet is never "speaking"."""
        if getattr(self, "chat", None) not in ("both", "live"):
            return
        import tars_chat_app as chat_app
        others = [k for k in tars_robot.ROBOTS if k != tars_robot.KEY and chat_app.sibling_on(k)]
        deadline = time.monotonic() + limit_s
        for key in others:
            while time.monotonic() < deadline:
                try:
                    if not chat_app._local_json(chat_app.sibling_port(key), "/api/speaking",
                                                timeout=3).get("speaking"):
                        break
                except Exception:  # noqa: BLE001 - his brain's not answering: don't hold up
                    break
                time.sleep(0.4)

    def pass_on_group(self, reply):
        """In the group chat, a reply to the other robot (his name in it, or any reply when he's
        the one who spoke to us: people don't keep saying each other's names) goes to him, so they can talk among themselves for as long as they
        like, until one of them has nothing to add or G presses Interrupt. Turns on their own
        minds are free and unlimited; only Claude's are capped (CLAUDE_ROBOT_TURNS per
        conversation), so they don't run through G's plan talking to each other."""
        if self.chat != "both" or not reply:
            return
        if getattr(self, "hushed_at", None) is not None and self.hushed_at >= self.got_at:
            return
        turn = getattr(self, "robot_turn", 0) + 1
        claude = getattr(self, "robot_claude", 0) + (1 if getattr(self, "last_by_claude", False) else 0)
        if claude >= CLAUDE_ROBOT_TURNS or turn > SAFETY_TURNS:
            print(f"(robot chat stops: {claude} of {CLAUDE_ROBOT_TURNS} Claude turns used)", flush=True)
            return
        import tars_chat_app as chat_app
        for key, r in tars_robot.ROBOTS.items():
            if key == tars_robot.KEY or not chat_app.sibling_on(key):
                continue
            named = re.search(rf"\b{r['name']}\b", reply, re.I)
            if not (named or getattr(self, "from_robot", None) == r["name"]):
                continue                   # not talking with him: G's question, answered for G
            body = {"text": reply, "chat": "both", "via": "group", "who": tars_robot.NAME, "turn": turn,
                    "claude_turns": claude,
                    "note": f"{tars_robot.NAME} and you are talking in the group chat (turn {turn}); G is "
                            f"reading and can join in or interrupt. Reply to {tars_robot.NAME} if you have "
                            "something to say; go wherever the conversation takes you. If it has run its "
                            "course, reply with just NOTHING."}

            def go(key=key, body=body):
                time.sleep(1.5)                       # a beat, so it reads like a conversation
                try:
                    chat_app._local_json(chat_app.sibling_port(key), "/api/send", body, timeout=5)
                except Exception as e:  # noqa: BLE001
                    print(f"(couldn't pass that on to {key.upper()}: {e!r})", flush=True)
            threading.Thread(target=go, daemon=True).start()

    def pass_on_live(self, text):
        """Said out loud to all of them ("what do you two think?"): he's answered, now the
        others hear it too and answer after him."""
        import tars_chat_app as chat_app
        if not chat_app.BOTH_ANY.search(text):
            return
        for key in tars_robot.ROBOTS:
            if key == tars_robot.KEY or not chat_app.sibling_on(key):
                continue
            def go(key=key):
                try:
                    chat_app._local_json(chat_app.sibling_port(key), "/api/send", {
                        "text": text, "chat": "live", "via": "voice",
                        "note": f"G said this out loud to all of you; {tars_robot.NAME} has answered. "
                                "Add your own reply; don't repeat him."}, timeout=5)
                except Exception as e:  # noqa: BLE001
                    print(f"(couldn't pass that on to {key.upper()}: {e!r})", flush=True)
            threading.Thread(target=go, daemon=True).start()

    def keep_listening(self):
        """After a spoken answer, the mic stays open a few seconds for G's next line, so a
        conversation doesn't need "Hey TARS" every time. Nothing said: back to the wake word."""
        try:
            import tars_start
            seconds = float(tars_start.load_settings().get("follow_up_seconds", 8) or 0)
        except Exception:  # noqa: BLE001
            seconds = 8.0
        if seconds > 0:
            try:
                self.tars.listen_again(seconds)
            except (TarsError, AttributeError):
                pass                              # older body code: just the wake word, as before


ASKED_TO_GO_S = 10 * 60  # a yes this long after he asked to go still counts
WARM_WAIT_S = 90
EXPLORE_WONDER = 4       # how badly he wants to know something left over from a walk (tars_wonder)
CLAUDE_ROBOT_TURNS = 6   # robot-to-robot turns Claude may answer per conversation (their own minds: no limit)
SAFETY_TURNS = 500       # only so a stuck loop can't run forever unnoticed


def not_their_lines(reply):
    """In a shared chat his own mind sometimes copies the other robot's line ("TARS: I am aware
    ..."). Drop a leading "OTHER NAME:" and the line of his it repeats."""
    if not reply:
        return reply
    for key, r in tars_robot.ROBOTS.items():
        if key == tars_robot.KEY:
            continue
        m = re.match(rf"\s*{r['name']}\s*:\s*", reply, re.I)
        if not m:
            continue
        rest = reply[m.end():]
        try:
            theirs = [it["text"] for _, ln in tars_threads.all_rows()[-30:]
                      for it in [tars_threads.parse(ln)] if it and it["who"] == r["name"]]
        except Exception:  # noqa: BLE001
            theirs = []
        for line in reversed(theirs):
            if rest.startswith(line):
                rest = rest[len(line):]
                break
        reply = rest.strip()
    return reply


def quiet(reply):
    """He chose to say nothing ("NOTHING"), e.g. when a chat with the other robot is done."""
    return reply.strip().strip(".!").upper() == "NOTHING"


# Tells TARS how a message reached him, so he never has to guess whether G spoke or typed.
HOW_NOTES = {
    "voice": "[Said out loud and heard through your mic (after \"Hey TARS\", or straight after "
             "your last spoken answer, since you keep listening a few seconds then); it was turned "
             "into text, so odd words may be mishearings.] ",
    "typed": "[Typed in the chat window.] ",
}

# "set your speed to 120 percent", "speaking speed 90", "set your talking pace to 110"
SPEED_COMMAND = (r"(?:(?:set|change|turn|put|make) )?(?:your |the )?(?:speaking |talking |voice )?"
                 r"(?:speed|pace|talking speed|speech speed)(?: to| at)? (\d{1,3})(?: percent)?")

# "set your volume to 50 percent", "mic level 80", "turn your microphone sensitivity to 70"
LEVEL_COMMAND = (r"(?:(?:set|change|turn|put|make) )?(?:your |the )?"
                 r"(volume|speaker volume|speaker|speakers|sound|voice volume|"
                 r"mic|mike|microphone|mic level|mike level|microphone level|mic sensitivity|"
                 r"microphone sensitivity|mic volume|microphone volume|mic gain|ears|hearing)"
                 r"(?: level| setting| volume)?(?: to| at| up to| down to)? (\d{1,3})(?: percent)?")

LOCK_PORT = tars_robot.LOCK_PORT    # only one voice program per robot (see single_instance)
OFF_AFTER_S = 60                   # this long without reaching TARS means his power is off
UPDATED_EXIT = 3                   # "new code installed, start me again"
ALREADY_EXIT = 4                   # "another copy still has the lock": the tray tries again
NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # run Claude Code without flashing a window


def single_instance():
    """Hold a local port as a lock, so two copies never both answer "Hey TARS". A copy that's
    running can be asked to quit by connecting and sending "quit"."""
    import socket
    import threading
    srv = socket.socket()
    try:
        srv.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        return None
    srv.listen(1)

    def serve():
        while True:
            conn, _ = srv.accept()
            with conn:
                ask = conn.recv(16).strip()
                if ask == b"quit":
                    print("Asked to stop. Bye.", flush=True)
                    os._exit(0)
                if ask == b"restart":
                    print("Restarting on the new code.", flush=True)
                    os._exit(UPDATED_EXIT)
    threading.Thread(target=serve, daemon=True).start()
    return srv


def _tell_running_copy(what):
    import socket
    try:
        with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=3) as c:
            c.sendall(what)
        return True
    except OSError:
        return False


def stop_running_copy():
    return _tell_running_copy(b"quit")


def restart_running_copy():
    return _tell_running_copy(b"restart")


def warm_up():
    """Get his mind and his hearing onto the graphics card before anyone's waiting on them. After a
    day off, his mind took 45 s to load, and that was the wait for his hello (Dec 29). Runs on its own."""
    def go():
        try:
            tars_local.MIND.load()
        except Exception as e:  # noqa: BLE001 - then it loads at the first question, as before
            print(f"(couldn't get his mind ready early: {e!r})", flush=True)
        try:
            import tars_hearing
            tars_hearing.model()
        except Exception as e:  # noqa: BLE001
            print(f"(couldn't get his hearing ready early: {e!r})", flush=True)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


def pi_is_up(url, timeout=1.0):
    """The Pi's on the network, though his program may not be answering yet: he's being switched on."""
    import socket
    from urllib.parse import urlparse
    try:
        with socket.create_connection((urlparse(url).hostname, 22), timeout=timeout):
            return True
    except ConnectionRefusedError:
        return True
    except OSError:
        return False


def wait_for_tars(tars, quiet=False, meanwhile=None, waking=None):
    """Block until TARS answers. Returns the latest heard id. `meanwhile` runs between tries
    (the nightly memory tidy doesn't need his body)."""
    said = woken = False
    while True:
        try:
            after, _, _ = tars.next_heard(10**9, wait=0)   # skip anything said before we started
            return after
        except TarsError as e:
            if not said:
                print(f"Waiting for {tars_robot.ROBOTS[tars_robot.KEY]['name']} to be switched on..." if quiet else f"  {e}  Retrying.", flush=True)
                said = True
                try:                             # his body's off: lines go to the PC speakers
                    import tars_pc_voice         # straight away, not after a wasted try each
                    tars_pc_voice.note_body(False, tars)
                except Exception:  # noqa: BLE001
                    pass
            if waking and not woken and pi_is_up(tars.url):
                woken = True
                waking()
            if meanwhile:
                try:
                    meanwhile()
                except Exception as err:  # noqa: BLE001 - keep waiting
                    print(f"({err})", flush=True)
            time.sleep(5 if woken or not quiet else 20)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    always = "--always" in argv
    tars = Tars()
    voice = Voice(tars)
    if not voice.claude:
        print("Can't find Claude Code. Install it first (see brain/README.md).")
        return 1
    voice.idle = tars_idle.Idle(Tars(tars.url, tars.token, idle=True), voice)
    def dream_log(message):
        print(message, flush=True)
        tars_transcript.write(tars_robot.NAME, message, "dream")
    voice.dream = tars_dream.Dreamer(voice.dream_ask, log=dream_log)
    import tars_wake_learn
    voice.wake_trainer = tars_wake_learn.Trainer(tars, log=dream_log)
    import tars_backup
    voice.backup = tars_backup.Nightly(Tars(tars.url, tars.token, idle=True))   # nightly to OneDrive
    import tars_pilog
    voice.pi_log = tars_pilog.PiLog(Tars(tars.url, tars.token, idle=True))   # Pi's log -> pi.log
    if "--idle-now" in argv:
        # Test mode: one idle moment right now, whatever the timer, quiet hours, daily cap or
        # on/off switch say. It still won't interrupt him if he's listening, talking or moving.
        print(f"Idle moment test: asking Claude (TARS at {tars.url})...", flush=True)
        result = voice.idle.run_once(test=True)
        print(f"Result: {result}. Log: {os.path.join(tars_idle.FOLDER, 'idle-log.txt')}")
        return 0
    lock = single_instance()
    if lock is None:
        name = tars_robot.ROBOTS[tars_robot.KEY]["name"]
        print(f"{name}'s voice program is already running (in the background, if you set him to run\n"
              "always). He's listening already; there's nothing more to start.", flush=True)
        return ALREADY_EXIT if always else 0
    voice.restore_conversation()     # a conversation the brain was in when it last stopped
    import tars_pc_voice
    tars_pc_voice.install()          # body off: he talks through the PC's speakers instead
    import tars_client as _tc
    _tc.TURNS = True                 # take turns out loud with the other robot (tars_turns)
    os.environ["TARS_TURNS"] = "1"   # and so do the tools Claude runs (tars_mcp, a child process)
    import tars_health
    voice.health = tars_health.Watch(voice, Tars(tars.url, tars.token, idle=True))
    import tars_chat_app
    voice.chat_app = tars_chat_app.start(voice, Tars(tars.url, tars.token, idle=True))
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        print("Note: speech-to-text isn't installed, so only typed questions from the phone page\n"
              "will work. To use your voice: pip install faster-whisper\n")
    print(f"Connecting to {tars_robot.ROBOTS[tars_robot.KEY]['name']}'s body at {tars.url} ...", flush=True)
    first = True
    while True:
        def meanwhile():                 # while his body's off: chats on the PC still get diaried
            voice.quiet_check()
            voice.ask_urgent()           # body's off: it shows in the chat window instead
            voice.dream.tick()
        warm = []
        after = wait_for_tars(tars, quiet=always, meanwhile=meanwhile if always else None,
                              waking=lambda: warm.append(warm_up()))
        if always and not first:
            # He's just been switched on again: pick up any new code first, as the Pi does.
            import tars_start
            if tars_start.update():
                return UPDATED_EXIT
        first = False
        try:
            import tars_pc_voice
            tars_pc_voice.note_body(True)        # he's on: lines go to his body again
            tars_pc_voice.sync_mood_speeds(tars)  # Endurance's mood speeds, on him and the PC
        except Exception:  # noqa: BLE001
            pass
        fresh = just_switched_on(tars)           # a real power-on, or only the PC brain restarting?
        if always:
            tars_transcript.write("PC", "TARS switched on and connected." if fresh
                                  else "PC brain connected to TARS.", "event")
            if not getattr(voice, "recorder", None):
                voice.recorder = tars_transcript.Recorder(Tars(tars.url, tars.token, idle=True))
                voice.recorder.start()
            try:
                if fresh:
                    tars.persona(mode="tars")          # every power-on starts in TARS mode
            except TarsError:
                pass
            try:
                import tars_start
                settings = tars_start.load_settings()
                if settings["open_transcript_window_on_power_on"]:
                    tars_start.open_transcript_window()   # the transcript window opens with him
                if settings["open_chat_on_power_on"]:
                    tars_start.open_chat_window()      # the chat window opens with him
            except Exception as e:  # noqa: BLE001 - no window is no reason to stop
                print(f"(Couldn't open the chat window: {e})", flush=True)
        print(f"Ready. Say \"Hey TARS\", or type in \"Ask something\" on the phone page. Ctrl+C to quit.\n"
              f"Mode: {voice.current_persona().get('mode')}.  {voice.idle.status_line()}", flush=True)
        if always and not warm:
            warm.append(warm_up())
        if "--no-greeting" not in argv and fresh:
            try:
                for t in warm:
                    t.join(WARM_WAIT_S)                # his mind first, then his hello
                voice.greet()
            except TarsError as e:
                print(f"(Couldn't say hello: {e})", flush=True)
        result = run_session(tars, voice, after, stop_when_off=always)
        if result != "off":
            return result
        print(f"{tars_robot.ROBOTS[tars_robot.KEY]['name']} is switched off. Waiting for him to come back.", flush=True)
        tars_transcript.write("PC", "TARS switched off (lost touch for a minute).", "event")


def just_switched_on(tars, within_s=300):
    """True if TARS's program started in the last few minutes (a real power-on), not when only
    the PC brain restarted while he was already running. Unknown (older Pi code): True."""
    try:
        up = tars.status().get("uptime_s")
    except TarsError:
        return False
    return up is None or up < within_s


def run_session(tars, voice, after, stop_when_off=False):
    """Listen and answer until Ctrl+C (returns 0), or, with stop_when_off, until TARS has been
    unreachable for a while because his power is off (returns "off")."""
    unreachable_since = None
    while True:
        try:
            # Check back sooner while he's itching to ask something.
            num, kind, payload = tars.next_heard(after, wait=8 if tars_wonder.urgent_to_ask() else 25)
            unreachable_since = None; run_session._last_said = None
            if kind is None:
                after = num   # latest on TARS (also catches up if TARS was restarted)
                voice.quiet_check()          # the conversation went quiet: diary it
                voice.ask_urgent()           # something he badly wants to know: ask it
                voice.check_self()           # something broke, or the battery's low: say so
                if voice.explorer.active() or voice.practicing():
                    voice.last_handled = voice.clock()     # busy walking: no idle moments
                else:
                    voice.idle.tick(last_voice_turn_s_ago=voice.clock() - voice.last_handled)
                if voice.dream:
                    voice.dream.tick(busy=bool(voice.session))
                if getattr(voice, "wake_trainer", None):
                    try:
                        voice.wake_trainer.tick(busy=bool(voice.session))   # learn G's "Hey TARS"
                    except Exception as e:  # noqa: BLE001
                        print(f"(wake word learning failed: {e!r})", flush=True)
                try:
                    voice.backup.tick(busy=bool(voice.session))   # his memory, off this drive
                except Exception as e:  # noqa: BLE001
                    print(f"(memory backup failed: {e!r})", flush=True)
                try:
                    voice.pi_log.tick()      # copy the Pi's new log lines next to brain.log
                except Exception as e:  # noqa: BLE001 - a log copy must never stop the brain
                    print(f"(copying the Pi's log failed: {e!r})", flush=True)
                continue
            after = num
            if kind == "wav":
                try:
                    text = transcribe(payload)
                except Exception as e:  # noqa: BLE001 - one bad recording mustn't stop the brain
                    print(f"(couldn't make out the recording: {e!r})", flush=True)
                    try:
                        tars.say("Sorry, I didn't catch that.")
                    except TarsError:
                        pass
                    continue
                if text is None:
                    tars.say("Speech recognition isn't installed on the PC yet.")
                    continue
                if text.strip().lower() in NOISE:
                    print("(heard nothing clear)", flush=True)
                    continue
                if voice.heard_himself(text):
                    print(f"(heard his own voice, ignored: {text[:60]})", flush=True)
                    continue
                other = voice.heard_other_robot(text)
                if other:                             # CASE on the PC speakers, not G
                    print(f"(heard {other} talking, ignored: {text[:60]})", flush=True)
                    continue
                if babble(text):
                    print(f"(heard noise made into words, ignored: {text[:60]})", flush=True)
                    continue
                who = "G"
                try:                                  # whose voice, if anyone's been learned
                    import tars_people
                    got = tars_people.who_is_speaking(wav_to_floats(payload))
                    voice.speaker_note = tars_people.speaker_note_for(got)
                    voice.speaker = got
                    if got is not None:
                        who = (got[0] if got[1] == "sure" else f"{got[0]}?") if got[0] else "Someone"
                except Exception as e:  # noqa: BLE001 - never let this stop a reply
                    print(f"(couldn't check whose voice: {e!r})", flush=True)
                try:
                    tars.note(who, text, "voice")       # what he heard, for the transcript
                except TarsError:
                    pass
            else:
                text = payload
            voice.handle(text, "voice" if kind == "wav" else "typed")
            voice.speaker_note, voice.speaker = "", None
        except TarsError as e:
            now = time.monotonic()
            unreachable_since = unreachable_since or now
            if stop_when_off and now - unreachable_since > OFF_AFTER_S:
                if voice.session:
                    voice.wrap_up()          # diary the conversation before he went dark
                return "off"
            said = starting_up_line(e)
            if said != getattr(run_session, "_last_said", None):   # once per kind, not every 5 s
                print(said, flush=True)
                run_session._last_said = said
            time.sleep(5)
        except KeyboardInterrupt:
            print("\nBye.")
            return 0


if __name__ == "__main__":
    sys.exit(main())
