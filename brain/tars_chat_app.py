"""TARS's own chat window: a small web app the always-running brain serves on this PC only,
opened as an app window (Edge, without the browser bars). It replaces the Claude Code chat.

  http://127.0.0.1:47812        (only this PC can reach it)

What you type goes the same way as "Hey TARS": into his conversation on the Pi, so he answers
out loud and typed and spoken messages are one conversation. If his body is switched off,
the brain answers here itself (no voice, no camera). The conversation pane is today's
transcript, so idle moments, filler lines and power on/off show up as they happen.
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import tars_transcript
import tars_threads
from tars_threads import threads  # noqa: F401 - the window tags each line with its chat
from tars_client import TarsError

PORT = tars_robot.CHAT_PORT   # each robot's chat window has its own
HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "chat_ui")
LINE = re.compile(r"^(\d\d:\d\d:\d\d)  (\S+?)(?: \(([^)]*)\))?: (.*)$")
OFFLINE_CHECK_S = 10      # with his body off, look for it this often (not every 2 seconds)
SIBLING_OFF_S = 15        # his brain has to miss knocks this long before his panel says he's off
SIBLING_STALE_S = 30      # the other robot's panel keeps its last answer this long
OFF_AFTER_S = 20          # only call his body "off" after this long without an answer
OPEN_FOR_S = 10            # a page that's asked for news this recently counts as "open"
MAX_TEXT = 4000
LOOK = "Have a look around and tell me what you see."


def parse(line):
    m = LINE.match(line)
    if not m:
        return None
    return {"time": m.group(1), "who": m.group(2), "label": m.group(3) or "", "text": m.group(4)}


def read_day(day=None):
    try:
        with open(tars_transcript.path_for(day), encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


# ---- both robots in one window ---------------------------------------------------------------
# TARS's window shows any other robot whose brain is running too (CASE): his lines join the same
# conversation, labelled, and his telemetry sits beside TARS's. CASE's own window stays his alone.
SIBLINGS = [k for k in tars_robot.ROBOTS if k != tars_robot.KEY] if tars_robot.KEY == "tars" else []
TO_SIBLING = {k: re.compile(rf"^\s*(?:hey\s+|ok\s+|okay\s+)?{k}\b", re.I) for k in SIBLINGS}
TO_BOTH = re.compile(r"^\s*(?:hey\s+)?(?:you two|both of you|you guys|guys|y'?all|everyone|everybody|"
                     r"all of you|tars and case|case and tars)\b", re.I)
# Out loud, after "Hey TARS": anywhere in what's said ("what do you two think?")
BOTH_ANY = re.compile(r"\b(?:you two|both of you|you guys|y'?all|everyone|everybody|all of you|"
                      r"tars and case|case and tars)\b", re.I)


def sibling_port(key):
    return tars_robot.ROBOTS[key]["chat_port"]


def sibling_on(key):
    return serving(sibling_port(key))


def sight_list(limit=240):
    """The Sight page's pictures (newest first), each with what G says is in it, what his own mind
    sees in it, and what his network thinks once he has one (from cached fingerprints only, so the
    page never waits on the vision model)."""
    import tars_sight
    labels = tars_sight.load_labels()
    ids = tars_sight.pics()[:limit]
    guesses = {}
    net = tars_sight.network()
    if net is not None:
        cache = tars_sight._load_cache()
        for i in ids:
            if i in cache:
                guesses[i] = [[name, round(p, 2)] for name, p in net.predict(cache[i])]
    seen = tars_sight.load_seen()
    return {**tars_sight.status(),
            "items": [{"id": i, "labels": labels.get(i, []), "guess": guesses.get(i, []),
                       "seen": seen.get(i)} for i in ids]}


def answer_note(question):
    """What a robot's told when G answers one of his wonders from the Wondering panel."""
    q = " ".join(str(question).split())[:300]
    return (f'G is answering your question "{q}" (he clicked it on your Wondering list). '
            f'Take his answer in, react like you would to any answer, call answered("{q}") to take '
            f"it off your list, and remember() anything worth keeping.")


def robot_enabled(key):
    """Is this robot switched on in the tray (started with the PC brain)?"""
    try:
        import tars_start
        return key in (tars_start.load_settings().get("robots") or ["tars"])
    except Exception:  # noqa: BLE001 - can't tell: say not enabled rather than break the panel
        return False


