"""His voice on the PC's own speakers, when his body is off (CASE: until he has one).

Every say() goes to the body first. If the body can't be reached, the same line is spoken here
instead, in his own voice, so a conversation in the chat window still talks back. For a while
after a miss the body isn't tried at all, so lines don't wait on a dead connection.

Two switches, per robot (his settings.json):
  voice_here   speak on the PC when the body's off (on by default; the Control Center)
  voice_muted  silence him everywhere: PC speakers and his body (the chat's mute button)
               Text still shows; his body still puts the words on his screen.

Voices, best first:
  his trained voice      .claude_<robot>\\voice-training\\model\\<NAME>.onnx (voice training)
  TARS: the TARS-AI community voice (the one his body uses), downloaded once
  CASE: a stock Piper voice (en_US ryan), until his own is trained
They're made with the body's own voice code (pi/tars/audio.py) and the piper-tts package, which
is installed the first time it's needed. Played with Windows' own sound (winsound).
"""
import json
import os
import queue
import sys
import threading
import time
import urllib.request

import tars_robot

HERE = os.path.dirname(os.path.abspath(__file__))
PI_DIR = os.path.join(os.path.dirname(HERE), "pi")
OFF_HOLD_S = 20.0            # after a miss, don't try the body again for this long
VOICES = {
    "tars": ("TARS.onnx", "https://huggingface.co/olivierdion007/TARS-AI/resolve/main/TARS.onnx"),
    "case": ("en_US-ryan-medium.onnx",
             "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx"),
}

_state = {"off_until": 0.0, "engine": None, "engine_key": None, "busy": False, "worker": None,
          "settings": (0.0, None)}
_q = queue.Queue()
_lock = threading.Lock()


# ---- switches -----------------------------------------------------------------------------------

def _settings_file(robot=None):
    return os.path.join(tars_robot.folder_of(robot or tars_robot.KEY), "settings.json")


def settings(robot=None):
    """voice_here (default on) and voice_muted (default off) for a robot."""
    out = {"voice_here": True, "voice_muted": False}
    try:
        with open(_settings_file(robot), encoding="utf-8") as f:
            data = json.load(f)
        out.update({k: bool(data[k]) for k in out if k in data})
        if isinstance(data.get("trained_voice"), dict):
            out["trained_voice"] = data["trained_voice"]
    except (OSError, ValueError):
        pass
    return out


def set_setting(key, value, robot=None):
    """Change one switch in a robot's settings.json, keeping everything else in it."""
    if key not in ("voice_here", "voice_muted"):
        raise KeyError(key)
    path = _settings_file(robot)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data[key] = bool(value)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    if key == "voice_muted" and value and (robot or tars_robot.KEY) == tars_robot.KEY:
        hush()                                  # muted mid-sentence: stop now
    return bool(value)


def muted(robot=None):
    return settings(robot)["voice_muted"]


# ---- the say() hook --------------------------------------------------------------------------

PROBE_S = 10.0               # with the body off, look for it in the background this often


def body_off():
    """Did the body miss recently? Then lines go straight to the PC."""
    return time.monotonic() < _state["off_until"]


def _watch_body(client, sleep=time.sleep):
    """While the body is off, check for it in the background (a quick status call), so a line
    never waits seconds on a body that isn't there: that wait is what made a filler come out
    after the reply it was meant to cover."""
    while True:
        sleep(PROBE_S)
        if not body_off():
            continue
        try:
            client._request("GET", "/status", timeout=2.0)
            _state["off_until"] = 0.0                # he's back: lines go to him again
        except Exception:  # noqa: BLE001
            _state["off_until"] = time.monotonic() + 3600


def _mood_file(robot=None):
    return os.path.join(tars_robot.folder_of(robot or tars_robot.KEY), "mood-speeds.json")


