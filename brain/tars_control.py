"""Endurance (the Control Center): everything in the tray menu, as an app window (chat_ui/control.html).

It's served by the tray's own process (not the brain), on 127.0.0.1:CONTROL_PORT, so it keeps
working while the brain restarts. Closing the window only closes the window: the tray, the
brain and the robots carry on. Open it from the tray, the gear in the chat window, or the
"Endurance" shortcut (Start menu and desktop), which starts the brain first if it isn't
running.

Risky buttons (shut down, reboot, forget someone) ask in the page before they get here, so
the actions below are called with their questions already answered.
"""
import json
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "chat_ui")
CONTROL_PORT = 47830
TRAIN_LIVE_S = 120          # a training log that's quiet this long means training stopped


def url(port=CONTROL_PORT):
    return f"http://127.0.0.1:{port}/"


# ---- voice training progress (train.sh copies its output to train.log) ------------------------

_rates = {}                 # robot -> [(time, epoch), ...] for "time left"


def training(robot, now=None, home=None):
    """How a robot's voice training is going, read from the log train.sh writes."""
    import tars_robot
    now = time.time() if now is None else now
    base = os.path.join(home or os.path.expanduser("~"), tars_robot.ROBOTS[robot]["folder"], "voice-training")
    out = {"robot": robot, "running": False, "epoch": None, "epochs": None, "left_s": None,
           "clips": None, "sample": os.path.exists(os.path.join(base, "model", "sample.wav"))}
    try:
        with open(os.path.join(base, "dataset", "metadata.csv"), encoding="utf-8") as f:
            out["clips"] = sum(1 for line in f if line.strip())
    except OSError:
        pass
    log = os.path.join(base, "train.log")
    try:
        age = now - os.path.getmtime(log)
        size = os.path.getsize(log)
        with open(log, "rb") as f:
            head = f.read(4000).decode("utf-8", "replace")
            f.seek(max(0, size - 6000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return out
    m = re.search(r"Up to (\d+) epochs", head)
    out["epochs"] = int(m.group(1)) if m else None
    eps = re.findall(r"Epoch (\d+):", tail)
    out["epoch"] = int(eps[-1]) if eps else None
    out["finished"] = "Done:" in tail and age < 12 * 3600
    out["running"] = age < TRAIN_LIVE_S and not out["finished"]
    if out["running"] and out["epoch"] is not None:
        seen = _rates.setdefault(robot, [])
        if not seen or seen[-1][1] != out["epoch"]:
            seen.append((now, out["epoch"]))
            del seen[:-30]
        if len(seen) >= 2 and out["epochs"]:
            (t0, e0), (t1, e1) = seen[0], seen[-1]
            if e1 > e0 and t1 > t0:
                out["left_s"] = int((out["epochs"] - e1) * (t1 - t0) / (e1 - e0))
    else:
        _rates.pop(robot, None)
    return out


# ---- what the page shows -----------------------------------------------------------------------

_seen = {}            # port -> (panel, when): the last good answer from each robot's brain
_asking = set()
KEEP_S = 30          # a robot's panel stays up this long without a fresh answer


def _robot_state(port, now=None):
    """A robot's panel, from his own chat app (his brain), asked in the background so a slow
    answer never blanks the card. None once his brain hasn't answered for KEEP_S."""
    import threading
    now = time.time() if now is None else now
    if port not in _asking:
        _asking.add(port)

        def ask():
            try:
                st = _fetch_state(port)
                if st is not None:
                    _seen[port] = (st, time.time())
            finally:
                _asking.discard(port)
        threading.Thread(target=ask, daemon=True).start()
    panel, at = _seen.get(port, (None, 0))
    return panel if now - at < KEEP_S else None


def _fetch_state(port):
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=15) as r:
            st = json.loads(r.read())
    except Exception:  # noqa: BLE001
        return None
    st.pop("siblings", None)
    st.pop("wonders", None)
    systems = st.pop("systems", None) or []
    st["systems"] = {"ok": sum(c["state"] == "ok" for c in systems),
                     "problems": [c["part"] for c in systems if c["state"] == "problem"]}
    return st


def _becoming_file(key):
    import tars_robot
    return os.path.join(tars_robot.folder_of(key), "becoming.md")


def _becoming(key):
    """His own list of how he's changed (tars_self), read from his folder."""
    import tars_self
    return tars_self.items(_becoming_file(key))


def snapshot(state):
    import tars_robot
    import tars_start
    robots = {}
    for key, r in tars_robot.ROBOTS.items():
        on = state.robot_on(key)
        robots[key] = {"name": r["name"], "brain": on,
                       "state": _robot_state(r["chat_port"]) if on else None,
                       "becoming": _becoming(key)}
    people = []
    try:
        import tars_people
        known = tars_people.known()
        for n in state.people_list():
            p = known.get(n) or {}
            people.append({"name": n, "voice": bool(p.get("voice")), "face": bool(p.get("face"))})
    except Exception:  # noqa: BLE001
        people = [{"name": n} for n in _safe(state.people_list, [])]
    return {
        "version": tars_start.version_name() or "",
        "power": state.power, "mode": state.mode, "message": state.message,
        "settings": {"idle": _safe(state.idle_enabled, False),
                     "voice_here": _safe(lambda: __import__("tars_pc_voice").settings("tars")["voice_here"], True),
                     "chat_on_power_on": _safe(state.chat_on_power_on, False),
                     "gaming": _safe(state.gaming, False)},
        "robots": robots, "people": people,
        "update_ready": isinstance(getattr(state, "update_ready", None), str),
        "job": (lambda j: j if isinstance(j, dict) else None)(getattr(state, "job", None)),   # a job's progress
        "training": {k: training(k) for k in tars_robot.ROBOTS},
        "mind": _safe(lambda: __import__("tars_mind").status(), {}),
        "builder": (lambda d: d.snapshot() if callable(getattr(d, "snapshot", None)) else None)(
            getattr(state, "builder", None)),
    }


def _play_job(state, what, fn, robot="tars"):
    """Make a line (fn returns WAV bytes) and play it on the PC, showing each stage on
    Endurance's voice panel (making, playing, played, or why not) and in the log."""
    import traceback
    import tars_pc_voice

    def note(stage, msg):
        state.job = {"panel": "voice", "robot": robot, "stage": stage, "text": f"{what}: {msg}"}
        state.message = f"{what}: {msg}"
        try:
            state.brain.log.write(f"({what.lower()}) {msg}\n")
        except Exception:  # noqa: BLE001
            pass
    note("working", "making it...")
    try:
        wav = fn()
        if wav:
            note("playing", "playing on the PC speakers")
            tars_pc_voice.play(wav)
        note("done", "played")
    except Exception as e:  # noqa: BLE001
        note("error", f"couldn't play: {e}")
        try:
            state.brain.log.write(traceback.format_exc())
        except Exception:  # noqa: BLE001
            pass


def _safe(fn, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return default


# ---- buttons -----------------------------------------------------------------------------------

def _wake_action(state, a, body):
    """The "Hey CASE" card: record G saying it (or something else), train, send to his body."""
    import tars_robot
    import tars_wake_record as wr
    robot = body.get("robot") if body.get("robot") in tars_robot.ROBOTS and body.get("robot") != "tars" else "case"
    name = tars_robot.ROBOTS[robot]["name"]

    def info(msg="", ok=True):
        m = wr.model_files(robot)
        try:
            meta = json.load(open(m["meta"], encoding="utf-8")) if m["meta"] else None
        except (OSError, ValueError):
            meta = None
        return {"ok": ok, "message": msg, "wake": {"robot": robot, "counts": wr.counts(robot),
                "model": bool(m["onnx"]), "meta": meta, "report": m["report"]}}

    if a == "wake_get":
        return info()
    if a == "wake_forget":
        wr.forget(robot)
        return info("your recordings' numbers are gone")
    if a == "wake_rec":
        positive = body.get("kind") != "other"
        mic = None
        for key in (robot, "tars"):                       # his own mic if he has a body, else TARS's
            try:
                b = state.body(key)
                b.status()
                mic = b
                break
            except Exception:  # noqa: BLE001
                continue
        if mic is None:
            return info("no robot body is on to record with: switch TARS's body on", ok=False)
        try:
            wav = mic.listen(wr.RECORD_S)
            c = wr.add(wav, positive, robot)
            del wav
        except ValueError as e:
            return info(str(e), ok=False)
        except Exception as e:  # noqa: BLE001
            return info(f"couldn't record: {e}", ok=False)
        return info(("got it" if positive else "got it, kept as 'not the name'") + f" ({c['yes']} / {c['other']})")
    if a == "wake_train":
        state.voice_job("wake.sh", robot)
        return info(f"Hey {name} training started in its own window (about an hour the first time)")
    if a == "wake_put":
        m = wr.model_files(robot)
        if not m["onnx"]:
            return info("train it first", ok=False)
        try:
            b = state.body(robot)
            fn = os.path.basename(m["onnx"])
            b.upload_wake_model(fn, open(m["onnx"], "rb").read())
            if m["meta"]:
                b.upload_wake_model(os.path.basename(m["meta"]), open(m["meta"], "rb").read())
            b.restart()
        except Exception as e:  # noqa: BLE001
            return info(f"{name}'s body didn't take it: {e}", ok=False)
        return info(f"sent to {name}'s body; he restarts to use it (wake_model in his tars.json)")
    return info("unknown wake action", ok=False)


def do(state, body):
    """Run one button. Returns {ok, message}."""
    import tars_robot
    a = str(body.get("action") or "")
    robot = body.get("robot") if body.get("robot") in ("tars", "case") else "case"
    name = str(body.get("name") or "").strip()
    yes = lambda *_a, **_k: True                       # noqa: E731 - the page already asked
    simple = {
        "chat": state.chat, "transcript": state.transcript, "classic": state.classic_chat,
        "sight": state.sight_page,
        "phone": state.phone_page, "sleep": state.sleep, "wake": state.wake,
        "update_body": state.restart_tars, "idle": state.toggle_idle,
        "chat_on_power_on": state.toggle_chat_on_power_on, "gaming": state.toggle_gaming,
        "tidy": state.tidy_memory, "update_all": state.update_brain,
        "restart_brain": state.restart_brain, "log": state.open_log, "memory": state.open_memory,
    }
    state.message = None
    if a in simple:
        simple[a]()
    elif a in ("body_sleep", "body_wake", "body_update", "reboot", "shutdown", "recalibrate"):
        what = {"body_sleep": "sleep", "body_wake": "wake", "body_update": "update"}.get(a, a)
        state.body_action(body.get("robot") if body.get("robot") in ("tars", "case") else "tars", what, ask=yes)
    elif a in ("sensors_get", "sensors_use"):
        key = body.get("robot") if body.get("robot") in ("tars", "case") else "tars"
        try:
            b = state.body(key)
            if a == "sensors_use":
                b.sensors_use(**{k: bool(v) for k, v in (body.get("use") or {}).items()
                                 if k in ("tilt", "floor", "ahead")})
            s = (b.status() or {}).get("sensors") or {}
        except Exception as e:  # noqa: BLE001 - body off, or sensors not running
            return {"ok": False, "message": f"couldn't reach his sensors: {e}"}
        if not s:
            return {"ok": False, "message": "his sensors aren't running"}
        return {"ok": True, "message": "saved: he ignores the ones switched off" if a == "sensors_use" else "",
                "use": s.get("use") or {}, "parts": s.get("parts") or {}}
    elif a == "voice_here":
        import tars_pc_voice
        on = not tars_pc_voice.settings("tars")["voice_here"]
        for key in tars_robot_keys():
            tars_pc_voice.set_setting("voice_here", on, key)
        state.message = "voices play on the PC when a body's off" if on else "no voices on the PC"
    elif a == "mute":
        import tars_robot
        port = tars_robot.ROBOTS[robot]["chat_port"]
        try:                                   # through his brain, so he stops mid-sentence too
            out = _post_local(port, "/api/action", {"name": "mute"})
        except Exception:  # noqa: BLE001 - brain not running: flip the switch on disk
            import tars_pc_voice
            on = tars_pc_voice.set_setting("voice_muted", not tars_pc_voice.muted(robot), robot)
            out = {"message": f"{robot.upper()} {'muted' if on else 'unmuted'}"}
        state.message = out.get("message") or "done"
    elif a == "robot_toggle":
        if robot == "tars":
            return {"ok": False, "message": "TARS's brain is the tray's own: it always runs."}
        state.toggle_robot(robot)
    elif a == "robot_chat":
        state.chat_with(robot)
    elif a == "voice_page":
        state.voice_training(robot)
    elif a == "mind_setup":
        state.voice_job("mind_train/setup.sh")
    elif a == "mind_train":
        state.mind_train(robot)
    elif a == "mind_judge":
        state.mind_judge()
    elif a == "mind_stock":
        state.mind_stock()
    elif a == "voice_setup":
        state.voice_job("setup.sh")
    elif a == "voice_train":
        state.voice_job("train.sh", robot)
    elif a == "voice_make":
        state.voice_job("export.sh", robot)
    elif a == "voice_hear":
        which = body.get("which") if body.get("which") in ("trained", "community") else "trained"
        threading.Thread(target=lambda: _play_job(state, f"The {which} voice",
                                                  lambda: __import__("tars_pc_voice").compare(which, robot=robot), robot),
                         daemon=True).start()
        state.message = f"playing the {which} voice on the PC..."
    elif a == "voice_recut":
        threading.Thread(target=state.fix_clip_endings, args=(robot,), daemon=True).start()
        return {"ok": True, "message": "re-cutting the clips..."}
    elif a == "voice_sounds":
        threading.Thread(target=lambda: state.find_thinking_sounds(robot), daemon=True).start()
        state.message = "listening to his recordings for hmm, um and uh (a few minutes)..."
    elif a == "voice_hear_sounds":
        import tars_pc_voice
        line = "Hmm. Let me think about that. Uh, yes. Um, probably."
        threading.Thread(target=lambda: _play_job(state, "Thinking sounds",
                                                  lambda: tars_pc_voice.compare("trained", line, robot), robot),
                         daemon=True).start()
        state.message = "playing his thinking sounds on the PC..."
    elif a in ("tune_get", "tune_play", "tune_save"):
        import tars_pc_voice
        tune = body.get("tune") if isinstance(body.get("tune"), dict) else {}
        if a == "tune_get":
            try:
                now = tars_pc_voice.tune_now(robot)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "message": f"couldn't load his voice: {e}"}
            if now is None:
                return {"ok": False, "message": "No trained voice yet: it's made when training finishes."}
            return {"ok": True, "tune": now}
        if a == "tune_play":
            if tars_pc_voice.model_for(robot)[1] != "trained":
                return {"ok": False, "message": "No trained voice yet: it's made when training finishes."}
            text = str(body.get("text") or "").strip()[:300] or \
                "Hmm. Humor setting, seventy five percent. Self destruct sequence, in T minus ten, nine..."
            threading.Thread(target=lambda: _play_job(state, "Tuner", lambda: tars_pc_voice.try_tune(robot, tune, text), robot),
                             daemon=True).start()
            state.message = "making it (the first time takes a moment)..."
        else:
            try:
                kept = tars_pc_voice.save_tune(robot, tune)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "message": f"couldn't save: {e}"}
            state.message = ("saved: the PC uses it now. 'Use trained on body' takes it to his body")
            return {"ok": True, "message": state.message, "tune": kept}
    elif a in ("mood_get", "mood_set", "mood_play"):
        import tars_pc_voice
        mood = str(body.get("mood") or "")
        if a == "mood_get":
            return {"ok": True, "moods": list(tars_pc_voice.MOODS),
                    "speeds": tars_pc_voice.mood_speeds(robot)}
        if mood not in tars_pc_voice.MOODS:
            return {"ok": False, "message": "Which mood?"}
        speed = body.get("speed")
        speed = None if speed in (None, "", False) else speed
        if a == "mood_set":
            data, _ = tars_pc_voice.set_mood_speed(robot, mood, speed)

            def to_body():                         # in the background: a body that's off
                try:                               # mustn't hold up the page
                    state.body(robot).mood_speeds(mood, data.get(mood))
                except Exception:  # noqa: BLE001 - it gets them at the next connect
                    pass
            threading.Thread(target=to_body, daemon=True).start()
            return {"ok": True, "speeds": data,
                    "message": f"{mood}: " + (f"{data[mood]} %" if mood in data else "his tuned pace")}
        text = str(body.get("text") or "").strip()[:300] or "Hmm. That is a very interesting idea, Cooper."
        threading.Thread(target=lambda: _play_job(state, f"{mood.capitalize()} mood",
                                                  lambda: tars_pc_voice.try_mood(robot, mood, speed, text), robot),
                         daemon=True).start()
        state.message = "making it..."
    elif a.startswith("wake_"):
        return _wake_action(state, a, body)
    elif a in ("legs_test", "legs_stop"):
        key = body.get("robot") or "tars"
        if key not in tars_robot.ROBOTS:
            return {"ok": False, "message": "no such robot"}
        move = body.get("move") if body.get("move") in ("stand", "step_forward", "step_forward_lift", "step_forward_old", "step_backward", "turn_left", "turn_right", "look_up") else "stand"
        try:
            b = state.body(key)
            b.stop() if a == "legs_stop" else b.start_move(move)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"{tars_robot.ROBOTS[key]['name']}'s body: {e}"}
        return {"ok": True, "message": "stopped" if a == "legs_stop" else move.replace("_", " ") + "…"}
    elif a == "legs_go":
        key = body.get("robot") or "tars"
        if key not in tars_robot.ROBOTS:
            return {"ok": False, "message": "no such robot"}
        try:
            out = state.body(key).calibrate_legs(go={"pose": body.get("pose"), "speed": body.get("speed", 0.5)})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"{tars_robot.ROBOTS[key]['name']}'s body: {e}"}
        return {"ok": True, "message": body.get("label") or "", "legs": out}
    elif a in ("legs_get", "legs_hold", "legs_preset", "legs_release", "legs_save"):
        key = body.get("robot") or "tars"
        if key not in tars_robot.ROBOTS:
            return {"ok": False, "message": "no such robot"}
        b = state.body(key)
        try:
            if a == "legs_release":
                b.release()
                out = b.calibration()
            elif a == "legs_get":
                out = b.calibration()
            elif a == "legs_preset":
                out = b.calibrate_legs(preset=True)
            elif a == "legs_hold":
                out = b.calibrate_legs(joint=body.get("joint"), value=int(body.get("value")))
            else:
                extra = {"hold_after_move": bool(body["hold_after_move"])} if "hold_after_move" in body else {}
                if "speed" in body:
                    extra["speed"] = float(body["speed"])
                if "reach" in body:
                    extra["reach"] = float(body["reach"])
                if "height" in body:
                    extra["height"] = float(body["height"])
                if "timing" in body:
                    extra["timing"] = body["timing"]
                if "poses" in body:
                    extra["poses"] = body["poses"]
                out = b.calibrate_legs(save={k: int(v) for k, v in (body.get("save") or {}).items()}, **extra)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"{tars_robot.ROBOTS[key]['name']}'s body: {e}"}
        msg = {"legs_save": (f"move speed {float(body['speed']):g}x" if "speed" in body else
                             f"forward reach {float(body['reach']):g}x" if "reach" in body else
                             f"step height {float(body['height']):g}x" if "height" in body else
                             ("step timing reset" if not (body.get("timing") or {}).get("speeds") else "step timing saved")
                             if "timing" in body else
                             ("positions back to built-in" if not (body.get("poses") or {}).get("poses") else "positions saved")
                             if "poses" in body else
                             "legs hold after moves" if body.get("hold_after_move") else "legs go limp after moves")
               if ("hold_after_move" in body or "speed" in body or "reach" in body or "height" in body or "timing" in body or "poses" in body) and not body.get("save") else "calibration saved on his Pi", "legs_preset": "holding the assembly position",
               "legs_release": "servos released (limp)"}.get(a, "")
        return {"ok": True, "message": msg, "legs": out}
    elif a in ("builder_open", "builder_close"):
        door = getattr(state, "builder", None)
        if door is None:
            return {"ok": False, "message": "builder access isn't running (restart the tray)"}
        if a == "builder_close":
            door.close()
            return {"ok": True, "message": "Claude's builder access is closed"}
        m = door.open(body.get("minutes") or 30, "Endurance")
        return {"ok": True, "message": f"Claude can come in for {m} minutes"}
    elif a == "becoming_drop":
        import tars_self
        text = str(body.get("text") or "")
        out = tars_self.drop(text, _becoming_file(robot or "tars"))
        return {"ok": out.startswith("Dropped"), "message": out}
    elif a == "voice_to_body":
        threading.Thread(target=lambda: state.put_trained_voice_on_body(robot), daemon=True).start()
        state.message = "sending the trained voice to his body (it takes a minute)..."
    elif a == "voice_community":
        state.body_voice(robot, "community")
    elif a == "voice_sample":
        import tars_robot
        wav = os.path.join(os.path.expanduser("~"), tars_robot.ROBOTS[robot]["folder"],
                           "voice-training", "model", "sample.wav")
        if not os.path.exists(wav):
            return {"ok": False, "message": "No sample yet: it's made when training finishes."}
        state.open_path(wav)
    elif a == "relearn":
        if not name or body.get("what") not in ("voice", "face"):
            return {"ok": False, "message": "Who, and voice or face?"}
        state.relearn(name, body["what"], agree=yes)
    elif a == "learn_new":
        if not name:
            return {"ok": False, "message": "Type their name first."}
        state.learn_someone_new(ask=lambda *_: name, agree=yes)
    elif a == "rename":
        new = str(body.get("to") or "").strip()
        if not name or not new:
            return {"ok": False, "message": "Type the new name first."}
        state.rename_someone(name, ask=lambda *_: new)
    elif a == "forget":
        state.forget_someone(name, ask=yes)
    else:
        return {"ok": False, "message": f"Unknown button: {a}"}
    msg = state.message or "done"
    return {"ok": not str(msg).startswith("couldn't"), "message": msg}


