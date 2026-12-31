"""Small HTTP control server (standard library only).

  GET  /              control page: video, move buttons, say, listen
  GET  /status        current state as JSON
  GET  /moves         the moves TARS knows, with a line about each
  GET  /stream.mjpg   live video (MJPEG)
  GET  /snapshot.jpg  take a picture now (the camera is off until one's wanted)
  GET  /log          his recent log lines: ?after=<last id seen> -> {"lines": [[id, text]], "last", "started"}
  GET  /mood_loudness each mood's loudness in dB; POST {"mood", "db"} (null = default)
  GET  /pronounce     words he says differently; POST {"word", "say_as"} ("" = say it plainly)
  GET  /clip          a short clip: ?seconds=3&frames=6 -> {"frames": [{"t", "jpeg" (base64)}]}
  GET  /last.jpg      the last picture taken, without taking a new one
  GET  /health        his self-check: every part, ok / problem / not fitted (?test=1 also
                      takes a test picture)
  POST /move          {"name": "step_forward", "times": 1}   starts a move, returns at once
  POST /stop          cut the current move short and return to standing
  POST /release       let the leg servos go limp now
  POST /shutdown      {"confirm": true}   say goodbye, go limp, then power the Pi off
  POST /reboot        {"confirm": true}   go limp and reboot the whole Pi (back in about a minute)
  GET  /transcript?after=N&wait=S   everything he's said and shown, and what was said to him
  POST /transcript    {"who": ..., "text": ..., "kind": ...}   add a line (the PC does)
  POST /restart       restart his program, which pulls the latest code from GitHub first
  GET  /selfcheck     what's wrong, from his body alone: network, the PC, every part (+ "summary")
  POST /fix           {"what": "wifi"}: Wi-Fi off and on again
  POST /sleep         doze: camera off, screen dark, servos limp; "Hey TARS" or any use wakes him
  POST /wake          wake up now
  GET  /screen.png    what the front screen is showing right now
  POST /say           {"text": "...", "emotion": "joy"}   speak (emotion optional, TARS voice)
  POST /display       {"text": "...", "seconds": 15}      show text on the screen ("" clears)
  GET  /heard?after=N&wait=25   next thing said after "Hey TARS" (audio/wav, or JSON for
                      typed text) with its number in X-Heard-Id; 204 if nothing yet
  POST /heard         {"text": "...", "via": "chat"?} or a WAV body: talk to TARS without the wake word
  GET/POST /persona   {"mode": "claude"|"tars", "honesty": 0-100, "humor": 0-100}
  POST /play          WAV file as the body       play it through the speaker
  POST /listen        {"seconds": 1..30}         record the mic, returns a WAV

If the TARS_TOKEN environment variable is set, POST requests must send the same
value in an X-TARS-Token header.
"""
import json
import re
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .audio import Busy
from .netwatch import restart_wifi as netwatch_mod_restart
from .legs import Busy as LegsBusy
from .moves import MOVES, TRAVEL

STATIC = Path(__file__).parent / "static"
MAX_JSON = 16384
MAX_SOUND = 8 * 1024 * 1024     # a sound effect sent from the PC (/play), as a WAV
MAX_VOICE = 200 * 1024 * 1024   # a trained voice sent from the PC (/voice_upload)
MAX_WAV = 5 * 1024 * 1024


class BadRequest(Exception):
    pass


def _number(data, key, default=0.0):
    try:
        value = float(data.get(key, default))
    except (TypeError, ValueError):
        raise BadRequest(f"{key} must be a number") from None
    if not math.isfinite(value):
        raise BadRequest(f"{key} must be a finite number")
    return value


CAL_NAMES = {   # joint -> (its two ends' setting names, the assembly-position setting)
    "left_height": ["left_up_height", "left_down_height", "preset_left_height"],
    "right_height": ["right_up_height", "right_down_height", "preset_right_height"],
    "left_leg": ["forward_left_leg", "back_left_leg", "preset_left_leg"],
    "right_leg": ["forward_right_leg", "back_right_leg", "preset_right_leg"],
}