def sibling_lines(key, day=None):
    p = os.path.join(tars_robot.folder_of(key), "transcripts",
                     f"{(day or dt.date.today()).isoformat()}.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def merged_day(day=None, siblings=None):
    """Today's lines from this robot and his running siblings, in time order, each tagged with
    whose transcript it came from."""
    rows = [(ln[:8], 0, i, tars_robot.KEY, ln) for i, ln in enumerate(read_day(day))]
    for o, key in enumerate(siblings if siblings is not None else SIBLINGS, start=1):
        rows += [(ln[:8], o, i, key, ln) for i, ln in enumerate(sibling_lines(key, day))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))   # by time; ties keep each file's own order
    return [(key, ln) for _, _, _, key, ln in rows]


NAMED = {k: re.compile(rf"^\s*(?:hey\s+|ok\s+|okay\s+)?{k}\b", re.I) for k in tars_robot.ROBOTS}


def group_targets(text):
    """Who answers in the group chat: a name at the start means just him; "you two", "y'all"
    or no name means everyone who's on."""
    everyone = [tars_robot.KEY] + [k for k in SIBLINGS if sibling_on(k)]
    if TO_BOTH.match(text):
        return everyone
    for key, rx in NAMED.items():
        if rx.match(text) and key in everyone:
            return [key]
    return everyone


def addressed(text):
    """Who a typed message is for: [this robot], [a sibling], or both."""
    if SIBLINGS and TO_BOTH.match(text):
        return [tars_robot.KEY] + SIBLINGS
    for key, rx in TO_SIBLING.items():
        if rx.match(text):
            return [key]
    return [tars_robot.KEY]


def sibling_port_by_name(name):
    """The chat port of a sibling shown in this window, by his name ("CASE"), if he's on."""
    for key in SIBLINGS:
        if tars_robot.ROBOTS[key]["name"].lower() == str(name).lower() and sibling_on(key):
            return sibling_port(key)
    return None


def _local_bytes(port, path, timeout=3.0):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
            return r.read(5_000_000)
    except Exception:  # noqa: BLE001
        return None


