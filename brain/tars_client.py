"""Talks to TARS's web API (pi/). Standard library only."""
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://tars.local:8080"
# Set by tars_pc_voice.install(): say() falls back to the PC's speakers when the body's off.
SAY_HOOK = None
TURNS = False      # the voice program turns this on: take turns out loud with the other robot


class TarsError(Exception):
    pass


class _Unreachable(TarsError):
    """Nothing answered at that address (as opposed to TARS answering "no")."""


def _ipv4_for_local(url):
    """Windows often answers a .local name with an IPv6 address first, which the Pi
    may not answer on, so every call stalls until it times out. Look up the IPv4
    address once and use that. Any other address is left as it is."""
    import socket
    import urllib.parse
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if not host.endswith(".local"):
        return url
    try:
        ip = socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]
    except OSError:
        return url  # not found right now: keep the name and let the call report it
    netloc = ip + (f":{parts.port}" if parts.port else "")
    return urllib.parse.urlunsplit(parts._replace(netloc=netloc))


def backup_env():
    """The setting with this robot's backup addresses: TARS_URL_BACKUP, CASE_URL_BACKUP..."""
    robot = (os.environ.get("TARS_ROBOT") or "tars").strip().upper()
    return f"{robot}_URL_BACKUP"


PRIMARY_RETRY_S = 120   # on a backup address: try his main one again this often