def keep_mood_speeds(speeds, robot=None):
    """A copy of his body's mood speeds ({"joy": 115, ...}), so the PC voice uses them too
    while the body's off."""
    if not isinstance(speeds, dict):
        return
    clean = {str(k): float(v) for k, v in speeds.items() if isinstance(v, (int, float))}
    with open(_mood_file(robot), "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=1)
    _state["engine_key"] = None


def mood_speeds(robot=None):
    try:
        with open(_mood_file(robot), encoding="utf-8") as f:
            return {str(k): float(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, AttributeError):
        return {}


MOODS = ("neutral", "joy", "curiosity", "surprise", "love", "sadness", "fear", "anger")


def set_mood_speed(robot, mood, speed, body=None):
    """One mood's own speed (50-200 %), or None to follow his tuned pace. Kept on the PC and,
    if his body answers, set there too. Returns (all speeds, whether the body took it)."""
    if mood not in MOODS:
        raise ValueError(f"mood must be one of: {', '.join(MOODS)}")
    if speed is not None:
        speed = max(50, min(200, int(round(float(speed)))))
    data = mood_speeds(robot)
    if speed is None:
        data.pop(mood, None)
    else:
        data[mood] = speed
    keep_mood_speeds(data, robot)
    sent = False
    if body is not None:
        try:
            body.mood_speeds(mood, speed)
            sent = True
        except Exception:  # noqa: BLE001 - body off: it gets them at the next connect
            pass
    return data, sent


def sync_mood_speeds(body, robot=None):
    """At connect: Endurance is where they're set, so the PC's copy goes to his body. With no
    copy yet, the body's become the PC's."""
    if not os.path.isfile(_mood_file(robot)):
        keep_mood_speeds(body.mood_speeds(), robot)
        return
    mine = mood_speeds(robot)
    theirs = body.mood_speeds() or {}
    for m in MOODS:
        if mine.get(m) != theirs.get(m):
            body.mood_speeds(m, mine.get(m))


def try_mood(robot, mood, speed, text):
    """A line in one mood at a speed (None: his tuned pace), as WAV bytes, nothing saved."""
    path, kind = model_for(robot)
    if kind != "trained":
        download(path, robot)
    eng = make_engine(path, kind, robot)
    eng.mood_speeds = {mood: speed} if speed else {}
    return eng.wav(text, mood, None)


def note_body(on, client=None):
    """The brain knows his body is off (or back): lines go to the right place from the first."""
    _state["off_until"] = 0.0 if on else time.monotonic() + 3600
    if client is not None and not on:
        _start_watch(client)


def _start_watch(client):
    if _state.get("watching"):
        return
    _state["watching"] = True
    threading.Thread(target=_watch_body, args=(client,), daemon=True).start()


def say_hook(client, text, emotion=None, speed=None, filler=False, wait=False):
    """Tars.say with the PC as the fallback. Returns the body's answer, or {"saying": True,
    "here": True} when spoken on the PC. Raises TarsError like before when it couldn't be
    said anywhere (muted, or speaking here is off), so callers still note it as not said."""
    from tars_client import TarsError
    s = settings()
    _start_watch(client)
    if not body_off():
        try:
            out = client.say_on_body(text, emotion, speed, filler, silent=s["voice_muted"], timeout=3.0)
            _state["off_until"] = 0.0
            return out
        except TarsError:
            # off until the background check finds him again (not tried on every line)
            _state["off_until"] = time.monotonic() + 3600
            if s["voice_muted"] or not s["voice_here"]:
                raise
    if s["voice_muted"] or not s["voice_here"]:
        raise TarsError(f"{tars_robot.NAME}'s body is off (and his voice here is "
                        f"{'muted' if s['voice_muted'] else 'off'})")
    import tars_transcript                    # his body would have noted it; note it here
    tars_transcript.write(tars_robot.NAME, text, "filler" if filler else "said")
    speak(text, emotion, speed, wait=wait)
    return {"saying": True, "here": True}


def install(wait=False):
    """Route every Tars.say in this process through the PC fallback."""
    import tars_client
    tars_client.SAY_HOOK = lambda client, *a, **k: say_hook(client, *a, wait=wait, **k)


# ---- speaking here ---------------------------------------------------------------------------

def speaking():
    """Is the PC speaking (or about to) for this robot? The other robot waits for it."""
    return _state["busy"] or not _q.empty()


def speak(text, emotion=None, speed=None, wait=False):
    text = str(text or "").strip()
    if not text:
        return
    if wait:
        _say_now(text, emotion, speed)
        return
    if _state["worker"] is None or not _state["worker"].is_alive():
        _state["worker"] = threading.Thread(target=_work, daemon=True)
        _state["worker"].start()
    _q.put((text, emotion, speed))


def hush():
    """Stop what's playing and drop what's queued."""
    print("(PC voice: hushed)", flush=True)
    while not _q.empty():
        try:
            _q.get_nowait()
        except queue.Empty:
            break
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:  # noqa: BLE001 - not Windows, or nothing playing
        pass


def _work():
    while True:
        text, emotion, speed = _q.get()
        _say_now(text, emotion, speed)


def _say_now(text, emotion=None, speed=None):
    with _lock:
        if muted():
            print("(PC voice: muted, not said)", flush=True)
            return
        _state["busy"] = True
        t0 = time.monotonic()
        try:
            audio = wav(text, emotion, speed)
            print(f"(PC voice: {len(text)} characters, made in {time.monotonic() - t0:.1f} s)", flush=True)
            play(audio)
        except Exception as e:  # noqa: BLE001 - a voice that won't load mustn't stop the brain
            import traceback
            print(f"(Couldn't speak on the PC: {e})\n{traceback.format_exc()}", flush=True)
        finally:
            _state["busy"] = False


LEAD_S, TAIL_S = 0.25, 0.2     # quiet before and after: sound cards wake up a beat late


def padded(wav_bytes, lead=LEAD_S, tail=TAIL_S):
    """The same sound with a little silence on each end. Many PC sound cards (USB, HDMI,
    Bluetooth) take a fraction of a second to wake, and that eats the first syllable."""
    import io
    import wave
    with wave.open(io.BytesIO(wav_bytes)) as w:
        p = w.getparams()
        frames = w.readframes(w.getnframes())
    gap = lambda s: b"\0" * (int(p.framerate * s) * p.sampwidth * p.nchannels)   # noqa: E731
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(p.nchannels)
        w.setsampwidth(p.sampwidth)
        w.setframerate(p.framerate)
        w.writeframes(gap(lead) + frames + gap(tail))
    return out.getvalue()


def play(wav_bytes):
    try:
        import winsound
    except ImportError:
        return                                   # not Windows (tests): nothing to play on
    winsound.PlaySound(padded(wav_bytes), winsound.SND_MEMORY)


# ---- the voice -------------------------------------------------------------------------------

def model_for(robot=None):
    """(path of the voice to use, which kind: "trained" | "community" | "stock")."""
    robot = robot or tars_robot.KEY
    name = tars_robot.ROBOTS[robot]["name"]
    trained = os.path.join(tars_robot.folder_of(robot), "voice-training", "model", f"{name}.onnx")
    if os.path.isfile(trained) and os.path.isfile(trained + ".json"):
        return trained, "trained"
    file, _url = VOICES[robot]
    return tars_robot.shared("pc-voice", file), "community" if robot == "tars" else "stock"


def download(path, robot=None):
    """Fetch a voice (and its .json) once."""
    file, url = VOICES[robot or tars_robot.KEY]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for src, dst in ((url, path), (url + ".json", path + ".json")):
        if os.path.isfile(dst):
            continue
        print(f"(Downloading {os.path.basename(dst)} for the PC speakers...)", flush=True)
        with urllib.request.urlopen(src, timeout=120) as r, open(dst + ".part", "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        os.replace(dst + ".part", dst)


def ensure_piper():
    try:
        import piper  # noqa: F401
        return
    except ImportError:
        pass
    import subprocess
    print("(Installing piper-tts for the PC speakers...)", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts"], check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def engine(robot=None):
    """The loaded voice, reloaded when a newly trained one appears."""
    path, kind = model_for(robot)
    if kind != "trained":
        download(path, robot)
    sounds = os.path.join(os.path.dirname(path), "hesitations")
    moods = _mood_file(robot)
    key = (path, os.path.getmtime(path), json.dumps(settings(robot).get("trained_voice"), sort_keys=True),
           os.path.getmtime(sounds) if os.path.isdir(sounds) else 0,
           os.path.getmtime(moods) if os.path.isfile(moods) else 0)
    if _state["engine_key"] != key:
        _state["engine"], _state["engine_key"] = make_engine(path, kind, robot), key
        _state["engine"].mood_speeds = mood_speeds(robot)     # as his body has them
    return _state["engine"]


def make_engine(path, kind, robot=None, tune=None):
    """A voice engine: the body's own voice code, set the way that kind of voice sounds best."""
    ensure_piper()
    if PI_DIR not in sys.path:
        sys.path.insert(0, PI_DIR)
    from tars.audio import PiperVoiceEngine, trained_engine   # the body's own voice code
    from tars.config import Config
    c = Config()
    robot = robot or tars_robot.KEY
    if kind == "community":                        # exactly as his body sounds
        return PiperVoiceEngine(path, c.piper_speaker, c.voice_pace, c.voice_steadiness,
                                c.voice_emotions, c.voice_sentence_pause, c.voice_respell,
                                c.voice_drive, c.voice_split_commas, c.voice_emotion_ids,
                                c.voice_reverb, c.voice_reverb_room)
    if kind == "trained":                          # his trained voice, as his body says it:
        # its own settings, what was tuned by ear (trained-voice.json beside it), then any
        # settings.json "trained_voice" tweak, then `tune` (the tuner trying something)
        tweak = settings(robot).get("trained_voice") or {}
        tweak = {**(tweak if isinstance(tweak, dict) else {}), **(tune or {})}
        if robot != "tars":
            tweak = {"steadiness": 0.5, "pause": 0.5, "drive": 0.0, "reverb": 0.2, **tweak}
        return trained_engine(path, c, **tweak)
    sounds = os.path.join(os.path.dirname(path), "hesitations") if kind == "trained" else None
    return PiperVoiceEngine(path, None, 1.0, 0.5, False, 0.5, {}, 0.0, False, None, 0.2, 0.3,
                            hesitations=sounds)


TUNE_KEYS = ("pace", "steadiness", "pause", "drive", "reverb", "bass", "tin", "split_commas", "hard_clip")


def tune_now(robot="tars"):
    """The trained voice's settings as they stand (what the tuner's sliders start from)."""
    path, kind = model_for(robot)
    if kind != "trained":
        return None
    eng = make_engine(path, kind, robot)
    return {"pace": eng.length_scale, "steadiness": round(max(0.0, (1 - eng.noise_w / 0.8) / 0.85), 2),
            "pause": eng.sentence_pause, "drive": eng.drive, "reverb": eng.reverb,
            "bass": getattr(eng, "bass", 0.0), "tin": getattr(eng, "tin", 0.0),
            "split_commas": eng.split_commas, "hard_clip": getattr(eng, "drive_style", "soft") == "hard"}


def try_tune(robot, tune, text):
    """A line in the trained voice with these settings (WAV bytes), without saving them."""
    path, kind = model_for(robot)
    if kind != "trained":
        raise RuntimeError("no trained voice yet: it's made when voice training finishes")
    return make_engine(path, kind, robot, tune=tune).wav(text, None, None)


def save_tune(robot, tune):
    """Keep these settings: written beside his trained voice (trained-voice.json), so the PC
    uses them now and 'Use trained on body' takes them to the Pi."""
    if PI_DIR not in sys.path:
        sys.path.insert(0, PI_DIR)
    from tars.audio import TUNE_FILE, clean_tune
    path, kind = model_for(robot)
    if kind != "trained":
        raise RuntimeError("no trained voice yet")
    keep = clean_tune({k: v for k, v in (tune or {}).items() if k in TUNE_KEYS})
    out = os.path.join(os.path.dirname(path), TUNE_FILE)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(keep, f, indent=1)
    data = {}
    try:                                          # the old settings.json tweak would override it
        with open(_settings_file(robot), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        pass
    if "trained_voice" in data:
        data.pop("trained_voice")
        with open(_settings_file(robot), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    _state["engine_key"] = None                   # reload with them
    return keep


def compare(which, text="Humor setting, seventy five percent. Confirmed.", robot="tars"):
    """One line in a chosen voice, as WAV bytes to play: "trained" or "community" (stock, for CASE)."""
    robot = robot or tars_robot.KEY
    if which == "trained":
        path, kind = model_for(robot)
        if kind != "trained":
            raise RuntimeError("no trained voice yet: it's made when voice training finishes")
    else:
        path, kind = tars_robot.shared("pc-voice", VOICES[robot][0]), "community" if robot == "tars" else "stock"
        download(path, robot)
    return make_engine(path, kind, robot).wav(text, None, None)


def wav(text, emotion=None, speed=None):
    return engine().wav(text, emotion, speed)