def _local_json(port, path, body=None, timeout=2.0):
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class ChatApp:
    """Everything the page can ask for. `voice` is the brain's tars_voice.Voice; `tars` a
    client that marks its calls as idle, so watching him isn't "using" him."""

    def __init__(self, voice, tars, clock=time.monotonic):
        self.voice = voice
        self.tars = tars
        self.clock = clock
        self.last_seen = -1e9
        self.state = {"online": False}
        self.state_at = -1e9
        self.last_ok = -1e9                 # when the Pi last answered
        self.fails = 0
        self._state_lock = threading.Lock()

    # -- what he's up to --------------------------------------------------------------------
    def status(self, max_age=2.0):
        with self._state_lock:
            offline = not self.state.get("online")
            if offline:
                max_age = max(max_age, OFFLINE_CHECK_S)     # no body: don't keep searching for it
            stale = self.clock() - self.state_at >= max_age
            if stale and not (offline and self.state_at > -1e8):
                self._refresh()
            s = dict(self.state)
        if stale and offline and self.state_at > -1e8:
            # Looking for a switched-off body can take seconds (an unknown name like case.local,
            # or an address nobody answers). Look in the background and answer with what we
            # know, so his panel never blanks while we wait.
            self._refresh_soon()
        s["thinking"] = bool(getattr(self.voice, "thinking", False))
        import tars_pc_voice
        vs = tars_pc_voice.settings()
        s["voice"] = {"muted": vs["voice_muted"], "here": vs["voice_here"],
                      "speaking_here": tars_pc_voice.speaking(),
                      "where": "pc" if not s.get("online") and vs["voice_here"] else "body"}
        s["siblings"] = self.siblings_state()
        s["robot"] = tars_robot.KEY             # whose window this is (CASE's own has no CASE panel)
        try:
            import tars_usage
            s["usage"] = tars_usage.today()
        except Exception:  # noqa: BLE001
            s["usage"] = None
        try:
            import tars_local
            s["mind"] = tars_local.now_showing()
        except Exception:  # noqa: BLE001
            s["mind"] = None
        watch = getattr(self.voice, "health", None)
        if watch is not None and watch.latest:
            s["systems"] = [{"part": c["part"], "state": c["state"], "detail": c["detail"]}
                            for c in watch.latest]
        try:
            import tars_wonder
            s["wonders"] = [{"q": w["q"], "u": int(w["urgency"]), "asked": bool(w.get("asked"))}
                            for w in tars_wonder.current()[:5]]
        except Exception:  # noqa: BLE001
            s["wonders"] = []
        idle = getattr(self.voice, "idle", None)
        if idle is not None:
            s["idle_on"] = bool(idle.settings.get("enabled"))
            s["idle_next"] = idle.next_at.strftime("%H:%M") if idle.next_at and s["idle_on"] else None
        return s

    def _refresh_soon(self):
        if getattr(self, "_looking", False):
            return
        self._looking = True

        def look():
            try:
                self._refresh()            # not under the lock: the panel keeps answering
            finally:
                self._looking = False
        threading.Thread(target=look, daemon=True).start()

    def _refresh(self):
        try:
            st = self.tars.status()
            persona = st.get("persona") or {}
            s = {"online": True, "asleep": bool(st.get("asleep")), "busy": bool(st.get("busy")),
                 "mode": persona.get("mode"), "humor": persona.get("humor"),
                 "honesty": persona.get("honesty"), "sensors": st.get("sensors"),
                 "camera": bool(st.get("camera")), "photo": st.get("photo"), "url": self.tars.url,
                 "speaker": {"voice_kind": (st.get("speaker") or {}).get("voice_kind")}}
            self.last_ok, self.fails = self.clock(), 0
        except TarsError:
            self.fails += 1
            if self.state.get("online") and self.clock() - self.last_ok < OFF_AFTER_S:
                s = dict(self.state)          # one missed check isn't "switched off"
                s["shaky"] = True
            else:
                s = {"online": False, "url": self.tars.url}
                persona = getattr(self.voice, "last_persona", None)
                if persona:                       # his settings still show with the body off
                    s.update({"mode": persona.get("mode"), "humor": persona.get("humor"),
                              "honesty": persona.get("honesty")})
        self.state, self.state_at = s, self.clock()

    def speaking(self):
        """Is his speaker still playing? The other robot asks before he speaks, so they take
        turns. No body (or no answer): not speaking, unless he's talking on the PC's speakers."""
        import tars_pc_voice
        if tars_pc_voice.speaking():
            return True
        if tars_pc_voice.body_off():
            return False
        try:
            st = self.tars.status()
        except Exception:  # noqa: BLE001
            return False
        return bool((st.get("speaker") or {}).get("speaking"))

    def siblings_state(self):
        """The other robots' panels. Asked in the background and kept, so a slow answer from
        his brain never blanks his panel: it only shows him off after SIBLING_STALE_S."""
        if not hasattr(self, "_sibs"):
            self._sibs, self._sib_busy = {}, set()
        if not hasattr(self, "_sib_seen"):
            self._sib_seen = {}
        out = {}
        for key in SIBLINGS:
            name = tars_robot.ROBOTS[key]["name"]
            now = time.monotonic()
            if sibling_on(key):
                self._sib_seen[key] = now
            elif now - self._sib_seen.get(key, -1e9) > SIBLING_OFF_S:
                self._sibs.pop(key, None)          # his brain really isn't running: his panel
                out[name] = {"online": False, "off": True,      # stays, saying so (not enabled,
                             "enabled": robot_enabled(key)}     # or still starting)
                continue
            # (a busy brain missing one quick knock isn't off: keep his panel as it was)
            got_at, data = self._sibs.get(key, (None, None))
            now = time.monotonic()
            if (got_at is None or now - got_at > 1.5) and key not in self._sib_busy:
                self._sib_busy.add(key)
                threading.Thread(target=self._fetch_sibling, args=(key,), daemon=True).start()
            if data is not None and now - got_at < SIBLING_STALE_S:
                out[name] = data
            elif got_at is None and data is None:
                out[name] = {"online": False, "brain": True}     # first look still on its way
            else:
                out[name] = {"online": False}
        return out

    def _fetch_sibling(self, key):
        try:
            st = _local_json(sibling_port(key), "/api/state", timeout=8)
            self._sibs[key] = (time.monotonic(), {k: v for k, v in st.items() if k != "siblings"})
        except Exception:  # noqa: BLE001 - his brain's busy or just stopped: keep the last one
            pass
        finally:
            self._sib_busy.discard(key)

    def seen(self):
        self.last_seen = self.clock()

    def is_open(self):
        return self.clock() - self.last_seen < OPEN_FOR_S

    # -- the conversation -------------------------------------------------------------------
    def log(self, day, after, wait=20.0):
        """Transcript lines after line number `after` of `day` (today if not given)."""
        today = dt.date.today().isoformat()
        if day and day != today:
            after = 0                       # midnight passed: start the new day's page
        deadline = self.clock() + wait
        sibs = [k for k in SIBLINGS if self.sibling_shown(k)]
        while True:
            rows = merged_day(siblings=sibs) if sibs else [(tars_robot.KEY, ln) for ln in read_day()]
            if len(rows) > after or self.clock() >= deadline:
                break
            time.sleep(0.4)
        out = []
        tags = threads(rows)
        for n, (key, line) in enumerate(rows[after:], start=after + 1):
            item = parse(line)
            thread = tags[n - 1]
            if item and item["text"] not in ("…", "...") and thread != "skip":
                item["n"] = n
                item["thread"] = thread
                if thread == "live":
                    item["also"] = [key]      # his live talk shows in his own chat too, marked LIVE
                if key != tars_robot.KEY:
                    if item["who"] == "G":
                        item["to"] = tars_robot.ROBOTS[key]["name"]     # said to CASE
                    elif item["who"] == "PC":
                        item["text"] = f"{tars_robot.ROBOTS[key]['name']}: {item['text']}"
                out.append(item)
        return {"day": today, "total": len(rows), "items": out}

    def sibling_shown(self, key):
        """His lines join the window while his brain runs, and for the rest of the day after."""
        return sibling_on(key) or bool(sibling_lines(key))

    def fix(self, heard, meant, ask=False):
        """G corrected something he said that was heard wrong."""
        import tars_hearing
        heard, meant = " ".join(str(heard or "").split()), " ".join(str(meant or "").split())[:MAX_TEXT]
        if not heard or not meant:
            return {"ok": False, "error": "Nothing to fix."}
        made = tars_hearing.learn_from_correction(heard, meant)
        note = (" Learned: " + "; ".join(f"\u201c{h}\u201d is \u201c{m}\u201d" for h, m in made) + "."
                if made else "")
        tars_transcript.write("PC", f"Heard \u201c{heard}\u201d, G said \u201c{meant}\u201d.{note}", "event")
        out = {"ok": True, "learned": [list(x) for x in made]}
        if ask:
            out["sent"] = self.send(meant)
        return out

    def send(self, text, to=None, chat=None, via=None, wait_for=None, note=None, who=None, turn=0,
             claude_turns=0, answer_to=None):
        """A typed message. `to` is the window's tab: this robot's own chat, another robot's, or
        "both" (the group chat). In the group chat a name at the start ("CASE, ...") means only
        he answers, and "you two" / "y'all" (or no name) means both; the other still sees it.
        `chat`, `via`, `wait_for` and `note` come from another robot's window or brain: a group
        or live message for this one, and whose answer to wait for before replying."""
        if answer_to and not note:                        # G answering one of his wonders
            note = answer_note(answer_to)
        text = " ".join(str(text or "").split())[:MAX_TEXT]
        if not text:
            return {"ok": False, "error": "Type something first."}
        if chat in ("both", "live"):                       # passed on from the other robot
            if who and self.hushed_since(turn):
                return {"ok": True, "via": "hushed"}        # G pressed Interrupt: the chain stops
            return self._deliver(text, chat, via or ("voice" if chat == "live" else "group"),
                                 wait_for, note, who, int(turn or 0), int(claude_turns or 0))
        if to is None:                                     # older pages: a typed name picks
            to = "both" if len(addressed(text)) > 1 else addressed(text)[0]
        if to == "both" and SIBLINGS:
            targets = group_targets(text)
            for key in targets:
                if key == tars_robot.KEY:
                    continue
                if not sibling_on(key):
                    return {"ok": False, "error": f"{tars_robot.ROBOTS[key]['name']}'s brain isn't running "
                                                  "(tray: Robots)."}
                first = tars_robot.KEY if tars_robot.KEY in targets else None
                try:
                    _local_json(sibling_port(key), "/api/send", timeout=15, body={
                        "text": text, "chat": "both", "via": "group", "wait_for": first,
                        "note": (f"G said this to both of you; {tars_robot.NAME} answers first, then you. "
                                 f"Add your own reply; don't repeat him.") if first else
                                f"G said this to you by name in the group chat; {tars_robot.NAME} stays quiet."})
                except Exception as e:  # noqa: BLE001
                    return {"ok": False, "error": f"Couldn't reach {key.upper()}: {e}"}
            if tars_robot.KEY not in targets:
                return {"ok": True, "via": targets[0]}
            note = ("G said this to both of you; you answer first." if len(targets) > 1 else
                    "G said this to you by name in the group chat; the others stay quiet.")
            return self._deliver(text, "both", "group", None, note)
        if to in SIBLINGS:                                 # just him, in his own chat
            if not sibling_on(to):
                return {"ok": False, "error": f"{tars_robot.ROBOTS[to]['name']}'s brain isn't running "
                                              "(tray: Robots)."}
            try:
                _local_json(sibling_port(to), "/api/send", {"text": text, "to": to,
                                                            **({"answer_to": answer_to} if answer_to else {})},
                            timeout=15)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "error": f"Couldn't reach {to.upper()}: {e}"}
            return {"ok": True, "via": to}
        return self._deliver(text, tars_robot.KEY, "chat", note=note)

    def _deliver(self, text, chat, via, wait_for=None, note=None, who=None, turn=0, claude_turns=0):
        """Hand a message to this robot's body (or brain, if the body's off), in a given chat.
        `who` is the other robot when it's him talking (the group chat), `turn` how many
        robot-to-robot turns came before."""
        if not who:
            self.hushed_at = None               # G spoke: a new conversation, Interrupt resets
        hint = getattr(self.voice, "hint_chat", None)
        if hint:
            hint(text, chat, note, who=who, turn=turn, claude_turns=claude_turns)   # the right chat
        if wait_for:
            threading.Thread(target=self._after, args=(wait_for, text, via), daemon=True).start()
            return {"ok": True, "via": "queued"}
        return self._send_here(text, via, who)

    def hush(self, relay=True):
        """Interrupt: the robots stop talking to each other (G's next message starts afresh)."""
        self.hushed_at = time.time()
        import tars_pc_voice
        tars_pc_voice.hush()                     # stop him mid-sentence on the PC's speakers too
        if getattr(self.voice, "hush", None):
            self.voice.hush()
        if relay:
            for key in tars_robot.ROBOTS:
                if key != tars_robot.KEY and sibling_on(key):
                    try:
                        _local_json(sibling_port(key), "/api/action", {"name": "hush", "relay": False}, timeout=3)
                    except Exception:  # noqa: BLE001
                        pass
        tars_transcript.write("PC", "Interrupted: the robots stop talking to each other.", "event")
        return {"ok": True}

    def hushed_since(self, turn):
        return bool(getattr(self, "hushed_at", None))

    def _after(self, key, text, via, limit_s=60):
        """Let the other robot answer first (so they don't talk over each other, and so this one
        hears what he said), then pass the message on."""
        start = len(tars_threads._lines(key))
        name = tars_robot.ROBOTS[key]["name"]
        deadline = time.monotonic() + limit_s
        while time.monotonic() < deadline:
            new = tars_threads._lines(key)[start:]
            if any((tars_threads.parse(ln) or {}).get("who") == name for ln in new):
                time.sleep(1.0)
                break
            time.sleep(0.5)
        self._send_here(text, via)

    def _send_here(self, text, via="chat", who=None):
        if self.status(max_age=3)["online"]:      # recent enough; no extra round trip per message
            for _ in range(3):                    # ride out a Wi-Fi blip before giving up on him
                try:
                    self.tars._request("POST", "/heard", {"text": text, "via": via, **({"who": who} if who else {})})
                    return {"ok": True, "via": "body"}
                except TarsError:
                    time.sleep(1.5)
        # His body's off: the brain answers here, without a voice.
        threading.Thread(target=self.voice.offline_reply, args=(text, via, who), daemon=True).start()
        return {"ok": True, "via": "pc"}

    def listen(self, seconds=7):
        """Talk out loud: TARS listens through his own mic, as if you'd said "Hey TARS"."""
        def go():
            try:
                wav = self.tars.listen(seconds)
                self.tars._request("POST", "/heard", wav)
            except TarsError as e:
                tars_transcript.write("PC", f"Couldn't listen: {e}", "event")
        threading.Thread(target=go, daemon=True).start()
        return {"ok": True}

    def action(self, name, confirmed=False, person=None, what=None, relay=True):
        t = self.tars
        try:
            if name == "look":
                return self.send(LOOK)
            if name == "mic":
                return self.listen()
            if name == "check":
                watch = getattr(self.voice, "health", None)
                if watch is None:
                    return {"ok": False, "error": "The self-check isn't running."}

                def check():
                    import tars_health
                    watch.latest = tars_health.all_checks(watch.tars, test_camera=True)
                threading.Thread(target=check, daemon=True).start()
                return {"ok": True}
            if name == "snap":
                if not t.snapshot():
                    return {"ok": False, "error": "No picture."}
                self.state_at = -1e9
                return {"ok": True}
            if name == "new":
                def fresh():
                    self.voice.new_conversation()      # diaries the old one first, if it mattered
                    tars_transcript.write("PC", "Started a fresh conversation.", "event")
                threading.Thread(target=fresh, daemon=True).start()
                return {"ok": True}
            if name == "hush":
                return self.hush(relay=relay)
            if name == "mute":
                import tars_pc_voice
                on = tars_pc_voice.set_setting("voice_muted", not tars_pc_voice.muted())
                self.state_at = -1e9
                return {"ok": True, "muted": on,
                        "message": f"{tars_robot.NAME} {'muted' if on else 'unmuted'}"}
            if name == "rename":
                import tars_people
                try:
                    line = tars_people.rename(person, what)
                except ValueError as e:
                    return {"ok": False, "error": str(e)}
                tars_transcript.write("PC", line, "event")
                return {"ok": True, "message": line}
            if name in ("learn", "forget"):
                return self.people(name, person, what)
            if name == "gaming":
                import tars_gaming
                line = tars_gaming.set_on(not tars_gaming.is_on())
                tars_transcript.write(tars_robot.NAME, line, "said")
                try:
                    t.say(line)
                except TarsError:
                    pass
                self.state_at = -1e9
                return {"ok": True}
            if name == "sleep":
                t.sleep()
            elif name == "wake":
                t.wake()
            elif name == "stop":
                t.stop()
                for his in ("explorer", "practice", "walking"):    # roaming ends too, not just this step
                    if getattr(self.voice, his, None):
                        getattr(self.voice, his).stop()
            elif name == "mode":
                mode = "claude" if (t.persona() or {}).get("mode") == "tars" else "tars"
                t.persona(mode=mode)
            elif name == "shutdown":
                if not confirmed:
                    return {"ok": False, "error": "Not confirmed."}
                t.shutdown()
            else:
                return {"ok": False, "error": "Unknown button."}
        except TarsError as e:
            return {"ok": False, "error": str(e)}
        self.state_at = -1e9                     # show the change straight away
        return {"ok": True}

    def people(self, op, person, what):
        """Learn or forget someone's voice or face (from the tray's People menu). Learning is
        guided out loud by TARS and takes about a minute, so it runs in the background."""
        import tars_people
        what = what if what in ("voice", "face") else "both"
        try:
            person = tars_people.clean_name(person or "G")
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if op == "forget":
            line = tars_people.forget(person, what)
            tars_transcript.write("PC", line, "event")
            return {"ok": True, "message": line}

        def go():
            with self.voice.lock:                  # not in the middle of a conversation
                try:
                    fn = tars_people.learn_voice if what == "voice" else tars_people.learn_face
                    line = fn(self.tars, person)
                except Exception as e:  # noqa: BLE001
                    line = f"I couldn't learn {person}'s {what}. {tars_people.why_not(e)}"
                tars_transcript.write(tars_robot.NAME, line, "said")
                try:
                    self.tars.say(line)
                except TarsError:
                    pass
        threading.Thread(target=go, daemon=True).start()
        return {"ok": True, "message": f"learning {person}'s {what}"}

    def camera(self):
        """His last picture. Never switches the camera on (that's his choice, or Snap)."""
        try:
            return self.tars._request("GET", "/last.jpg", raw=True)
        except TarsError:
            return None