def tars_robot_keys():
    import tars_robot
    return list(tars_robot.ROBOTS)


def _post_local(port, path, body):
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


# ---- the server --------------------------------------------------------------------------------

BACKDROPS = (("backdrop.jpg", "image/jpeg"), ("backdrop.jpeg", "image/jpeg"),
             ("backdrop.png", "image/png"), ("backdrop.webp", "image/webp"))


def backdrop(folder=None):
    """A picture of G's own for behind the cards, kept in .claude_tars (never in the repo).
    (path, type), or None: then the page draws its own black hole."""
    import tars_robot
    folder = folder or tars_robot.SHARED
    for name, ctype in BACKDROPS:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return path, ctype
    return None


def make_server(state, port=CONTROL_PORT, host="127.0.0.1", opener=None):
    files = {"/": ("control.html", "text/html; charset=utf-8"),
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
            host_ = (self.headers.get("Host") or "").split(":")[0]
            origin = self.headers.get("Origin")
            if host_ not in ("127.0.0.1", "localhost"):
                return False
            return origin in (None, "null") or urllib.parse.urlsplit(origin).hostname in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._local_only():
                return self._send(403, {"error": "local only"})
            path = urllib.parse.urlsplit(self.path).path
            if path in files:
                name, ctype = files[path]
                try:
                    with open(os.path.join(UI, name), "rb") as f:
                        return self._send(200, f.read(), ctype)
                except OSError:
                    return self._send(404, {"error": "missing"})
            if path == "/api/control/state":
                return self._send(200, snapshot(state))
            if path == "/backdrop":
                found = backdrop()
                if not found:
                    return self._send(404, {"error": "no backdrop picture"})
                with open(found[0], "rb") as f:
                    return self._send(200, f.read(), found[1])
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._local_only():
                return self._send(403, {"error": "local only"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 10_000)) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad JSON"})
            if self.path == "/api/control/open":       # the chat window's gear button
                (opener or open_window)()
                return self._send(200, {"ok": True})
            if self.path == "/api/control/do":
                try:
                    out = do(state, body)
                except Exception as e:  # noqa: BLE001
                    out = {"ok": False, "message": f"couldn't: {e}"}
                try:
                    state.refresh()
                except Exception:  # noqa: BLE001
                    pass
                return self._send(200, out)
            self._send(404, {"error": "not found"})

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            import sys
            if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
                return
            super().handle_error(request, client_address)

    return Server((host, port), Handler)


def start(state, port=CONTROL_PORT, tries=60, sleep=time.sleep):
    """Serve the Control Center from the tray's process, in the background. After an update the
    old tray may still hold the port for a moment, so it keeps trying for a minute."""
    def run():
        for _ in range(tries):
            try:
                server = make_server(state, port)
            except OSError:
                sleep(1)
                continue
            server.daemon_threads = True
            state.control_server = server
            server.serve_forever()
            return
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def open_window(popen=None, port=CONTROL_PORT):
    """Its own app window (Edge or Chrome, no address bar). Closing it leaves everything running."""
    import subprocess
    import tars_chat_app
    popen = popen or subprocess.Popen
    if tars_chat_app.bring_to_front("Endurance"):        # already open: that one, not another
        return True
    browser = tars_chat_app.find_app_browser()
    if browser:
        popen([browser, f"--app={url(port)}", "--window-size=1280,800"], close_fds=True)
    else:
        import webbrowser
        webbrowser.open(url(port))
    return True
