"""Builder access: lets Claude (the one in G's claude.ai chat who writes this code) into the
robots' chats and settings, only while G has it open and only for as long as he chose.

How it works. Claude reaches G's PC through the folders G connected to that chat, not over the
network, so this is a mailbox in .claude_tars/builder/:

  open-request.json  Claude asks to come in because G said so in their chat ("you've got 30
                     minutes"). Endurance opens the door, pops a tray notice saying so, and
                     shows a countdown with a Close button. Claude only writes this when G has
                     said so in their chat; that rule is in Claude's own instructions, not here.
  inbox/<id>.json    one command from Claude: status, chat, settings, send (robot "both" = the group chat), set.
  outbox/<id>.json   the answer, written by Endurance.
  log.txt            everything Claude did (shown in Endurance under Builder access).

The door is closed unless it's open: after a restart or an update it starts closed, it shuts
by itself when time's up, and G can shut it any time from Endurance. Commands sent while it's
closed get "closed" back and nothing else.
"""
import datetime as dt
import json
import os
import threading
import time

import tars_robot

MAX_MINUTES = 120
CHOICES = (15, 30, 60, 120)
POLL_S = 1.0
CHAT_LINES = 80
WHO = "Claude Coder"
PREFIX = ("(From Claude Coder, the Claude who writes your code, typing from G's claude.ai chat "
          "while G has let him in; not G himself) ")
REPLY_WAIT_S = 90

# Endurance settings Claude may change (settings.json). Anything else is refused.
APP_SETTINGS = ("robots", "whisper_model", "local_model", "local_brain", "follow_up_seconds",
                "open_chat_on_power_on", "save_training")


def folder(home=None):
    return os.path.join(home or tars_robot.SHARED, "builder")


