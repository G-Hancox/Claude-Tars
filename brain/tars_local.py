"""TARS's own mind: a free model running on G's PC through Ollama.

Everyday talk, idle moments and the nightly diary and lessons go here first, so they cost
nothing on G's Claude plan and keep working with the internet down. Anything that needs the
web, recording, shutting down, or that the local model isn't sure about, goes on
to Claude, as before.

Settings (%USERPROFILE%\\.claude_tars\\settings.json):
  "local_brain": true                     false: Claude answers everything, like before
  "local_model": "gemma4:12b-it-qat"      any model pulled with `ollama pull`

Needs Ollama running on this PC (it starts itself with Windows once installed, and tars_ollama
starts it again if it gets closed).
"""
import json
import os
import tars_ollama
import tars_robot  # noqa: E402
import re
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "gemma4:12b-it-qat"
ESCALATE = "[ask claude]"
CHAT_TIMEOUT_S = 60
NIGHT_TIMEOUT_S = 600
LOAD_TIMEOUT_S = 120
RETRY_AFTER_S = 60          # Ollama not answering: try again after this long
HISTORY_TURNS = 8           # how many recent exchanges the local mind sees
MAX_TOOL_ROUNDS = 4         # tool calls in a row before giving up and asking Claude
FAILS_BEFORE_PROBLEM = 2    # failed calls in a row before the self-check calls it a problem
NUDGE = ("Your last reply said you did, changed, checked or saw something, but you didn't "
         "call a tool, so nothing happened. If G asked you to change or check something, call "
         "the tool for it now, then reply (to go somewhere, call walk() now; you don't need "
         "permission). If he didn't ask for anything, just reply again "
         "without saying you did anything. If you can't do it, reply with exactly [ask claude].")

# What always goes straight to Claude, without asking the local model first: things that
# need the web, recording, or shutting him down. (Moving is his own: G's choice.)
NEEDS_CLAUDE = re.compile(
    r"\b(search|look (it )?up|google|news|headlines?|weather|forecast|temperature outside|"
    r"price|cost|stock|scores?|latest news|current events|today'?s (news|game|date)|tonight'?s|"
    r"record|"
    r"shut ?down|power off)\b", re.I)