def make_server(app, port=PORT, host="127.0.0.1"):
    files = {"/": ("index.html", "text/html; charset=utf-8"),
             "/voice": ("voice.html", "text/html; charset=utf-8"),
             "/sight": ("sight.html", "text/html; charset=utf-8"),
             "/favicon.png": (os.path.join("..", "icons", "tars-tray.png"), "image/png")}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _local_only(self):
            # Only pages from this app may use it (no other website in a browser tab).
            host = (self.headers.get("Host") or "").split(":")[0]
            origin = self.headers.get("Origin")
            if host not in ("127.0.0.1", "localhost"):
                return False
            return origin in (None, "null") or urllib.parse.urlsplit(origin).hostname in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._local_only():
                return self._send(403, {"error": "local only"})
            url = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(url.query))
            if url.path in files:
                name, ctype = files[url.path]
                try:
                    with open(os.path.join(UI, name), "rb") as f:
                        body = f.read()
                    if name == "index.html":           # each robot's window has his own title
                        body = body.replace(b"<title>TARS chat</title>",
                                            f"<title>{tars_robot.NAME} chat</title>".encode(), 1)
                    return self._send(200, body, ctype)
                except OSError:
                    return self._send(404, {"error": "missing"})
            if url.path == "/backdrop":                 # the black hole picture, as in Endurance
                import tars_control
                found = tars_control.backdrop()
                if not found:
                    return self._send(404, {"error": "no backdrop picture"})
                with open(found[0], "rb") as f:
                    return self._send(200, f.read(), found[1])
            if url.path == "/api/state":
                app.seen()
                return self._send(200, app.status())
            if url.path == "/api/voice":
                import tars_voice_prep as vp
                robot = vp.robot_of(q.get("robot"))
                vp.ensure(robot)
                return self._send(200, {**vp.summary(robot), "robot": robot,
                                        "name": tars_robot.ROBOTS[robot]["name"], "items": vp.load(robot)["clips"]})
            if url.path == "/api/voice/clip":
                import tars_voice_prep as vp
                name = os.path.basename(q.get("name", ""))
                try:
                    with open(os.path.join(vp.paths(vp.robot_of(q.get("robot")))["clips"], name), "rb") as f:
                        return self._send(200, f.read(), "audio/wav")
                except OSError:
                    return self._send(404, {"error": "no such clip"})
            if url.path == "/api/sight":
                return self._send(200, sight_list())
            if url.path == "/api/sight/pic":
                import tars_sight
                try:
                    with open(tars_sight.pic_path(q.get("id", "")), "rb") as f:
                        return self._send(200, f.read(), "image/jpeg")
                except OSError:
                    return self._send(404, {"error": "no such picture"})
            if url.path == "/api/speaking":
                return self._send(200, {"speaking": app.speaking()})
            if url.path == "/api/open":
                return self._send(200, {"open": app.is_open()})
            if url.path == "/api/log":
                app.seen()
                try:
                    after = max(0, int(q.get("after", 0)))
                    wait = min(25.0, max(0.0, float(q.get("wait", 20))))
                except ValueError:
                    return self._send(400, {"error": "bad numbers"})
                return self._send(200, app.log(q.get("day"), after, wait))
            if url.path.startswith("/api/sibling/") and url.path.endswith("/camera.jpg"):
                port = sibling_port_by_name(url.path.split("/")[3])
                jpg = _local_bytes(port, "/api/camera.jpg") if port else None
                return self._send(200, jpg, "image/jpeg") if jpg else self._send(503, {"error": "no picture"})
            if url.path == "/api/camera.jpg":
                jpg = app.camera()
                return self._send(200, jpg, "image/jpeg") if jpg else self._send(503, {"error": "no picture"})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._local_only():
                return self._send(403, {"error": "local only"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 10_000)) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad JSON"})
            if self.path == "/api/send":
                return self._send(200, app.send(body.get("text"), body.get("to"), body.get("chat"), body.get("via"),
                                                  body.get("wait_for"), body.get("note"),
                                                  body.get("who"), body.get("turn") or 0,
                                                  body.get("claude_turns") or 0,
                                                  answer_to=body.get("answer_to")))
            if self.path.startswith("/api/voice/"):
                import tars_voice_prep as vp
                what = self.path.rsplit("/", 1)[-1]
                robot = vp.robot_of(body.get("robot"))
                try:
                    if what == "prepare":
                        return self._send(200, {"ok": vp.prepare_in_background(robot)})
                    if what == "item":
                        return self._send(200, {"ok": True, "item": vp.update(
                            str(body.get("clip")), body.get("text"), body.get("keep"), robot=robot,
                            verdict=body.get("verdict"))})
                    if what == "export":
                        return self._send(200, {"ok": True, **vp.export(robot)})
                    if what == "redo":
                        if vp._job["running"]:
                            return self._send(200, {"ok": False, "error": "still preparing: try again when it's done"})
                        n = vp.redo(os.path.basename(str(body.get("source") or "")), robot)
                        return self._send(200, {"ok": True, "removed": n, "started": vp.prepare_in_background(robot)})
                    if what == "open":
                        vp.ensure(robot)
                        if hasattr(os, "startfile"):
                            os.startfile(vp.paths(robot)["raw"])  # Explorer on the drop folder
                        return self._send(200, {"ok": True, "folder": vp.paths(robot)["raw"]})
                except (KeyError, OSError) as e:
                    return self._send(200, {"ok": False, "error": str(e)})
                return self._send(404, {"error": "not found"})
            if self.path.startswith("/api/sight/"):
                import tars_sight
                what = self.path.rsplit("/", 1)[-1]
                if what == "label":
                    tars_sight.label(body.get("id"), body.get("labels"))
                elif what == "look":
                    tars_sight.look_over_in_background([body["id"]] if body.get("id") else None)
                elif what == "delete":
                    tars_sight.delete(body.get("id"))
                elif what == "train":
                    tars_sight.train_in_background()
                elif what == "collect":
                    import tars_start
                    tars_start.save_settings({"sight_collect": bool(body.get("on"))})
                else:
                    return self._send(404, {"error": "not found"})
                return self._send(200, {"ok": True, **tars_sight.status()})
            if self.path == "/api/fix":
                return self._send(200, app.fix(body.get("heard"), body.get("meant"), bool(body.get("ask"))))
            if self.path.startswith("/api/sibling/") and self.path.endswith("/action"):
                port = sibling_port_by_name(self.path.split("/")[3])
                if not port:
                    return self._send(404, {"error": "no such robot here"})
                try:
                    return self._send(200, _local_json(port, "/api/action", {
                        "name": str(body.get("name")), "confirmed": bool(body.get("confirmed"))}, timeout=20))
                except Exception:  # noqa: BLE001
                    return self._send(200, {"ok": False, "error": "Couldn't reach his brain. Is he switched on in the tray?"})
            if self.path == "/api/action":
                return self._send(200, app.action(str(body.get("name")), bool(body.get("confirmed")),
                                                  person=body.get("person"), what=body.get("what"),
                                                  relay=body.get("relay", True) is not False))
            self._send(404, {"error": "not found"})

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            import sys
            if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
                return                     # the window closed or reloaded mid-answer: nothing wrong
            super().handle_error(request, client_address)

    return Server((host, port), Handler)


