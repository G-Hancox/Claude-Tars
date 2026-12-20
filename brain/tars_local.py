"""TARS's own mind: a free model running on G's PC through Ollama.

Everyday talk, idle moments and the nightly diary and lessons go here first, so they cost
nothing on G's Claude plan and keep working with the internet down. Anything that needs the
web, the camera, moving, his memory tools, or that the local model isn't sure about, goes on
to Claude, as before.

Settings (%USERPROFILE%\\.claude_tars\\settings.json):
  "local_brain": true                     false: Claude answers everything, like before
  "local_model": "gemma4:12b-it-qat"      any model pulled with `ollama pull`

Needs Ollama running on this PC (it starts itself with Windows once installed).
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "gemma4:12b-it-qat"
ESCALATE = "[ask claude]"
CHAT_TIMEOUT_S = 60
NIGHT_TIMEOUT_S = 600
RETRY_AFTER_S = 60          # Ollama not answering: try again after this long
HISTORY_TURNS = 8           # how many recent exchanges the local mind sees

# What always goes straight to Claude, without asking the local model first: things that
# need the web, the camera, the legs, or writing to his memory.
NEEDS_CLAUDE = re.compile(
    r"\b(search|look (it )?up|google|news|headlines?|weather|forecast|temperature outside|"
    r"price|cost|stock|score|scores|latest|current(ly)?|today'?s|tonight'?s|this week|"
    r"look|see|watch|camera|photo|picture|in front of you|what am i holding|"
    r"move|walk|step|turn (left|right|around)|come here|go (forward|back)|drive|dance|"
    r"show|screen|remember|don'?t forget|note (this|that)|write (it|that) down|diary|forget|"
    r"wonder|diagnose|check yourself|battery|sensor|distance|how far|"
    r"humou?r|honesty|setting|mode|voice|lesson|filler|sound effect)\b", re.I)

LOCAL_RULES = f"""
You are TARS's own local mind, answering quickly on G's PC. Claude is your bigger mind.
- Reply in one to three short spoken sentences. No lists, markdown, emoji or URLs.
- You may start with one emotion tag: [joy] [curiosity] [surprise] [sadness] [anger] [fear]
  [love]. You may put [beat] where a short pause helps the timing.
- You can't search the web, look through your camera, move, change settings, or write in
  your notes or diary. If answering needs any of that, or needs facts newer than you know,
  or you aren't confident you'd get it right, reply with exactly {ESCALATE} and nothing else.
  Handing over is always fine; a wrong confident answer isn't.
- What G said came through speech recognition and may have small mistakes; read it charitably.
"""

ON_YOUR_OWN = """
Right now {why}, so you're on your own: don't hand over. Answer as well as you can, and if
it really needs the web, your camera or moving, say so plainly in a line (in character).
"""


def settings():
    try:
        import tars_start
        s = tars_start.load_settings()
    except Exception:  # noqa: BLE001
        s = {}
    on = s.get("local_brain", True) is not False
    if os.environ.get("TARS_LOCAL_BRAIN") in ("0", "1"):     # tests (and G, for a quick switch)
        on = os.environ["TARS_LOCAL_BRAIN"] == "1"
    return {"on": on,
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
    return {"who": NOW["who"], "model": short_name(NOW["model"]), "busy": NOW["busy"]}


class Local:
    """One Ollama model. post(path, body, timeout) is swappable for tests."""

    def __init__(self, url=URL, post=None, clock=time.monotonic):
        self.url = url
        self.custom_post = post is not None
        self.post = post or self._post
        self.clock = clock
        self.down_until = 0.0
        self.last = None            # {"ok", "model", "total_s", "problem"} for the self-check

    def _post(self, path, body, timeout):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def ready(self):
        return settings()["on"] and self.clock() >= self.down_until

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
                "options": {"num_ctx": 8192}}
        t0 = self.clock()
        mark("local", model, True)
        try:
            out = self.post("/api/chat", body, timeout)
            reply = clean((out.get("message") or {}).get("content", ""))
            mark("local", model, False)
        except (urllib.error.URLError, OSError, ValueError) as e:
            mark("local", model, False)
            self.down_until = self.clock() + RETRY_AFTER_S
            self.last = {"ok": False, "model": model, "problem": str(e)[:200]}
            return None, f"Ollama: {e}"
        total = round(self.clock() - t0, 1)
        self.last = {"ok": True, "model": model, "total_s": total}
        print(f"[timing] local {model}: {total} s", flush=True)
        return reply, None

    def ask(self, prompt, system="", history=(), think=False, timeout=CHAT_TIMEOUT_S):
        msgs = []
        for g, t in list(history)[-HISTORY_TURNS:]:
            msgs += [{"role": "user", "content": g}, {"role": "assistant", "content": t}]
        msgs.append({"role": "user", "content": prompt})
        return self.chat(msgs, system, think=think, timeout=timeout)

    def status(self):
        cfg = settings()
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
        return "problem", f"last call failed: {self.last['problem']}"

    def _tags(self):
        with urllib.request.urlopen(self.url + "/api/tags", timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))


MIND = Local()