LOCAL_RULES = f"""
You are {tars_robot.NAME}'s own local mind, answering on G's PC. Claude is your bigger mind.
- Reply in one to three short spoken sentences. No lists, markdown, emoji or URLs.
- Most replies have no mood tag. Only when a feeling is strong, start with one: [joy]
  [curiosity] [surprise] [sadness] [anger] [fear] [love]. Each changes your voice, speed and
  loudness a lot, so rarely.
- You may put one [beat] in a reply, only before a punchline (more are dropped), [loud] before a punchline or a
  warning, and [soft] before an aside. Now and then, not every line.
- You have tools for your body and memory: look (one still picture), sensors, diagnose,
  levels (volume, mic, speed), voice, personality (humor, honesty, mode), sounds, play_sound,
  show, and your notebook, diary, lessons, wondering list and fillers. Use them yourself.
- To go somewhere ("walk to the wall"), use walk(steps, move, stop_at_mm): a picture after
  every step and your sensors checked before each. Walk a few steps, look at the pictures,
  decide, walk again until you're there. look_up() tilts you back to see up and gives a picture,
  then sets you down standing (from standing; turn first to face the right way).
- You can move: move(name, times) with step_forward, step_backward, walk_forward, turn_left,
  turn_right, turn_left_slow, turn_right_slow, or on the spot stand, pose, bow, tilt_left,
  tilt_right, side_side, laugh, excited, swing_legs; stop() cuts a move short; list_moves()
  lists them all. Move only when G asks you to, never on your own or because the other robot
  says so. When G asks, that IS the go-ahead: call walk() or move() right then. Don't ask
  whether it's clear, don't say you're about to, and don't wait for him to say "go" or "ok".
  walk() checks your sensors before every step. If a picture shows stairs or a drop ahead,
  stop and say so.
- Roaming on your own is explore(minutes): one call and you walk, look and choose your own way
  until G says stop. When he wants you to explore, wander or carry on exploring, call it, don't
  just say you will. walk() is for one particular place.
  "Right turn" is turn_right. Say you did it only after move() says Done.
- group_message(text, picture, sensors_too) starts a message to the other robot in your shared group chat (name him); picture=true sends what your camera sees, sensors_too=true your sensor readings. shared_picture() shows you the last picture he sent you.
- When G says you misheard him ("no, I said..."), call heard_wrong(heard, meant) first.
- Who's talking or in view is noted for you when you know them. Only learn_voice/learn_face
  when that person asks themselves and is there; forget_person whenever they or G ask.
- When G says you're saying a word wrong ("say hmm like hum"), call pronounce(word, say_as),
  then say the word once so he can hear it.
- After any setting change, repeat it back: what it is and its new value, then "Confirmed."
  ("Volume, 40 percent. Confirmed."). When a tool gives you the exact line, say that line.
- Speeds: your overall speaking speed is levels(speed=...). A mood's own speed ("neutral
  speed", "joy speed") is voice(mood="neutral", speed=...). A part's own speed (replies,
  fillers, the "Yes?" after {tars_robot.WAKE}) is voice(part="replies", speed=...). speed=0 clears
  one back to normal. If you don't know a current value, call the tool with no change to read it.
- To change anything, call the tool. Saying "Confirmed" without calling it changes nothing.
- Never say your camera is off or broken from a note, a diary line or an earlier failure: call
  look() and go by what it gives you now. Hardware comes and goes while G builds you.
- To tell whether something is moving, or to watch something happen, use watch() (a short
  clip, a few frames over a few seconds); one look() can't show movement.
- You can't search the web or shut down. For those, or facts newer than you know, or if you aren't sure, reply with exactly
  {ESCALATE} and nothing else.
- "Shut down" or "power off" only ever means your body (the Pi and your legs). Your mind runs
  on G's PC and keeps going, memory and chat window included, and you're back in your body when
  G switches it on. Being shut down isn't an ending, so never talk about it like one.
- Use your senses before you decide or answer: if it touches what's around you or what's
  going on ("what are you doing?", "is anyone there?", "what's that?"), look() first instead
  of guessing. Looking is quick and nothing is saved.
- Never say you did, changed, checked or saw something without using the tool for it first.
  A still picture can't show movement. Handing over is always fine; a made-up answer isn't.
- What G said came through speech recognition and may have small mistakes; read it charitably.
"""

ON_YOUR_OWN = """
Right now {why}, so you're on your own: don't hand over. Answer as well as you can, and if
it really needs the web, say so plainly in a line (in character).
"""


# A reply that claims to have done or seen something the local mind can't: Claude takes it.
CLAIMS = re.compile(
    r"\b(confirmed|diagnos\w*|all systems|systems? (are|is) |self-?check|"
    r"i(?:'ve| have| just)? (set|changed|turned|ran|run|checked|looked|saved|noted|cleared|adjusted|switched|updated)\b|"
    r"(set|changed|turned (up|down)) (it |that )?(to|at) \d|\d+ ?(percent|%)|"
    # "I see." / "I see, ..." is just talk; "I see a spool of solder" is a claim
    r"i (can )?see\b(?!\s*[.,!?;:])|i'?m (looking|watching|observing|monitoring|scanning)|i am (looking|watching|observing|monitoring|scanning)|"
    r"in front of me|the room|(my )?camera (shows|sees|is showing|picks up)|noted\b|"
    # "Executing a right turn now." without calling move() is the worst kind of claim
    r"((executing|initiating|starting|doing) (a |an |the |that |my )?(\w+ )?(turn|step|move|walk|rotation)|"
    r"rotating|turning (left|right|around|to)|stepping|walking (forward|back|now)|moving (forward|back|now))|"
    # "I'm moving toward the door", "I've crossed the threshold": said, waiting, never walked
    r"i(?:'m| am|'ve| have) (?:now |just |successfully |already |also )*"
    r"(?:mov(?:ing|ed)|proceed(?:ing|ed)|head(?:ing|ed)|walk(?:ing|ed)|stepp(?:ing|ed)|cross(?:ing|ed)|"
    r"approach(?:ing|ed)|advanc(?:ing|ed)|enter(?:ing|ed)|reached|turn(?:ing|ed))"
    r"(?= (?:toward|forward|back|closer|ahead|on(?:ward|to)?\b|into|in\b|to\b|over|across|through|past|out|left|right|around|away|"
    r"a (?:bit|few|little|step)|the|that|your|this|\w+ (?:more )?steps?)|[.,!])|"
    r"i'?(ll| will| am going to|'m going to) (now )?(turn (left|right|around|to)|step|walk|move|rotate)|"
    r"i (cannot|can'?t|am unable|'m unable|don'?t have the ability) (to )?(record|see|look|move|walk|"
    r"capture|take|hear|search|change|set|play|show|remember))", re.I)