class Tars:
    def __init__(self, url=None, token=None, idle=None, backups=None, clock=time.monotonic, log=print):
        self.primary = _ipv4_for_local((url or os.environ.get("TARS_URL") or DEFAULT_URL).rstrip("/"))
        self.url = self.primary
        # Other ways to reach his body (TARS_URL_BACKUP, comma-separated): his wired address,
        # say. His main address stays first; a backup is only used while the main one won't answer.
        # Each robot has his own: TARS_URL_BACKUP is TARS's, CASE_URL_BACKUP is CASE's. CASE's
        # brain must never fall back to TARS's backup address and end up driving TARS's body.
        extra = backups if backups is not None else (os.environ.get(backup_env()) or "").split(",")
        self.backups = [_ipv4_for_local(u.strip().rstrip("/")) for u in extra if u and u.strip()]
        self.clock, self.log, self._tried_primary = clock, log, clock()
        self.token = token if token is not None else os.environ.get("TARS_TOKEN") or None
        # An idle moment's own calls carry a header so TARS doesn't count them as someone using him.
        self.idle = bool(os.environ.get("TARS_IDLE")) if idle is None else idle

    def _request(self, method, path, body=None, timeout=5.0, raw=False):
        if self.url != self.primary and self.clock() - self._tried_primary > PRIMARY_RETRY_S:
            self._tried_primary = self.clock()            # on a backup: is his main one back?
            try:
                out = self._request_at(self.primary, method, path, body, min(timeout, 3.0), raw)
                self.log(f"TARS answers at his main address again ({self.primary}).")
                self.url = self.primary
                return out
            except _Unreachable:
                pass
        try:
            return self._request_at(self.url, method, path, body, timeout, raw)
        except _Unreachable as first:
            for alt in [u for u in [self.primary, *self.backups] if u != self.url]:
                try:
                    out = self._request_at(alt, method, path, body, min(timeout, 4.0), raw)
                except _Unreachable:
                    continue
                self.log(f"TARS isn't answering at {self.url}; reached him at {alt} instead.")
                self.url, self._tried_primary = alt, self.clock()
                return out
            raise TarsError(str(first)) from None

    def _request_at(self, url, method, path, body=None, timeout=5.0, raw=False):
        headers = {"X-TARS-Idle": "1"} if self.idle else {}
        data = None
        if method == "POST":
            if isinstance(body, bytes):
                data = body
                headers["Content-Type"] = "audio/wav"
            else:
                data = json.dumps(body or {}).encode()
                headers["Content-Type"] = "application/json"
            if self.token:
                headers["X-TARS-Token"] = self.token
        req = urllib.request.Request(url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = r.read()
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read()).get("error", "")
            except Exception:  # noqa: BLE001
                detail = ""
            raise TarsError(f"TARS said no ({e.code}): {detail or e.reason}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise _Unreachable(f"Can't reach TARS at {url} ({getattr(e, 'reason', e)}). "
                               "Is it powered on, on Wi-Fi, and is the TARS program running?") from None
        return payload if raw else json.loads(payload)

    def status(self):
        return self._request("GET", "/status")

    def moves(self):
        return self._request("GET", "/moves")

    def snapshot(self):
        return self._request("GET", "/snapshot.jpg", raw=True)

    def pronunciations(self):
        return self._request("GET", "/pronounce")

    def pronounce(self, word, say_as=""):
        return self._request("POST", "/pronounce", {"word": word, "say_as": say_as})

    def clip(self, seconds=3.0, frames=6):
        """A short clip: [(seconds in, jpeg bytes)]."""
        import base64
        out = self._request("GET", f"/clip?seconds={float(seconds)}&frames={int(frames)}",
                            timeout=float(seconds) + 15)
        return [(f["t"], base64.b64decode(f["jpeg"])) for f in out.get("frames", [])]

    def stop(self):
        return self._request("POST", "/stop")

    def release(self):
        return self._request("POST", "/release")

    def transcript(self, after=0, wait=0):
        """Lines of the running transcript newer than `after`: (items, latest_id)."""
        out = self._request("GET", f"/transcript?after={int(after)}&wait={float(wait)}",
                            timeout=float(wait) + 10)
        return out.get("items", []), out.get("latest", after)

    def note(self, who, text, kind="note"):
        """Add a line to the transcript (what he heard, why he chose something)."""
        return self._request("POST", "/transcript", {"who": who, "text": text, "kind": kind})

    def restart(self):
        """Restart his program on the Pi, which pulls the latest code from GitHub first."""
        return self._request("POST", "/restart", {})

    def sleep(self):
        """Doze: camera off, screen dark, servos limp. "Hey TARS" or any use wakes him."""
        return self._request("POST", "/sleep", {})

    def wake(self):
        return self._request("POST", "/wake", {})

    def debug(self, on=True, hours=3):
        """Debug mode on the body: a Wi-Fi/power/temperature line every 15 s in his log."""
        return self._request("POST", "/debug", {"on": bool(on), "hours": hours})

    def calibrate_sensors(self):
        """Re-record "upright" and the normal floor distance (he must be standing upright, still,
        on a flat floor). Takes effect at once."""
        return self._request("POST", "/calibrate_sensors", {}, timeout=15.0)

    def sensors_use(self, **parts):
        """Which sensors he trusts: tilt, floor, ahead (True/False). Takes effect at once."""
        return self._request("POST", "/sensors_use", parts, timeout=10.0)

    def calibration(self):
        """Each leg joint's ends, assembly position and where it's held now."""
        return self._request("GET", "/calibration")

    def calibrate_legs(self, **change):
        """joint=..., value=... holds one servo; preset=True holds all four at the assembly
        position; save={setting: value} writes the leg calibration into tars.json."""
        return self._request("POST", "/calibrate_legs", change, timeout=10.0)

    def selfcheck(self):
        """His body's own check: network (address, router, internet), how long since the PC
        talked to him, every part, and a spoken "summary"."""
        return self._request("GET", "/selfcheck", timeout=20.0)

    def fix_wifi(self):
        """Wi-Fi off and on again on the Pi. He drops off for about half a minute."""
        return self._request("POST", "/fix", {"what": "wifi"})

    def reboot(self):
        """Reboot the whole Pi (stuck camera, sound card dropped off). Back in about a minute."""
        return self._request("POST", "/reboot", {"confirm": True})

    def shutdown(self):
        """Say goodbye, go limp and power the Pi off. It needs switching back on by hand."""
        return self._request("POST", "/shutdown", {"confirm": True})

    def say(self, text, emotion=None, speed=None, filler=False):
        if TURNS:                        # the other robot mid-sentence: wait, or drop a filler
            import tars_turns
            if not tars_turns.before_speaking(text, filler=filler):
                return {"skipped": "the other robot is talking"}
        if SAY_HOOK is not None:
            return SAY_HOOK(self, text, emotion, speed, filler)
        return self.say_on_body(text, emotion, speed, filler)

    def say_on_body(self, text, emotion=None, speed=None, filler=False, silent=False, timeout=5.0):
        """Speak through his body. silent: muted, so only his screen and transcript get it."""
        body = {"text": text}
        if silent:
            body["silent"] = True
        if filler:
            body["filler"] = True
        if emotion:
            body["emotion"] = emotion
        if speed:
            body["speed"] = speed
        return self._request("POST", "/say", body, timeout=timeout)

    def upload_voice(self, name, data):
        """Send a trained voice file to his body (TARS-trained.onnx, then its .onnx.json)."""
        return self._request("POST", f"/voice_upload?file={urllib.parse.quote(name)}", data, timeout=300)

    def upload_wake_model(self, name, data):
        """Send a trained wake word (hey_case.onnx, then hey_case_meta.json) to his body."""
        return self._request("POST", f"/wake_model?file={urllib.parse.quote(name)}", data, timeout=120)

    def use_voice(self, which):
        """"trained" or "community": his body switches voice and restarts."""
        return self._request("POST", "/voice_use", {"voice": which}, timeout=15)

    def show(self, text, seconds=15):
        return self._request("POST", "/display", {"text": text, "seconds": seconds})

    def listen(self, seconds):
        return self._request("POST", "/listen", {"seconds": seconds}, timeout=seconds + 15, raw=True)

    def play(self, wav_bytes, name="a sound"):
        """Play a sound effect through his speaker (the WAV itself is sent)."""
        from urllib.parse import quote
        return self._request("POST", "/play?name=" + quote(str(name)[:80]), wav_bytes, timeout=20)

    def wake_samples(self):
        """The wake word's fingerprints for learning G's voice, and its threshold."""
        return self._request("GET", "/wake_samples", timeout=30)

    def wake_personal(self, model):
        """Send a personal wake model (or {"off": True} to go back to the stock one)."""
        return self._request("POST", "/wake_personal", model, timeout=30)

    def listen_again(self, seconds=8):
        """Keep the mic open for a follow-up once he's finished speaking, no wake word needed."""
        return self._request("POST", "/listen_again", {"seconds": seconds})

    def mood_speeds(self, mood=None, speed=False):
        """Each mood voice's own speed. With mood and speed (50-200, or None), sets one."""
        if mood:
            return self._request("POST", "/mood_speeds", {"mood": mood, "speed": speed or None})
        return self._request("GET", "/mood_speeds")

    def mood_loudness(self, mood=None, db=False):
        """Each mood's loudness in dB against his everyday level. With mood and db (-12 to +6,
        or None for the default), sets one."""
        if mood:
            return self._request("POST", "/mood_loudness", {"mood": mood, "db": None if db is None else db})
        return self._request("GET", "/mood_loudness")

    def wake_voice(self, mood=None, speed=False):
        """The mood voice (and own speed) for his reply to "Hey TARS". With mood and/or speed
        (50-200, or None for his overall speed), sets them."""
        body = {}
        if mood:
            body["mood"] = mood
        if speed is not False:
            body["speed"] = speed
        if body:
            return self._request("POST", "/wake_voice", body)
        return self._request("GET", "/wake_voice")

    def levels(self, **changes):
        """Speaker volume and mic level, 0-100. With changes (volume=, mic=), sets them."""
        if changes:
            return self._request("POST", "/levels", changes)
        return self._request("GET", "/levels")

    def persona(self, **changes):
        if changes:
            return self._request("POST", "/persona", changes)
        return self._request("GET", "/persona")

    def next_heard(self, after, wait=25):
        """Wait for the next thing said to TARS. Returns (id, kind, payload) or (latest_id, None, None)."""
        req = urllib.request.Request(f"{self.url}/heard?after={int(after)}&wait={wait}")
        try:
            with urllib.request.urlopen(req, timeout=wait + 10) as r:
                num = int(r.headers.get("X-Heard-Id", after))
                if r.status == 204:
                    return num, None, None
                body = r.read()
                if r.headers.get("Content-Type", "").startswith("audio/"):
                    return num, "wav", body
                return num, "text", json.loads(body)["text"]
        except urllib.error.HTTPError as e:
            raise TarsError(f"TARS said no ({e.code}) to /heard") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TarsError(f"Can't reach TARS at {self.url} ({getattr(e, 'reason', e)}).") from None

    def start_move(self, name, times=1, trial=None):
        """trial: other numbers for a turn, just this once (tars_practice). Nothing is saved."""
        return self._request("POST", "/move", {"name": name, "times": times, **({"try": trial} if trial else {})})

    def move(self, name, times=1, timeout=90.0, poll=0.2):
        """Do a move and wait for it to finish. Returns (seconds taken, final status)."""
        started = self.start_move(name, times)["started"]
        t0 = time.monotonic()
        while True:
            time.sleep(poll)
            status = self.status()
            if not status["legs"]["moving"]:
                return started, time.monotonic() - t0, status
            if time.monotonic() - t0 > timeout:
                self.stop()
                raise TarsError(f"{name} took longer than {timeout:.0f} s; asked TARS to stop.")