def make_server(legs, host, port, token=None, camera=None, speaker=None, mic=None, display=None,
                heard=None, persona=None, listener=None, power_off=None, sleeper=None,
                restart=None, sensors=None, transcript=None, watcher=None, vitals=None,
                cfg=None, startup=None, levels=None, wake_voice=None, mood_speeds=None,
                pronounce=None, mood_loudness=None, fan=None, netwatch=None):
    token = token if token is not None else os.environ.get("TARS_TOKEN") or None
    index = (STATIC / "index.html").read_bytes()
    stopping = threading.Event()

    last_use = [time.monotonic() - 1e9]   # when someone last used TARS (not counting idle moments)
    started = time.monotonic()

    def full_status():
        return {
            "legs": legs.status(),
            "uptime_s": round(time.monotonic() - started),
            "change": watcher.status() if watcher else None,
            "vitals": vitals.status() if vitals else None,
            "camera": camera is not None,
            "photo": camera.status() if hasattr(camera, "status") else None,
            "speaker": speaker.status() if speaker else None,
            "mic": mic is not None,
            "display": display is not None,
            "persona": persona.to_dict() if persona else None,
            "wake": None if not listener else {
                "listening_for_wake_word": listener.error is None,
                "capturing": listener.capturing,
                "error": listener.error,
            },
            "heard_latest": heard.latest_id() if heard else None,
            "busy": bool(legs.status()["moving"]
                         or (speaker and speaker.status().get("speaking"))
                         or (mic and mic.listening)
                         or (listener and listener.capturing)),
            "unused_for_s": round(time.monotonic() - last_use[0]),
            "asleep": bool(sleeper and sleeper.asleep),
            "sensors": sensors.status() if sensors else None,
            "fan": fan.status() if fan else None,
            "wifi_watchdog": netwatch.status() if netwatch else None,
        }

    moves_list = [{"name": n, "about": m["about"], "travels": n in TRAVEL} for n, m in MOVES.items()]

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self, limit):
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                raise BadRequest("bad Content-Length") from None
            if length < 0 or length > limit:
                raise BadRequest("body too large")
            return self.rfile.read(length)

        def _json(self, limit=MAX_JSON):
            try:
                data = json.loads(self._body(limit) or b"{}")
            except ValueError:
                raise BadRequest("body is not valid JSON") from None
            if not isinstance(data, dict):
                raise BadRequest("body must be a JSON object")
            return data

        # ---- GET --------------------------------------------------------

        def _note_use(self):
            # Idle moments mark their own calls so they don't count as someone using TARS.
            if not self.headers.get("X-TARS-Idle"):
                last_use[0] = time.monotonic()
                if sleeper:
                    sleeper.wake()           # anyone using him wakes him

        def _note_pc(self):
            # The PC brain talks to him with Python's urllib (a phone or browser doesn't): any
            # call from it means it's here, even mid-way through a long answer.
            if self.headers.get("User-Agent", "").startswith("Python-urllib"):
                from . import selfcheck
                selfcheck.CONTACT.saw()

        def do_GET(self):
            self._note_pc()
            path = self.path.split("?")[0]
            if path in ("/", "/snapshot.jpg", "/stream.mjpg", "/clip"):
                self._note_use()
            if path == "/":
                self._send(200, index, "text/html; charset=utf-8")
            elif path == "/status":
                self._send(200, full_status())
            elif path == "/moves":
                self._send(200, moves_list)
            elif path == "/snapshot.jpg":
                jpeg = None
                if camera and not camera.closed:
                    if hasattr(camera, "snapshot"):
                        jpeg = camera.snapshot()          # switches the camera on for this
                    else:
                        got = camera.frames.wait_frame(0, timeout=2.0)
                        jpeg = got[1] if got else None
                if jpeg:
                    self._send(200, jpeg, "image/jpeg")
                else:
                    self._send(503, {"error": "no camera" if not camera else
                                     "TARS is asleep" if camera.closed else "no picture"})
            elif path == "/clip":
                from urllib.parse import parse_qs, urlparse
                q = parse_qs(urlparse(self.path).query)
                try:
                    secs = min(10.0, max(0.5, float(q.get("seconds", ["3"])[0])))
                    n = min(8, max(2, int(q.get("frames", ["6"])[0])))
                except ValueError:
                    return self._send(400, {"error": "seconds and frames are numbers"})
                if not camera or camera.closed or not hasattr(camera, "clip"):
                    return self._send(503, {"error": "no camera" if not camera else
                                            "TARS is asleep" if camera.closed else "no clips"})
                import base64
                got = camera.clip(secs, n)
                if not got:
                    return self._send(503, {"error": "no picture"})
                self._send(200, {"frames": [{"t": t, "jpeg": base64.b64encode(j).decode()}
                                            for t, j in got]})
            elif path == "/health":
                from . import health
                test = "test=1" in self.path
                self._send(200, {"checks": health.checks(
                    cfg, startup or {}, legs=legs, camera=camera, speaker=speaker, mic=mic,
                    listener=listener, display=display, sensors=sensors, watcher=watcher,
                    vitals=vitals, fan=fan, netwatch=netwatch, test_camera=test)})
            elif path == "/selfcheck":
                from . import health, selfcheck
                checks = health.checks(cfg, startup or {}, legs=legs, camera=camera, speaker=speaker,
                                       mic=mic, listener=listener, display=display, sensors=sensors,
                                       watcher=watcher, vitals=vitals, fan=fan, netwatch=netwatch)
                net = selfcheck.network()
                gone = selfcheck.CONTACT.gone_for()
                self._send(200, {"network": net, "pc_last_s": None if gone is None else round(gone),
                                 "summary": selfcheck.summary(net, gone, checks), "checks": checks})
            elif path == "/last.jpg":
                last = camera.last_photo() if hasattr(camera, "last_photo") else None
                if last:
                    n, taken, jpeg = last
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(jpeg)))
                    self.send_header("X-Photo-Number", str(n))
                    self.send_header("X-Photo-Taken", str(round(taken, 1)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(jpeg)
                else:
                    self._send(404, {"error": "no picture yet"})
            elif path == "/heard":
                self._get_heard()
            elif path == "/transcript":
                self._get_transcript()
            elif path == "/wake_samples":
                learn = getattr(listener, "learn", None) if listener else None
                det = getattr(listener, "_detector", None) if listener else None
                personal = getattr(det, "personal", None) if det else None
                self._send(200, {"threshold": getattr(det, "threshold", None),
                                 "samples": learn.all() if learn else [],
                                 "personal": personal.meta if personal else None})
            elif path == "/mood_speeds":
                self._send(200, mood_speeds.get() if mood_speeds else {})
            elif path == "/log":
                from urllib.parse import parse_qs, urlparse
                from . import logbuf
                try:
                    after = int(parse_qs(urlparse(self.path).query).get("after", ["0"])[0])
                except ValueError:
                    after = 0
                self._send(200, logbuf.BUFFER.after(after))
            elif path == "/pronounce":
                self._send(200, pronounce.get() if pronounce else {})
            elif path == "/mood_loudness":
                self._send(200, mood_loudness.get() if mood_loudness else {})
            elif path == "/wake_voice":
                if wake_voice:
                    self._send(200, {"mood": wake_voice.get(), "speed": wake_voice.speed()})
                else:
                    self._send(503, {"error": "no wake word"})
            elif path == "/calibration":
                self._send(200, self._cal())
            elif path == "/levels":
                if levels:
                    self._send(200, levels.get())
                else:
                    self._send(503, {"error": "no sound card control"})
            elif path == "/persona":
                if persona:
                    self._send(200, persona.to_dict())
                else:
                    self._send(503, {"error": "no persona"})
            elif path == "/screen.png":
                png = display.png() if display else None
                if png:
                    self._send(200, png, "image/png")
                else:
                    self._send(503, {"error": "no screen"})
            elif path == "/stream.mjpg":
                self._stream()
            else:
                self._send(404, {"error": "not found"})

        def _get_heard(self):
            if not heard:
                return self._send(503, {"error": "not listening"})
            from urllib.parse import parse_qs, urlsplit
            q = parse_qs(urlsplit(self.path).query)
            try:
                after = int(q.get("after", ["0"])[0])
                wait = max(0.0, min(30.0, float(q.get("wait", ["0"])[0])))
            except ValueError:
                return self._send(400, {"error": "after and wait must be numbers"})
            item = heard.wait_after(after, wait)
            if not item:
                self.send_response(204)
                self.send_header("X-Heard-Id", str(heard.latest_id()))
                self.end_headers()
                return
            num, kind, payload = item
            body = payload if kind == "wav" else json.dumps({"text": payload}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav" if kind == "wav" else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Heard-Id", str(num))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _stream(self):
            if not camera or camera.closed:
                return self._send(503, {"error": "no camera" if not camera else "TARS is asleep"})
            self.send_response(200)
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()
            last = 0
            holding = hasattr(camera, "hold")
            if holding:
                camera.hold()                        # live view: camera stays on while watched
            try:
                while not camera.closed and not stopping.is_set():
                    got = camera.frames.wait_frame(last, timeout=1.0)
                    if not got:
                        continue
                    last, jpeg = got
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # viewer went away
            finally:
                if holding:
                    camera.release()

        # ---- POST -------------------------------------------------------

        def do_POST(self):
            self._note_pc()
            if token and self.headers.get("X-TARS-Token") != token:
                return self._send(403, {"error": "bad token"})
            path = self.path.split("?")[0]
            route = {
                "/stop": self._stop, "/release": self._release, "/move": self._move,
                "/say": self._say, "/play": self._play, "/listen": self._listen,
                "/display": self._display, "/heard": self._post_heard, "/persona": self._persona,
                "/shutdown": self._shutdown, "/reboot": self._reboot, "/levels": self._levels,
                "/wake_voice": self._wake_voice,
                "/listen_again": self._listen_again, "/mood_speeds": self._mood_speeds,
                "/pronounce": self._pronounce, "/mood_loudness": self._mood_loudness,
                "/wake_personal": self._wake_personal,
                "/sleep": self._sleep, "/wake": self._wake, "/restart": self._restart,
                "/transcript": self._post_transcript,
                "/calibrate_sensors": self._calibrate_sensors,
                "/sensors_use": self._sensors_use,
                "/calibrate_legs": self._calibrate_legs,
                "/voice_upload": self._voice_upload, "/voice_use": self._voice_use,
                "/wake_model": self._wake_model, "/debug": self._debug, "/fix": self._fix,
            }.get(path)
            if not route:
                return self._send(404, {"error": "not found"})
            self._note_use()
            try:
                route()
            except BadRequest as e:
                self._send(400, {"error": str(e)})
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except (Busy, LegsBusy) as e:
                self._send(409, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:  # noqa: BLE001 - report it; a move in progress is unaffected
                self._send(500, {"error": repr(e)})

        def _stop(self):
            legs.stop_requests += 1
            legs.stop()
            self._send(200, full_status())

        def _calibrate_legs(self):
            """{"joint": "left_leg", "value": 320} holds one servo there; {"preset": true} holds
            all four at the assembly position; {"save": {"forward_left_leg": 210, ...}} writes
            the values into tars.json and uses them now."""
            data = self._json()
            if "go" in data:                           # Step timing's "Go here": one position, held
                g = data["go"] or {}
                try:
                    pose = legs.go_pose(g.get("pose") or [], g.get("speed", 0.5))
                except (TypeError, ValueError) as e:
                    raise BadRequest(str(e))
                return self._send(200, self._cal(went=pose))
            if data.get("save") or "poses" in data or "hold_after_move" in data or "speed" in data or "reach" in data or "height" in data or "timing" in data:
                from . import config as config_mod
                values = dict(data.get("save") or {})
                if "hold_after_move" in data:
                    values["release_after_move"] = not bool(data["hold_after_move"])
                if "speed" in data:                    # 1x normal, 2x twice as fast
                    values["move_time_scale"] = round(1.0 / max(0.5, min(3.3, float(data["speed"]))), 3)
                if "reach" in data:                    # forward moves' swing out front
                    values["step_reach"] = round(max(0.5, min(2.0, float(data["reach"]))), 2)
                if "timing" in data:                   # {"move": ..., "speeds": [...] or null to reset}
                    t = data["timing"] or {}
                    allm = dict(getattr(cfg, "move_speeds", None) or {})
                    if t.get("speeds"):
                        allm[t.get("move")] = t["speeds"]
                    else:
                        allm.pop(t.get("move"), None)
                    values["move_speeds"] = allm
                if "poses" in data:                    # {"move": ..., "poses": [[4]...] or null to reset}
                    t = data["poses"] or {}
                    allp = dict(getattr(cfg, "move_poses", None) or {})
                    if t.get("poses"):
                        allp[t.get("move")] = t["poses"]
                    else:
                        allp.pop(t.get("move"), None)
                    values["move_poses"] = allp
                if "height" in data:                   # walking moves' push down and pull up
                    values["step_height"] = round(max(0.5, min(2.0, float(data["height"]))), 2)
                saved = config_mod.save_legs(getattr(cfg, "path", None), values)
                legs.set_calibration(saved)
                return self._send(200, self._cal(saved=saved))
            if data.get("preset"):
                legs.preset()
                return self._send(200, self._cal())
            joint = data.get("joint")
            if joint not in CAL_NAMES:
                raise BadRequest(f"joint must be one of {', '.join(CAL_NAMES)}")
            try:
                legs.hold(joint, data.get("value"))
            except (TypeError, ValueError) as e:
                raise BadRequest(str(e))
            self._send(200, self._cal())

        def _cal(self, **extra):
            def _timing():
                from .moves import MOVES, speeds_of, timed
                mine = getattr(cfg, "move_speeds", None) or {}
                poses = getattr(cfg, "move_poses", None) or {}

                def built_in(n):
                    return [list(st[:4]) for st in MOVES[n]["steps"] if st[0] != "pause"]
                def fits(n, saved):              # saved for an older version of the move: drop it
                    return saved if saved and len(saved) == len(speeds_of(n)) else None
                return {n: {"phases": MOVES[n]["phases"], "default": speeds_of(n),
                            "now": fits(n, mine.get(n)) or speeds_of(n),
                            "poses_default": built_in(n), "poses": fits(n, poses.get(n)) or built_in(n),
                            "poses_mine": bool(fits(n, poses.get(n))),
                            "hold_at": MOVES[n].get("look_at")} for n in timed(None)}
            return {"joints": legs.calibration(), "released": legs.status()["released"],
                    "names": CAL_NAMES, "hold_after_move": not getattr(cfg, "release_after_move", True),
                    "move_time_scale": getattr(cfg, "move_time_scale", 1.0),
                    "step_reach": getattr(cfg, "step_reach", 1.0),
                    "step_height": getattr(cfg, "step_height", 1.0),
                    "can_try": bool(sensors and getattr(sensors.tilt, "motion", None)),   # turns he can practice
                    "can_try_steps": bool(sensors and getattr(sensors.tilt, "motion", None)),
                    "swap_turns": bool(getattr(cfg, "swap_turns", False)),
                    "timing": _timing(), "can_save": bool(getattr(cfg, "path", None)), **extra}

        def _release(self):
            legs.stop_requests += 1
            legs.release()
            self._send(200, full_status())

        def _fix(self):
            """{"what": "wifi"}: Wi-Fi off and on again (restart and reboot have their own)."""
            what = (self._json() or {}).get("what")
            if what != "wifi":
                return self._send(400, {"error": 'what must be "wifi" (/restart and /reboot do the rest)'})
            from . import selfcheck
            if selfcheck.saved_wifi() is False and restart:   # nothing saved to rejoin: restart,
                self._send(202, {"fixing": "wifi", "restarting": True})   # which puts it back
                return threading.Thread(target=restart, daemon=True).start()
            self._send(202, {"fixing": "wifi"})            # answer first: Wi-Fi's about to drop
            threading.Thread(target=netwatch_mod_restart, daemon=True).start()

        def _restart(self):
            if not restart:
                return self._send(503, {"error": "restarting isn't set up here"})
            self._send(202, {"restarting": True})
            threading.Thread(target=restart, daemon=True).start()

        def _voice_upload(self):
            """A voice trained on the PC: the body is the file (?file=TARS-trained.onnx, or its
            .onnx.json). Saved beside his own voice; nothing changes until /voice_use."""
            from urllib.parse import parse_qs, urlsplit
            from .audio import HES_DIR, HES_NAME, TRAINED_VOICE, TUNE_FILE, clean_tune, voice_dir
            if not cfg:
                return self._send(503, {"error": "no settings here"})
            name = (parse_qs(urlsplit(self.path).query).get("file") or [""])[0]
            sound = name.startswith(HES_DIR + "/") and HES_NAME.match(name[len(HES_DIR) + 1:])
            if name not in (TRAINED_VOICE, TRAINED_VOICE + ".json", TUNE_FILE) and not sound:
                raise BadRequest(f"file must be {TRAINED_VOICE}, {TRAINED_VOICE}.json or "
                                 f"{HES_DIR}/hmm_1.wav (a thinking sound)")
            data = self._body(MAX_VOICE)
            if not data:
                raise BadRequest("empty file")
            if name == TUNE_FILE:                    # settings: only known ones, in range
                try:
                    data = json.dumps(clean_tune(json.loads(data)), indent=1).encode()
                except ValueError:
                    raise BadRequest("trained-voice.json must be JSON") from None
            folder = voice_dir(cfg)
            if sound:
                folder, name = os.path.join(folder, HES_DIR), name[len(HES_DIR) + 1:]
            os.makedirs(folder, exist_ok=True)
            tmp = os.path.join(folder, name + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(folder, name))
            self._send(200, {"saved": name, "bytes": len(data)})

        def _wake_model(self):
            """A wake word model trained on the PC (?file=hey_case.onnx or hey_case_meta.json),
            saved in ~/.claude_wake/. Takes effect when wake_model names it, after a restart."""
            from urllib.parse import parse_qs, urlsplit
            name = (parse_qs(urlsplit(self.path).query).get("file") or [""])[0]
            if not re.fullmatch(r"hey_[a-z]{2,12}(\.onnx|_meta\.json)", name):
                raise BadRequest("file must be hey_<name>.onnx or hey_<name>_meta.json")
            data = self._body(8 * 1024 * 1024)
            if not data:
                raise BadRequest("empty file")
            if name.endswith(".json"):
                try:
                    json.loads(data)
                except ValueError:
                    raise BadRequest("the meta file must be JSON") from None
            folder = os.path.expanduser("~/.claude_wake")
            os.makedirs(folder, exist_ok=True)
            tmp = os.path.join(folder, name + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(folder, name))
            using = os.path.expanduser(getattr(cfg, "wake_model", "") or "") == os.path.join(folder, name)
            self._send(200, {"saved": name, "bytes": len(data), "in_use_after_restart": using})

        def _voice_use(self):
            """{"voice": "trained" | "community"}: pick his voice, then restart to load it. The
            community voice is never deleted, so switching back is always possible."""
            from .audio import TRAINED_VOICE, VOICE_CHOICE, voice_dir
            if not cfg:
                return self._send(503, {"error": "no settings here"})
            pick = str(self._json().get("voice") or "")
            if pick not in ("trained", "community"):
                raise BadRequest('voice must be "trained" or "community"')
            folder = voice_dir(cfg)
            trained = os.path.join(folder, TRAINED_VOICE)
            if pick == "trained" and not (os.path.isfile(trained) and os.path.isfile(trained + ".json")):
                raise BadRequest("no trained voice here yet: send it first (/voice_upload)")
            with open(os.path.join(folder, VOICE_CHOICE), "w", encoding="utf-8") as f:
                json.dump({"voice": pick}, f)
            self._send(202, {"voice": pick, "restarting": bool(restart)})
            if restart:
                threading.Thread(target=restart, daemon=True).start()

        def _calibrate_sensors(self):
            """Re-record "upright" and the normal floor distance. He must be standing still,
            upright, on a flat floor with nothing just in front of him."""
            if not sensors:
                return self._send(503, {"error": "the distance and tilt sensors aren't switched on "
                                                 "(sensors_enabled is false in tars.json)"})
            if legs.status().get("moving"):
                raise Busy("he's moving; wait until he's standing still")
            try:
                cal = sensors.calibrate()
            except RuntimeError as e:
                return self._send(503, {"error": str(e)})
            if cal.get("floor_problem") and sensors.use.get("floor", True):
                return self._send(503, {"error": "tilt calibrated, but " + cal["floor_problem"]})
            if not sensors.ranges and (sensors.use.get("floor", True) or sensors.use.get("ahead", True)):
                why = (startup or {}).get("Distance sensors") or sensors.status()["missing"]
                return self._send(503, {"error": "tilt calibrated, but " + why})
            self._send(200, {"calibrated": cal})

        def _sensors_use(self):
            """Which sensors to trust: {"tilt": true, "floor": false, "ahead": true}."""
            if not sensors:
                return self._send(503, {"error": "the sensors aren't running here"})
            body = self._json()
            try:
                use = sensors.set_use(**{k: v for k, v in body.items()})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            self._send(200, {"use": use})

        def _debug(self):
            """Debug mode on or off: {"on": true, "hours": 3}."""
            if not netwatch:
                return self._send(503, {"error": "the Wi-Fi watchdog isn't running here"})
            body = self._json()
            self._send(200, netwatch.set_debug(bool(body.get("on", True)), body.get("hours", 3)))

        def _sleep(self):
            if not sleeper:
                return self._send(503, {"error": "sleep mode isn't set up here"})
            sleeper.sleep()
            self._send(200, {"asleep": True})

        def _wake(self):
            if sleeper:
                sleeper.wake()
            self._send(200, {"asleep": False})

        def _reboot(self):
            self._shutdown(reboot=True)

        def _shutdown(self, reboot=False):
            if not power_off:
                return self._send(503, {"error": "shutting down isn't set up here"})
            if self._json().get("confirm") is not True:
                raise BadRequest('send {"confirm": true} to ' + ("reboot" if reboot else "shut TARS down"))
            legs.stop()
            spoken = 0.0
            if speaker:
                try:
                    speaker.say("Rebooting. Back in a minute." if reboot else "Shutting down. Goodnight.")
                    spoken = 4.0
                except Exception:  # noqa: BLE001 - a voice problem mustn't block the shutdown
                    pass
            self._send(202, {"rebooting": True} if reboot else {"shutting_down": True})

            def later():
                stopping.wait(spoken + 1.0)
                try:
                    legs.release()
                finally:
                    if reboot:
                        power_off("reboot")
                    else:
                        power_off()
            threading.Thread(target=later, daemon=True).start()

        def _move(self):
            data = self._json()
            name = data.get("name")
            if not isinstance(name, str) or name not in MOVES:
                raise BadRequest(f"unknown move {name!r}; GET /moves lists them")
            times = _number(data, "times", 1)
            if times != int(times):
                raise BadRequest("times must be a whole number")
            why_not = sensors.blocked(name) if sensors else None
            if why_not:
                return self._send(409, {"error": f"Not moving: {why_not}."})
            started = legs.start(name, int(times), **({"trial": data["try"]} if "try" in data else {}))
            self._send(202, {"started": started, "times": int(times)})

        def _say(self):
            data = self._json()
            text, emotion, speed = data.get("text", ""), data.get("emotion"), data.get("speed")
            kind = "filler" if data.get("filler") else "said"    # "One moment.": the chat shows it small
            if not isinstance(text, str):
                raise BadRequest("text must be a string")
            if emotion is not None and not isinstance(emotion, str):
                raise BadRequest("emotion must be a string")
            if not speaker or data.get("silent"):
                # No speaker fitted yet, or he's muted from the chat window: he still "said" it,
                # so it goes in the transcript (and the chat window) and on his screen, just
                # without sound.
                from .audio import without_beats
                text = without_beats(text)
                if transcript and text.strip():
                    transcript.add("TARS", text, kind)
                if display and text.strip():
                    try:
                        display.show_text(text, 15)
                    except Exception:  # noqa: BLE001
                        pass
                return self._send(200, {"saying": False, "no_speaker": not speaker,
                                        "muted": bool(data.get("silent"))})
            if getattr(speaker, "records_kind", False):
                return self._send(200, {"saying": speaker.say(text, emotion, speed, kind=kind)})
            self._send(200, {"saying": speaker.say(text, emotion, speed)})

        def _play(self):
            """Play a sound effect: the body is the WAV itself (?name=drumroll for the log)."""
            from urllib.parse import parse_qs, urlsplit
            if not speaker:
                return self._send(503, {"error": "no speaker"})
            name = (parse_qs(urlsplit(self.path).query).get("name") or ["a sound"])[0][:80]
            wav = self._body(MAX_SOUND)
            if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
                raise BadRequest("send the sound as a WAV file")
            speaker.play_wav(wav)
            if transcript:
                transcript.add("TARS", f"(played {name})", "said")
            self._send(200, {"playing": name})

        def _get_transcript(self):
            if not transcript:
                return self._send(503, {"error": "no transcript"})
            from urllib.parse import parse_qs, urlsplit
            q = parse_qs(urlsplit(self.path).query)
            try:
                after = int(q.get("after", ["0"])[0])
                wait = max(0.0, min(30.0, float(q.get("wait", ["0"])[0])))
            except ValueError:
                return self._send(400, {"error": "after and wait must be numbers"})
            self._send(200, {"items": transcript.after(after, wait), "latest": transcript.latest_id()})

        def _post_transcript(self):
            if not transcript:
                return self._send(503, {"error": "no transcript"})
            data = self._json()
            who, text, kind = data.get("who", "PC"), data.get("text", ""), data.get("kind", "note")
            if not all(isinstance(v, str) for v in (who, text, kind)) or not text.strip():
                raise BadRequest("who, text and kind must be strings, text not empty")
            self._send(200, {"id": transcript.add(who, text, kind)})

        def _post_heard(self):
            if not heard:
                return self._send(503, {"error": "not listening"})
            if self.headers.get("Content-Type", "").startswith("audio/"):
                body = self._body(MAX_WAV)
                if body[:4] != b"RIFF":
                    raise BadRequest("not a WAV file")
                return self._send(200, {"id": heard.add(body, "wav")})
            body = self._json()
            text = body.get("text", "")
            if not isinstance(text, str) or not text.strip():
                raise BadRequest("text must be a non-empty string")
            if transcript:
                who = body.get("who") if body.get("who") in ("TARS", "CASE") else "G"   # a crewmate, in the group chat
                transcript.add(who, text, body.get("via") if body.get("via") in ("chat", "group", "voice")
                               else "phone")
            self._send(200, {"id": heard.add(" ".join(text.split())[:500], "text")})

        def _persona(self):
            if not persona:
                return self._send(503, {"error": "no persona"})
            data = self._json()
            unknown = set(data) - {"mode", "honesty", "humor"}
            if unknown:
                raise BadRequest(f"unknown setting: {', '.join(sorted(unknown))}")
            self._send(200, persona.update(**data))

        def _wake_personal(self):
            """The PC sends G's personal wake model ({} or {"off": true} switches it off)."""
            det = getattr(listener, "_detector", None) if listener else None
            if not det or not cfg:
                return self._send(503, {"error": "no wake word listener"})
            data = self._json(limit=262144)
            from . import wake_learn
            if data.get("off"):
                det.personal = None
                try:
                    os.remove(os.path.expanduser(cfg.wake_personal_file))
                except OSError:
                    pass
                return self._send(200, {"personal": None})
            try:
                wake_learn.save_model(cfg.wake_personal_file, data)
            except (ValueError, KeyError, TypeError) as e:
                raise BadRequest(f"not a usable model: {e}")
            det.personal = wake_learn.load_model(cfg.wake_personal_file)
            self._send(200, {"personal": det.personal.meta if det.personal else None})

        def _mood_speeds(self):
            if not mood_speeds:
                return self._send(503, {"error": "no voice"})
            data = self._json()
            try:
                self._send(200, mood_speeds.set(str(data.get("mood", "")), data.get("speed")))
            except ValueError as e:
                raise BadRequest(str(e))

        def _mood_loudness(self):
            if not mood_loudness:
                return self._send(503, {"error": "no voice"})
            data = self._json()
            try:
                self._send(200, mood_loudness.set(str(data.get("mood", "")), data.get("db")))
            except ValueError as e:
                raise BadRequest(str(e))

        def _pronounce(self):
            if not pronounce:
                return self._send(503, {"error": "no voice"})
            data = self._json()
            try:
                self._send(200, pronounce.set(data.get("word", ""), data.get("say_as", "")))
            except ValueError as e:
                raise BadRequest(str(e))

        def _listen_again(self):
            if not listener:
                return self._send(503, {"error": "no wake word listener (no microphone?)"})
            data = self._json()
            seconds = data.get("seconds", 8)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 < seconds <= 30:
                raise BadRequest("seconds must be 1-30")
            listener.listen_again(seconds)
            self._send(200, {"listening_for": seconds})

        def _wake_voice(self):
            if not wake_voice:
                return self._send(503, {"error": "no wake word"})
            data = self._json()
            try:
                if "speed" in data:
                    wake_voice.set_speed(data["speed"])
                    if "mood" not in data:
                        return self._send(200, {"mood": wake_voice.get(), "speed": wake_voice.speed()})
                self._send(200, wake_voice.set(str(data.get("mood", ""))))
            except ValueError as e:
                raise BadRequest(str(e))

        def _levels(self):
            if not levels:
                return self._send(503, {"error": "no sound card control"})
            data = self._json()
            unknown = set(data) - {"volume", "mic", "speed"}
            if unknown:
                raise BadRequest(f"unknown setting: {', '.join(sorted(unknown))}")
            try:
                self._send(200, levels.set(volume=data.get("volume"), mic=data.get("mic"),
                                           speed=data.get("speed")))
            except ValueError as e:
                raise BadRequest(str(e))
            except RuntimeError as e:
                self._send(503, {"error": str(e)})

        def _display(self):
            if not display:
                return self._send(503, {"error": "no screen"})
            data = self._json()
            text = data.get("text", "")
            if not isinstance(text, str):
                raise BadRequest("text must be a string")
            seconds = _number(data, "seconds", 15)
            if not 1 <= seconds <= 600:
                raise BadRequest("seconds must be 1 to 600")
            display.show_text(text, seconds)
            self._send(200, {"showing": text})

        def _listen(self):
            if not mic:
                return self._send(503, {"error": "no mic"})
            seconds = _number(self._json(), "seconds", 5)
            self._send(200, mic.record(seconds), "audio/wav")

        def log_message(self, fmt, *args):
            pass  # the page polls /status several times a second; keep the log quiet

    class Server(ThreadingHTTPServer):
        daemon_threads = True  # open video streams must not block shutdown
        request_queue_size = 64  # ride out a brief hold-up without refusing the PC

        def shutdown(self):
            stopping.set()
            super().shutdown()

    server = Server((host, port), Handler)
    server.unused_for = lambda: time.monotonic() - last_use[0]   # for falling asleep
    return server