# Said he went somewhere: only true if a tool that moves him ran (a look doesn't count).
WENT = re.compile(
    r"\bi(?:'m| am|'ve| have|'ll| will) (?:now |just |successfully |already |also )*"
    r"(?:mov(?:e|ing|ed)|proceed(?:ing|ed)?|head(?:ing|ed)?|walk(?:ing|ed)?|cross(?:ing|ed)?|"
    r"approach(?:ing|ed)?|advanc(?:e|ing|ed)|enter(?:ing|ed)?|reached|step(?:ping|ped)?)"
    r" (?:(?:a (?:bit|little) )?(?:closer|further)|toward|forward|ahead|into|to the|through|across|the (?:threshold|door|room))"
    r"|\b(?:continu|resum|proceed|start|begin)(?:e|ing)? (?:with |on )?(?:my |the |our )?explor", re.I)
MOVERS = ("walk", "move", "look_up", "explore")


def claims_travel(reply, used=()):
    return bool(WENT.search(reply or "")) and not any(u in MOVERS for u in used)


def claims_action(reply):
    return bool(CLAIMS.search(reply or ""))


def settings(ignore_gaming=False):
    try:
        import tars_start
        s = tars_start.load_settings()
    except Exception:  # noqa: BLE001
        s = {}
    on = s.get("local_brain", True) is not False
    if os.environ.get("TARS_LOCAL_BRAIN") in ("0", "1"):     # tests (and G, for a quick switch)
        on = os.environ["TARS_LOCAL_BRAIN"] == "1"
    gaming = training = False
    if not ignore_gaming:
        try:
            import tars_gaming
            gaming = tars_gaming.is_on()
            training = bool(tars_gaming.training_now())      # voice training has the card
        except Exception:  # noqa: BLE001
            pass
    return {"on": on and not gaming and not training, "gaming": gaming, "training": training,
            "model": (s.get("local_model") or "").strip() or DEFAULT_MODEL}


def needs_claude(text):
    return bool(NEEDS_CLAUDE.search(text or ""))