def start(voice, tars, port=PORT):
    """Serve the chat app in the background. Returns the ChatApp, or None if the port's taken."""
    app = ChatApp(voice, tars)
    try:
        server = make_server(app, port)
    except OSError as e:
        print(f"(The chat window can't start: {e})", flush=True)
        return None
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.server = server
    return app


# ---- opening the window ------------------------------------------------------------------------

def url(port=PORT):
    return f"http://127.0.0.1:{port}/"


def window_open(port=PORT):
    import urllib.request
    try:
        with urllib.request.urlopen(url(port) + "api/open", timeout=2) as r:
            return bool(json.loads(r.read()).get("open"))
    except Exception:  # noqa: BLE001
        return False


def serving(port=PORT):
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def find_app_browser():
    """Edge (on every Windows PC) or Chrome, which can open a page as a plain app window."""
    import shutil
    pf = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for base in pf:
            if base and os.path.exists(os.path.join(base, exe)):
                return os.path.join(base, exe)
    return shutil.which("msedge") or shutil.which("chrome") or shutil.which("google-chrome")


def bring_to_front(title):
    """If a window with exactly this title is open (Windows), show it and bring it to the front
    instead of opening another. True if one was found."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def each(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value == title:
                    found.append(hwnd)
                    return False
            return True
        user32.EnumWindows(proc(each), 0)
        if not found:
            return False
        hwnd = found[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)                 # SW_RESTORE
        user32.keybd_event(0x12, 0, 0, 0)              # a tap of Alt lets this process bring it
        user32.keybd_event(0x12, 0, 2, 0)              # forward (Windows blocks it otherwise)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:  # noqa: BLE001
        return False


def open_window(popen=None, port=PORT):
    import subprocess
    popen = popen or subprocess.Popen
    names = {r["chat_port"]: r["name"] for r in tars_robot.ROBOTS.values()}
    if bring_to_front(f"{names.get(port, tars_robot.NAME)} chat"):   # already open: that one
        return True
    browser = find_app_browser()
    if browser:
        popen([browser, f"--app={url(port)}", "--window-size=1180,780"], close_fds=True)
    else:
        import webbrowser
        webbrowser.open(url(port))
    return True