def _path(name, home=None):
    return os.path.join(folder(home), name)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class Door:
    """The builder door: open or shut, until when, and what Claude did while it was open."""

    def __init__(self, home=None, now=time.time, notify=None):
        self.home = home
        self.now = now
        self.notify = notify or (lambda msg: None)
        self.until = 0.0
        self.how = ""
        self.lock = threading.Lock()

    # -- the door --------------------------------------------------------------------------------
    def open(self, minutes, how="Endurance"):
        minutes = max(1, min(int(minutes), MAX_MINUTES))
        with self.lock:
            self.until = self.now() + minutes * 60
            self.how = how
        self.log(f"door opened for {minutes} min ({how})")
        self._save()
        return minutes

    def close(self, why="closed by G"):
        with self.lock:
            was = self.until > 0
            self.until = 0.0
        if was:
            self.log(f"door {why}")
        self._save()

    def is_open(self):
        if self.until and self.until <= self.now():
            self.close("shut by itself (time's up)")
        return self.until > self.now()

    def left_s(self):
        return max(0, int(self.until - self.now())) if self.is_open() else 0

    def _save(self):
        _write(_path("access.json", self.home), {"open": self.until > self.now(), "until": self.until,
                                                 "how": self.how})

    def reset(self):
        """At start-up: shut, and drop anything left in the inbox from before."""
        self.until = 0.0
        self._save()
        inbox = _path("inbox", self.home)
        for name in os.listdir(inbox) if os.path.isdir(inbox) else []:
            try:
                os.remove(os.path.join(inbox, name))
            except OSError:
                pass
        req = _path("open-request.json", self.home)
        if os.path.exists(req):
            os.remove(req)

    # -- the log ---------------------------------------------------------------------------------
    def log(self, what):
        os.makedirs(folder(self.home), exist_ok=True)
        stamp = dt.datetime.fromtimestamp(self.now()).strftime("%Y-%m-%d %H:%M:%S")
        with open(_path("log.txt", self.home), "a", encoding="utf-8") as f:
            f.write(f"{stamp} | {' '.join(str(what).split())[:300]}\n")

    def recent(self, n=8):
        try:
            with open(_path("log.txt", self.home), encoding="utf-8") as f:
                return f.read().splitlines()[-n:]
        except OSError:
            return []

    def snapshot(self):
        return {"open": self.is_open(), "left_s": self.left_s(), "how": self.how,
                "choices": list(CHOICES), "log": self.recent()}

    # -- the mailbox -----------------------------------------------------------------------------
    def check(self, run):
        """One look at the mailbox. `run(cmd)` does an allowed command and returns its answer."""
        req = _path("open-request.json", self.home)
        ask = _read(req)
        if ask is not None or os.path.exists(req):
            try:
                os.remove(req)
            except OSError:
                pass
            if isinstance(ask, dict):
                said = " ".join(str(ask.get("said") or "").split())[:200]
                minutes = self.open(ask.get("minutes") or 30, f"from the claude.ai chat: \"{said}\"" if said
                                    else "from the claude.ai chat")
                self.notify(f"Claude has builder access for {minutes} min (asked in your chat). "
                            "Endurance → Builder access to close it.")
        inbox = _path("inbox", self.home)
        if not os.path.isdir(inbox):
            return
        for name in sorted(os.listdir(inbox)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(inbox, name)
            cmd = _read(path)
            try:
                os.remove(path)
            except OSError:
                pass
            if not isinstance(cmd, dict):
                answer = {"ok": False, "error": "couldn't read that command"}
            elif not self.is_open():
                answer = {"ok": False, "error": "closed: G hasn't opened builder access"}
            else:
                try:
                    answer = run(cmd)
                except Exception as e:  # noqa: BLE001
                    answer = {"ok": False, "error": str(e)}
                self.log(describe(cmd, answer))
            _write(_path(os.path.join("outbox", name), self.home), answer)

    def watch(self, run, sleep=time.sleep):
        def loop():
            while True:
                try:
                    self.check(run)
                except Exception:  # noqa: BLE001 - never take the tray down
                    pass
                sleep(POLL_S)
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        return t


def describe(cmd, answer):
    c = cmd.get("cmd")
    bit = {"send": f"to {cmd.get('robot')}: {cmd.get('text')}",
           "set": f"{cmd.get('key')} = {cmd.get('value')}"}.get(c, cmd.get("robot") or "")
    return f"{c} {bit}".strip() + ("" if answer.get("ok") else f" (refused: {answer.get('error')})")


# ---- the commands ------------------------------------------------------------------------------

def robot_key(cmd):
    key = str(cmd.get("robot") or "tars").lower()
    if key not in tars_robot.ROBOTS:
        raise ValueError(f"no robot called {key}")
    return key


def chat_lines(key, n=CHAT_LINES, day=None):
    p = os.path.join(tars_robot.folder_of(key), "transcripts",
                     f"{(day or dt.date.today()).isoformat()}.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return f.read().splitlines()[-n:]
    except OSError:
        return []


def answered(line, name):
    """A line of his that's an answer (not a filler while he thinks)."""
    import re
    return bool(re.match(rf"^\S+\s+{re.escape(name)}(?: \((?!filler)[^)]*\))?:", line))


def make_runner(local_json=None, load_settings=None, save_settings=None, clock=time.monotonic,
                nap=time.sleep):
    """The commands, wired to the robots' chat apps and Endurance's settings."""
    import tars_chat_app
    import tars_start
    local_json = local_json or tars_chat_app._local_json
    load_settings = load_settings or tars_start.load_settings
    save_settings = save_settings or tars_start.save_settings

    def port(key):
        return tars_robot.ROBOTS[key]["chat_port"]

    def run(cmd):
        c = cmd.get("cmd")
        if c == "status":
            return {"ok": True, "robots": {k: tars_chat_app.serving(port(k)) for k in tars_robot.ROBOTS}}
        if c == "chat":
            key = robot_key(cmd)
            day = dt.date.fromisoformat(cmd["day"]) if cmd.get("day") else None
            return {"ok": True, "robot": key, "lines": chat_lines(key, int(cmd.get("n") or CHAT_LINES), day)}
        if c == "settings":
            key = robot_key(cmd)
            try:
                st = local_json(port(key), "/api/state", timeout=10)
                for big in ("siblings", "wonders", "lines", "history"):
                    st.pop(big, None)
            except Exception as e:  # noqa: BLE001
                st = {"error": f"his brain isn't answering ({e})"}
            app = {k: v for k, v in load_settings().items() if k in APP_SETTINGS}
            return {"ok": True, "robot": key, "robot_state": st, "endurance": app}
        if c == "send":
            group = str(cmd.get("robot") or "").lower() in ("both", "group")
            key = "tars" if group else robot_key(cmd)
            text = " ".join(str(cmd.get("text") or "").split())[:900]
            if not text:
                raise ValueError("nothing to send")
            before = len(chat_lines(key, n=100000))
            local_json(port(key), "/api/send", timeout=20,
                       body={"text": PREFIX + text, "to": "both" if group else key})
            names = ([r["name"] for k, r in tars_robot.ROBOTS.items() if tars_chat_app.serving(port(k))]
                     if group else [tars_robot.ROBOTS[key]["name"]])
            deadline = clock() + float(cmd.get("wait_s") or REPLY_WAIT_S)
            new = []
            while clock() < deadline:
                new = chat_lines(key, n=100000)[before:]
                if all(any(answered(ln, n) for ln in new) for n in names):
                    nap(2.0)                       # let the rest of his answer land
                    new = chat_lines(key, n=100000)[before:]
                    break
                nap(1.0)
            if group:                              # CASE's side of the group chat too
                new = sorted(set(new) | set(chat_lines("case", n=40)[-len(new) - 5:]))
            return {"ok": True, "robot": "both" if group else key, "new_lines": new}
        if c == "set":
            key = str(cmd.get("key") or "")
            if key not in APP_SETTINGS:
                raise ValueError(f"{key} isn't an Endurance setting I can change; ask the robot "
                                 "with send for his own settings (humor, honesty, volume...)")
            save_settings({key: cmd.get("value")})
            return {"ok": True, "set": {key: cmd.get("value")},
                    "note": "takes effect when the tray next reads it (restart for robots/whisper)"}
        raise ValueError(f"unknown command {c}: status, chat, settings, send or set")
    return run