def clean(text):
    """Drop any thinking the model printed, and tidy the answer."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip()


def escalated(text):
    t = (text or "").strip().lower()
    return not t or ESCALATE in t or t.strip("[]. ") == "ask claude"


# Which mind is answering, for the chat window: {"who": "local"|"claude", "model", "busy", "at"}.
NOW = {"who": None, "model": None, "busy": False, "at": 0.0}


def mark(who, model, busy):
    NOW.update(who=who, model=model or NOW.get("model") if who == NOW.get("who") else model,
               busy=busy, at=time.time())


def short_name(model):
    """ "claude-sonnet-5-5" -> "Sonnet 5.5", "gemma4:12b-it-qat" -> "gemma4 12b"."""
    m = (model or "").strip()
    if not m:
        return ""
    if m.startswith("claude-"):
        parts = m[7:].split("-")
        nums = [p for p in parts[1:] if p.isdigit()][:2]
        return parts[0].capitalize() + (" " + ".".join(nums) if nums else "")
    name, _, tag = m.partition(":")
    return f"{name} {tag.split('-')[0]}".strip()


def now_showing():
    st = settings()
    who, model = NOW["who"], NOW["model"]
    if who is None:              # nobody's answered since he started: say who will, first
        who, model = ("local", st["model"]) if st["on"] else ("claude", None)
    return {"who": who, "model": short_name(model), "busy": NOW["busy"],
            "gaming": bool(st.get("gaming"))}


class Local:
    """One Ollama model. post(path, body, timeout) is swappable for tests."""

    def __init__(self, url=URL, post=None, clock=time.monotonic):
        self.url = url
        self.custom_post = post is not None
        self.post = post or self._post
        self.clock = clock
        self.down_until = 0.0
        self.last = None            # {"ok", "model", "total_s", "problem"} for the self-check
        self.fails = 0              # failed calls in a row

    def _post(self, path, body, timeout):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def ready(self):
        return settings()["on"] and self.clock() >= self.down_until

    def awake(self):
        """Is Ollama there at all? If it's been closed, start it again (his mind's ready in a minute or
        so). True when it's there, or when it isn't his to start (switched off, gaming)."""
        if self.custom_post or not settings()["on"] or tars_ollama.listening(self.url):
            return True
        tars_ollama.revive(self.url, then=self._back)
        return False

    def _back(self):
        if self.load():
            self.down_until = 0.0
            self._ok(settings()["model"], 0.0)

    def load(self, timeout=LOAD_TIMEOUT_S):
        """Put the model on the graphics card, with nothing to answer yet. Does nothing when it's
        switched off or G is gaming."""
        cfg = settings()
        if not cfg["on"]:
            return False
        t0 = self.clock()
        out = self._call_chat({"model": cfg["model"], "stream": False, "keep_alive": "30m", "messages": [],
                               "options": {"num_ctx": 16384}}, timeout, cfg["model"])
        if isinstance(out, str):
            print(f"(his mind isn't loaded yet: {out})", flush=True)
            return False
        print(f"(his mind is ready: {round(self.clock() - t0, 1)} s)", flush=True)
        return True

    def chat(self, messages, system="", think=False, timeout=CHAT_TIMEOUT_S, model=None):
        """Returns (reply, None) or (None, what went wrong)."""
        cfg = settings()
        if not cfg["on"]:
            return None, "local brain switched off"
        if self.clock() < self.down_until:
            return None, "Ollama wasn't answering a moment ago"
        model = model or cfg["model"]
        body = {"model": model, "stream": False, "think": think, "keep_alive": "30m",
                "messages": ([{"role": "system", "content": system}] if system else []) + messages,
                "options": {"num_ctx": 16384}}
        t0 = self.clock()
        out = self._call_chat(body, timeout, model)
        if isinstance(out, str):
            return None, out
        reply = clean((out.get("message") or {}).get("content", ""))
        total = round(self.clock() - t0, 1)
        self._ok(model, total)
        print(f"[timing] local {model}: {total} s", flush=True)
        return reply, None

    def ask_with_tools(self, prompt, system, history=(), tools=(), run_tool=None, on_tool=None,
                       rounds=MAX_TOOL_ROUNDS, timeout=CHAT_TIMEOUT_S, follow_up=(), images=(), think=False):
        """Like ask(), but the model may call tools: run_tool(name, args) -> (text, images).
        Returns (reply, problem, [tool names used])."""
        msgs = []
        for g, t in list(history)[-HISTORY_TURNS:]:
            msgs += [{"role": "user", "content": g}, {"role": "assistant", "content": t}]
        msgs.append({"role": "user", "content": prompt, **({"images": list(images)} if images else {})})
        msgs += list(follow_up)
        used = []
        for _ in range(rounds + 1):
            msg, problem = self._send(msgs, system, tools=list(tools) if len(used) < rounds else None,
                                      timeout=timeout, think=think)
            if problem:
                return None, problem, used
            calls = msg.get("tool_calls") or []
            if not calls:
                return clean(msg.get("content", "")), None, used
            msgs.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": calls})
            pictures = []
            for c in calls:
                fn = c.get("function") or {}
                name, args = fn.get("name", ""), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                used.append(name)
                if on_tool:
                    on_tool(name)
                text, images = run_tool(name, args)
                print(f"(local mind used {name})", flush=True)
                msgs.append({"role": "tool", "content": text, "tool_name": name})
                pictures += images
            if pictures:                       # pictures go in as a message the model can see
                msgs.append({"role": "user", "content": "(Here is what your camera saw.)",
                             "images": pictures})
        return None, "too many tool calls", used

    def _send(self, messages, system, tools=None, think=False, timeout=CHAT_TIMEOUT_S):
        """One /api/chat call. Returns (message dict, None) or (None, problem)."""
        cfg = settings()
        if not cfg["on"]:
            return None, "local brain switched off"
        if self.clock() < self.down_until:
            return None, "Ollama wasn't answering a moment ago"
        model = cfg["model"]
        body = {"model": model, "stream": False, "think": think, "keep_alive": "30m",
                "messages": ([{"role": "system", "content": system}] if system else []) + messages,
                "options": {"num_ctx": 16384}}
        if tools:
            body["tools"] = tools
        t0 = self.clock()
        out = self._call_chat(body, timeout, model)
        if isinstance(out, str):
            return None, out
        total = round(self.clock() - t0, 1)
        self._ok(model, total)
        print(f"[timing] local {model}: {total} s", flush=True)
        return out.get("message") or {}, None

    def _call_chat(self, body, timeout, model):
        """POST /api/chat. The reply dict, or a string saying what went wrong. Ollama
        answering with an error (a 500 now and then) gets one more try and no lockout; only
        not being able to reach it at all locks it out for a minute."""
        mark("local", model, True)
        try:
            for attempt in (1, 2):
                try:
                    out = self.post("/api/chat", body, timeout)
                except urllib.error.HTTPError as e:
                    out = {"error": f"HTTP Error {e.code}: {e.reason}"}
                except (urllib.error.URLError, OSError) as e:
                    self.down_until = self.clock() + RETRY_AFTER_S
                    self._failed(model, str(e))
                    if isinstance(getattr(e, "reason", e), ConnectionRefusedError) and not self.custom_post:
                        tars_ollama.revive(self.url, then=self._back)
                    return f"Ollama: {e}"
                except ValueError as e:
                    out = {"error": f"unreadable reply ({e})"}
                if not out.get("error"):
                    return out
                print(f"(local mind: Ollama said {str(out['error'])[:120]}"
                      f"{'; trying once more' if attempt == 1 else ''})", flush=True)
            self._failed(model, str(out["error"]))
            return f"Ollama: {out['error']}"
        finally:
            mark("local", model, False)

    def _ok(self, model, total):
        self.fails = 0
        self.last = {"ok": True, "model": model, "total_s": total}

    def _failed(self, model, problem):
        self.fails = getattr(self, "fails", 0) + 1
        self.last = {"ok": False, "model": model, "problem": problem[:200]}

    def ask(self, prompt, system="", history=(), think=False, timeout=CHAT_TIMEOUT_S):
        msgs = []
        for g, t in list(history)[-HISTORY_TURNS:]:
            msgs += [{"role": "user", "content": g}, {"role": "assistant", "content": t}]
        msgs.append({"role": "user", "content": prompt})
        return self.chat(msgs, system, think=think, timeout=timeout)

    def status(self):
        cfg = settings()
        if cfg.get("gaming"):
            return "off", "gaming mode: off the graphics card, Claude's covering"
        if not cfg["on"]:
            return "off", "switched off in settings (local_brain)"
        if self.last is None:
            try:
                tags = self.post("/api/tags", None, 5) if self.custom_post else self._tags()
                names = [m.get("name") for m in tags.get("models", [])]
            except (urllib.error.URLError, OSError, ValueError):
                return "problem", "Ollama isn't running on this PC"
            if cfg["model"] not in names:
                return "problem", f"{cfg['model']} isn't downloaded (ollama pull {cfg['model']})"
            return "ok", f"{cfg['model']} ready, no calls yet"
        if self.last["ok"]:
            return "ok", f"{self.last['model']}, last answer {self.last['total_s']} s"
        if self.fails < FAILS_BEFORE_PROBLEM:          # one hiccup isn't worth announcing
            return "ok", f"working (one call just failed: {self.last['problem'][:80]})"
        return "problem", f"last {self.fails} calls failed: {self.last['problem']}"

    def _tags(self):
        with urllib.request.urlopen(self.url + "/api/tags", timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))


MIND = Local()
